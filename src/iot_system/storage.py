"""分析端本地持久化：SQLite 单文件、幂等写入和宽表查询。"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Iterable, Iterator

import pandas as pd

from .config import (
    DEFAULT_DEVICE,
    DEFAULT_SITE,
    METRIC_KEYS,
    METRICS,
    get_db_path,
)
from .protocol import TelemetryMessage

_SCHEMA = """
CREATE TABLE IF NOT EXISTS observations (
    site          TEXT NOT NULL,
    device        TEXT NOT NULL,
    metric        TEXT NOT NULL,
    ts            TEXT NOT NULL,
    value         REAL NOT NULL,
    unit          TEXT NOT NULL,
    seq           INTEGER,
    sent_at       TEXT,
    received_at   TEXT NOT NULL,
    topic         TEXT NOT NULL,
    raw_payload   TEXT NOT NULL,
    PRIMARY KEY (site, device, metric, ts)
);
CREATE INDEX IF NOT EXISTS idx_observations_ts ON observations(ts);
CREATE INDEX IF NOT EXISTS idx_observations_received ON observations(received_at);
CREATE INDEX IF NOT EXISTS idx_observations_device_ts ON observations(site, device, ts);
"""


class TelemetryStore:
    """每个操作使用短连接，适合 MQTT 线程写、Streamlit 线程读。"""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else get_db_path()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA busy_timeout = 10000")
            # 排序/分组的小型临时表放在内存，避免受限 Windows 环境的 TEMP 权限问题。
            connection.execute("PRAGMA temp_store = MEMORY")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA synchronous = NORMAL")
            connection.executescript(_SCHEMA)

    def ingest(
        self,
        message: TelemetryMessage,
        raw_payload: str,
        topic: str,
        received_at: str,
    ) -> bool:
        """写入一条有效观测；重复的 (站点, 设备, 指标, 观测时间) 返回 False。"""

        with self._connection() as connection:
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO observations
                    (site, device, metric, ts, value, unit, seq, sent_at,
                     received_at, topic, raw_payload)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message.site,
                    message.device,
                    message.metric,
                    message.timestamp_iso,
                    message.value,
                    message.unit,
                    message.seq,
                    message.sent_at,
                    received_at,
                    topic,
                    raw_payload,
                ),
            )
            return cursor.rowcount == 1

    def ingest_batch(
        self,
        items: Iterable[tuple[TelemetryMessage, str, str, str]],
    ) -> tuple[int, int]:
        """在同一个事务里幂等写入一批记录，返回 (新插入数, 重复数)。

        分析端后台线程会合并高频小消息，避免每条消息都开关连接、提交事务。
        """

        parameters = [
            (
                message.site,
                message.device,
                message.metric,
                message.timestamp_iso,
                message.value,
                message.unit,
                message.seq,
                message.sent_at,
                received_at,
                topic,
                raw_payload,
            )
            for message, raw_payload, topic, received_at in items
        ]
        if not parameters:
            return 0, 0
        with self._connection() as connection:
            before = connection.total_changes
            connection.executemany(
                """
                INSERT OR IGNORE INTO observations
                    (site, device, metric, ts, value, unit, seq, sent_at,
                     received_at, topic, raw_payload)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                parameters,
            )
            inserted = connection.total_changes - before
        return inserted, len(parameters) - inserted

    def import_wide(
        self,
        wide: pd.DataFrame,
        *,
        site: str = DEFAULT_SITE,
        device: str = DEFAULT_DEVICE,
    ) -> tuple[int, int]:
        """把原始文件展开后的宽表直接导入 SQLite，用于离线补齐演示数据。"""

        received_at = datetime.now().astimezone().isoformat(timespec="seconds")
        items: list[tuple[TelemetryMessage, str, str, str]] = []
        sequence = 0
        for timestamp, row in wide.sort_index().iterrows():
            ts = pd.Timestamp(timestamp).to_pydatetime()
            for metric in METRIC_KEYS:
                value = row.get(metric)
                if pd.isna(value):
                    continue
                sequence += 1
                message = TelemetryMessage(
                    site=site,
                    device=device,
                    metric=metric,
                    ts=ts,
                    value=float(value),
                    unit=METRICS[metric].unit,
                    seq=sequence,
                    sent_at=received_at,
                )
                items.append((message, message.to_json(), message.topic, received_at))
        return self.ingest_batch(items)

    @staticmethod
    def _time_filter(start: object | None, end: object | None) -> tuple[list[str], list[object]]:
        clauses: list[str] = []
        params: list[object] = []
        if start is not None:
            clauses.append("ts >= ?")
            params.append(pd.Timestamp(start).strftime("%Y-%m-%dT%H:%M:%S"))
        if end is not None:
            clauses.append("ts <= ?")
            params.append(pd.Timestamp(end).strftime("%Y-%m-%dT%H:%M:%S"))
        return clauses, params

    def load_long(
        self,
        *,
        site: str | None = None,
        device: str | None = None,
        start: object | None = None,
        end: object | None = None,
    ) -> pd.DataFrame:
        clauses, params = self._time_filter(start, end)
        if site is not None:
            clauses.append("site = ?")
            params.append(site)
        if device is not None:
            clauses.append("device = ?")
            params.append(device)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = f"""
            SELECT site, device, metric, ts AS timestamp, value, unit,
                   seq, sent_at, received_at, topic
            FROM observations {where}
            ORDER BY ts, metric
        """
        with self._connection() as connection:
            frame = pd.read_sql_query(query, connection, params=params)
        if frame.empty:
            return pd.DataFrame(
                columns=[
                    "site", "device", "metric", "timestamp", "value", "unit",
                    "seq", "sent_at", "received_at", "topic",
                ]
            )
        frame["timestamp"] = pd.to_datetime(frame["timestamp"])
        frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
        return frame

    def load_wide(
        self,
        *,
        site: str | None = None,
        device: str | None = None,
        start: object | None = None,
        end: object | None = None,
    ) -> pd.DataFrame:
        """每个观测时间一行；未收到的指标为 NaN，不填零。"""

        long = self.load_long(site=site, device=device, start=start, end=end)
        if long.empty:
            empty_index = pd.DatetimeIndex([], name="timestamp")
            return pd.DataFrame(columns=list(METRIC_KEYS), index=empty_index, dtype="float64")
        wide = long.pivot_table(index="timestamp", columns="metric", values="value", aggfunc="last")
        wide = wide.reindex(columns=list(METRIC_KEYS)).sort_index()
        wide.index = pd.DatetimeIndex(wide.index, name="timestamp")
        return wide.astype("float64")

    def recent_wide(self, site: str, device: str) -> pd.DataFrame:
        """按指定测点最新观测时间读取一天数据，避免定时重读全库。"""
        with self._connection() as connection:
            latest = connection.execute(
                "SELECT MAX(ts) FROM observations WHERE site = ? AND device = ?",
                (site, device),
            ).fetchone()[0]
        start = pd.Timestamp(latest) - pd.Timedelta(hours=24) if latest else None
        return self.load_wide(site=site, device=device, start=start, end=latest)

    def devices(self) -> list[tuple[str, str, int]]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT site, device, COUNT(*) AS n
                FROM observations
                GROUP BY site, device
                ORDER BY MAX(received_at) DESC, site, device
                """
            ).fetchall()
        return [(row["site"], row["device"], int(row["n"])) for row in rows]

    def counts(self) -> dict[str, int]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT metric, COUNT(*) AS n FROM observations GROUP BY metric"
            ).fetchall()
        result = {metric: 0 for metric in METRIC_KEYS}
        result.update({row["metric"]: int(row["n"]) for row in rows})
        result["total"] = sum(result[metric] for metric in METRIC_KEYS)
        return result

    def signature(self) -> tuple[int, str, str]:
        """数据库内容指纹，供 Streamlit 缓存失效使用。"""

        with self._connection() as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS n, COALESCE(MAX(received_at), '') AS latest_received, "
                "COALESCE(MAX(ts), '') AS latest_ts FROM observations"
            ).fetchone()
        return int(row["n"]), str(row["latest_received"]), str(row["latest_ts"])

    def clear(self) -> None:
        """仅用于测试或手动重置；页面不提供误触入口。"""

        with self._connection() as connection:
            connection.execute("DELETE FROM observations")
