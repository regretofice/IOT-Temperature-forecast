"""MQTT 遥测消息的应用层约定。

主题格式：iot/<site>/<device>/<metric>
消息体：UTF-8 JSON，包含下列字段：

    {
      "schema": "iot-env/v1",
      "site": "demo",
      "device": "sim01",
      "metric": "temperature",
      "ts": "2014-02-13T00:20:00",
      "value": 4.0,
      "unit": "°C",
      "seq": 2,
      "sent_at": "2026-12-20T17:00:00+08:00"
    }

ts 是原始观测时间，保持无时区；sent_at 是回放时的实际发送时间。
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .config import METRICS, METRIC_KEYS, topic_for

SCHEMA_VERSION = "iot-env/v1"
_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")


class ProtocolError(ValueError):
    """消息不符合约定主题或 JSON 字段要求。"""


@dataclass(frozen=True)
class TelemetryMessage:
    site: str
    device: str
    metric: str
    ts: datetime
    value: float
    unit: str
    seq: int | None = None
    sent_at: str | None = None
    schema: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema != SCHEMA_VERSION:
            raise ProtocolError(f"不支持的 schema：{self.schema!r}")
        if not isinstance(self.site, str) or not _IDENTIFIER.fullmatch(self.site):
            raise ProtocolError("site 只能是 1～32 位字母、数字、下划线或连字符")
        if not isinstance(self.device, str) or not _IDENTIFIER.fullmatch(self.device):
            raise ProtocolError("device 只能是 1～32 位字母、数字、下划线或连字符")
        if self.metric not in METRICS:
            raise ProtocolError(f"未知指标：{self.metric!r}")
        spec = METRICS[self.metric]
        if self.unit != spec.unit:
            raise ProtocolError(f"{self.metric} 的单位应为 {spec.unit}，收到 {self.unit!r}")
        if not isinstance(self.ts, datetime) or self.ts.tzinfo is not None:
            raise ProtocolError("ts 必须是无时区的 ISO 日期时间")
        if isinstance(self.value, bool) or not isinstance(self.value, (int, float)):
            raise ProtocolError("value 必须是数值")
        value = float(self.value)
        if not math.isfinite(value):
            raise ProtocolError("value 必须是有限数值")
        object.__setattr__(self, "value", value)
        if self.seq is not None and (
            isinstance(self.seq, bool) or not isinstance(self.seq, int) or self.seq < 0
        ):
            raise ProtocolError("seq 必须是非负整数或省略")
        if self.sent_at is not None and not isinstance(self.sent_at, str):
            raise ProtocolError("sent_at 必须是 ISO 时间字符串或省略")

    @property
    def topic(self) -> str:
        return topic_for(self.site, self.device, self.metric)

    @property
    def timestamp_iso(self) -> str:
        return self.ts.strftime("%Y-%m-%dT%H:%M:%S")

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "schema": self.schema,
            "site": self.site,
            "device": self.device,
            "metric": self.metric,
            "ts": self.timestamp_iso,
            "value": self.value,
            "unit": self.unit,
        }
        if self.seq is not None:
            data["seq"] = self.seq
        if self.sent_at is not None:
            data["sent_at"] = self.sent_at
        return data

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, separators=(",", ":"))

    @classmethod
    def from_json(cls, raw: bytes | str, topic: str | None = None) -> "TelemetryMessage":
        if isinstance(raw, (bytes, bytearray)):
            try:
                text = bytes(raw).decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ProtocolError("载荷不是有效的 UTF-8") from exc
        elif isinstance(raw, str):
            text = raw
        else:
            raise ProtocolError("载荷必须是 bytes 或 str")

        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ProtocolError(f"不是合法 JSON：{exc.msg}") from exc
        if not isinstance(data, dict):
            raise ProtocolError("JSON 顶层必须是对象")
        missing = [key for key in ("site", "device", "metric", "ts", "value") if key not in data]
        if missing:
            raise ProtocolError(f"缺少字段：{', '.join(missing)}")
        metric = data["metric"]
        if metric not in METRIC_KEYS:
            raise ProtocolError(f"未知指标：{metric!r}")
        unit = data.get("unit", METRICS[metric].unit)
        ts_raw = data["ts"]
        if not isinstance(ts_raw, str):
            raise ProtocolError("ts 必须是字符串")
        try:
            ts = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ProtocolError(f"ts 不是 ISO 日期时间：{ts_raw!r}") from exc
        if ts.tzinfo is not None:
            raise ProtocolError("ts 必须保留原始观测的本地时间，不能携带时区")
        value = data["value"]
        if isinstance(value, str):
            try:
                value = float(value)
            except ValueError as exc:
                raise ProtocolError("value 不能转换为数值") from exc
        try:
            message = cls(
                site=data["site"],
                device=data["device"],
                metric=metric,
                ts=ts,
                value=value,
                unit=unit,
                seq=data.get("seq"),
                sent_at=data.get("sent_at"),
                schema=data.get("schema", SCHEMA_VERSION),
            )
        except (TypeError, ValueError) as exc:
            if isinstance(exc, ProtocolError):
                raise
            raise ProtocolError(str(exc)) from exc
        if topic is not None and topic != message.topic:
            raise ProtocolError(f"主题 {topic!r} 与载荷不符，应为 {message.topic!r}")
        return message
