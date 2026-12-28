"""发布端的后台回放器：按观测时间顺序发送，支持暂停、继续和停止。"""

from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Iterable, Mapping

import pandas as pd

from .config import DEFAULT_QOS, DEFAULT_SITE, DEFAULT_DEVICE, METRICS
from .farm import House
from .protocol import TelemetryMessage


@dataclass(frozen=True)
class ReplaySnapshot:
    state: str
    planned_messages: int
    sent_messages: int
    failed_messages: int
    planned_ticks: int
    completed_ticks: int
    last_timestamp: datetime | None
    last_values: dict[str, float]
    last_source: str
    seq: int
    error: str | None

    @property
    def progress(self) -> float:
        if self.planned_messages <= 0:
            return 0.0
        return min(1.0, self.sent_messages / self.planned_messages)

    @property
    def is_active(self) -> bool:
        return self.state in {"running", "paused", "stopping"}


class ReplayRunner:
    """每个实例只负责一次回放；重复回放请新建实例。"""

    def __init__(
        self,
        publish_fn: Callable[[TelemetryMessage], None],
        *,
        site: str = DEFAULT_SITE,
        device: str = DEFAULT_DEVICE,
        houses: tuple[House, ...] = (),
    ) -> None:
        self._publish_fn = publish_fn
        self.site = site
        self.device = device
        self.houses = houses
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._pause_requested = False
        self._thread: threading.Thread | None = None
        self._state = "idle"
        self._planned_messages = 0
        self._sent_messages = 0
        self._failed_messages = 0
        self._planned_ticks = 0
        self._completed_ticks = 0
        self._last_timestamp: datetime | None = None
        self._last_values: dict[str, float] = {}
        self._last_source = ""
        self._seq = 0
        self._error: str | None = None

    @staticmethod
    def _prepare(
        wide: pd.DataFrame, metrics: Iterable[str]
    ) -> list[tuple[datetime, dict[str, float]]]:
        chosen = [metric for metric in METRICS if metric in set(metrics)]
        if not chosen:
            raise ValueError("至少选择一个指标")
        if not isinstance(wide.index, pd.DatetimeIndex):
            raise ValueError("回放数据必须使用 DatetimeIndex")
        ordered = wide.sort_index()
        points: list[tuple[datetime, dict[str, float]]] = []
        for timestamp, row in ordered[chosen].iterrows():
            values = {
                metric: float(row[metric])
                for metric in chosen
                if pd.notna(row[metric]) and math.isfinite(float(row[metric]))
            }
            if values:
                points.append((pd.Timestamp(timestamp).to_pydatetime(), values))
        return points

    def start(
        self,
        wide: pd.DataFrame,
        metrics: Iterable[str],
        *,
        interval: float = 0.02,
        qos: int = DEFAULT_QOS,
    ) -> None:
        with self._lock:
            if self.is_active:
                raise RuntimeError("当前回放仍在运行")
            points = self._prepare(wide, metrics)
            if not points:
                raise ValueError("当前筛选范围内没有可发布的数值")
            self._planned_ticks = len(points)
            self._planned_messages = sum(len(values) for _, values in points) * (len(self.houses) or 1)
            self._sent_messages = 0
            self._failed_messages = 0
            self._completed_ticks = 0
            self._last_timestamp = None
            self._last_values = {}
            self._last_source = ""
            self._seq = 0
            self._error = None
            self._stop_event.clear()
            self._pause_requested = False
            self._state = "running"
            self._thread = threading.Thread(
                target=self._run,
                args=(points, max(0.0, float(interval)), qos),
                name="iot-telemetry-replay",
                daemon=True,
            )
        self._thread.start()

    def _run(
        self,
        points: list[tuple[datetime, dict[str, float]]],
        interval: float,
        qos: int,
    ) -> None:
        try:
            for index, (timestamp, values) in enumerate(points, start=1):
                while self._pause_requested and not self._stop_event.is_set():
                    with self._lock:
                        self._state = "paused"
                    self._stop_event.wait(0.05)
                if self._stop_event.is_set():
                    break
                with self._lock:
                    self._state = "running"

                for house in self.houses or (None,):
                    readings = (values if house is None else
                                {k: house.reading(k, v, timestamp) for k, v in values.items()})
                    for metric, value in readings.items():
                        if self._stop_event.is_set():
                            break
                        with self._lock:
                            next_seq = self._seq + 1
                        message = TelemetryMessage(
                            site=house.site if house else self.site,
                            device=house.device if house else self.device,
                            metric=metric,
                            ts=timestamp,
                            value=value,
                            unit=METRICS[metric].unit,
                            seq=next_seq,
                            sent_at=datetime.now().astimezone().isoformat(timespec="seconds"),
                        )
                        self._publish_fn(message)
                        with self._lock:
                            self._seq = next_seq
                            self._sent_messages += 1
                            self._last_timestamp = timestamp
                            self._last_values = dict(readings)
                            self._last_source = house.label if house else "原始数据"
                if self._stop_event.is_set():
                    break
                with self._lock:
                    self._completed_ticks = index
                if interval > 0 and self._stop_event.wait(interval):
                    break

            with self._lock:
                if self._stop_event.is_set():
                    self._state = "stopped"
                else:
                    self._state = "finished"
        except Exception as exc:
            with self._lock:
                self._state = "error"
                self._failed_messages += 1
                self._error = str(exc)

    def pause(self) -> None:
        with self._lock:
            if self._state == "running":
                self._pause_requested = True

    def resume(self) -> None:
        with self._lock:
            if self._state in {"running", "paused"}:
                self._pause_requested = False
                self._state = "running"

    def stop(self) -> None:
        self._pause_requested = False
        if self._thread is not None and self._thread.is_alive():
            with self._lock:
                if self._state in {"running", "paused"}:
                    self._state = "stopping"
            self._stop_event.set()

    def join(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout=timeout)

    @property
    def is_active(self) -> bool:
        thread_alive = self._thread is not None and self._thread.is_alive()
        return thread_alive and self._state in {"running", "paused", "stopping"}

    def snapshot(self) -> ReplaySnapshot:
        with self._lock:
            state = self._state
            if state == "paused":
                pass
            elif self._pause_requested and state == "running":
                state = "paused"
            return ReplaySnapshot(
                state=state,
                planned_messages=self._planned_messages,
                sent_messages=self._sent_messages,
                failed_messages=self._failed_messages,
                planned_ticks=self._planned_ticks,
                completed_ticks=self._completed_ticks,
                last_timestamp=self._last_timestamp,
                last_values=dict(self._last_values),
                last_source=self._last_source,
                seq=self._seq,
                error=self._error,
            )
