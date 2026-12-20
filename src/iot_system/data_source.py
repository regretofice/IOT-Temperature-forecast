"""课程原始数据读取、质量统计与回放数据准备。

原始文件每行是一个“整天”的 JSON 对象：
    {"2014-02-13T00:20:00": "4.0", ...}
因此必须先展开、排序，再交给发布端或分析模块。
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime
from pathlib import Path
from typing import Iterable

import pandas as pd

from .config import METRICS, METRIC_KEYS, get_data_dir


class DataSourceError(ValueError):
    """原始数据文件缺失、损坏或结构不符合约定。"""


def _parse_metric_file(path: Path, metric: str) -> pd.Series:
    if not path.exists():
        raise DataSourceError(f"缺少原始数据文件：{path}")
    readings: dict[datetime, float] = {}
    with path.open("r", encoding="utf-8-sig") as handle:
        for line_no, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError as exc:
                raise DataSourceError(f"{path.name} 第 {line_no} 行不是合法 JSON") from exc
            if not isinstance(payload, dict):
                raise DataSourceError(f"{path.name} 第 {line_no} 行必须是 JSON 对象")
            for ts_text, raw_value in payload.items():
                try:
                    timestamp = datetime.fromisoformat(str(ts_text))
                except ValueError as exc:
                    raise DataSourceError(f"{path.name} 存在无法解析的时间：{ts_text!r}") from exc
                if timestamp.tzinfo is not None:
                    raise DataSourceError(f"{path.name} 的时间不能携带时区：{ts_text!r}")
                if timestamp in readings:
                    raise DataSourceError(f"{path.name} 存在重复时间：{ts_text}")
                if raw_value is None or (isinstance(raw_value, str) and not raw_value.strip()):
                    readings[timestamp] = math.nan
                    continue
                if isinstance(raw_value, bool):
                    raise DataSourceError(f"{path.name} 的 {ts_text} 不是数值：{raw_value!r}")
                try:
                    value = float(raw_value)
                except (TypeError, ValueError) as exc:
                    raise DataSourceError(f"{path.name} 的 {ts_text} 不是数值：{raw_value!r}") from exc
                if not math.isfinite(value):
                    raise DataSourceError(f"{path.name} 的 {ts_text} 不是有限数值")
                readings[timestamp] = value
    if not readings:
        raise DataSourceError(f"{path.name} 没有可读取的观测记录")
    result = pd.Series(readings, dtype="float64", name=metric)
    result.index = pd.DatetimeIndex(result.index, name="timestamp")
    return result.sort_index()


def load_wide(data_dir: str | Path | None = None) -> pd.DataFrame:
    """读取三份文件并合并为宽表。

    返回 DataFrame：索引 timestamp，列按 METRIC_KEYS 排列。
    原始空字符串保留为 NaN，不插值、不填零。
    """

    directory = Path(data_dir) if data_dir is not None else get_data_dir()
    columns: list[pd.Series] = []
    for metric in METRIC_KEYS:
        columns.append(_parse_metric_file(directory / METRICS[metric].filename, metric))
    wide = pd.concat(columns, axis=1).sort_index()
    wide.index.name = "timestamp"
    wide = wide.reindex(columns=list(METRIC_KEYS))
    wide.attrs["source_directory"] = str(directory)
    return wide


def quality_summary(wide: pd.DataFrame) -> pd.DataFrame:
    """返回每个指标的数量、缺失、范围和均值。"""

    rows: list[dict[str, object]] = []
    for metric in METRIC_KEYS:
        spec = METRICS[metric]
        series = wide[metric].astype("float64")
        valid = series.dropna()
        rows.append(
            {
                "metric": metric,
                "指标": spec.label,
                "单位": spec.unit,
                "总数": int(len(series)),
                "有效值": int(len(valid)),
                "缺失值": int(series.isna().sum()),
                "缺失率": f"{series.isna().mean() * 100:.2f}%",
                "最小值": float(valid.min()) if len(valid) else math.nan,
                "最大值": float(valid.max()) if len(valid) else math.nan,
                "均值": float(valid.mean()) if len(valid) else math.nan,
            }
        )
    return pd.DataFrame(rows)


def select_window(
    wide: pd.DataFrame,
    start_date: date | datetime | pd.Timestamp,
    end_date: date | datetime | pd.Timestamp,
    metrics: Iterable[str] | None = None,
) -> pd.DataFrame:
    """按观测日期（两端包含）和指标筛选，返回拷贝。"""

    chosen = [metric for metric in METRIC_KEYS if metrics is None or metric in set(metrics)]
    start = pd.Timestamp(start_date).normalize()
    end = pd.Timestamp(end_date).normalize() + pd.Timedelta(days=1) - pd.Timedelta(microseconds=1)
    index = pd.DatetimeIndex(wide.index)
    mask = (index >= start) & (index <= end)
    return wide.loc[mask, chosen].copy()


def file_time_bounds(wide: pd.DataFrame) -> tuple[pd.Timestamp, pd.Timestamp]:
    if wide.empty:
        raise DataSourceError("数据为空")
    return pd.Timestamp(wide.index.min()), pd.Timestamp(wide.index.max())
