from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from iot_system.protocol import ProtocolError, TelemetryMessage
from iot_system.storage import TelemetryStore


def make_message(metric: str = "temperature", ts: str = "2014-02-13T00:20:00", value: float = 4.0) -> TelemetryMessage:
    from iot_system.config import METRICS

    return TelemetryMessage(
        site="demo",
        device="sim01",
        metric=metric,
        ts=datetime.fromisoformat(ts),
        value=value,
        unit=METRICS[metric].unit,
        seq=1,
        sent_at="2026-12-20T17:00:00+08:00",
    )


def test_message_round_trip() -> None:
    message = make_message()
    encoded = message.to_json()
    decoded = TelemetryMessage.from_json(encoded, topic=message.topic)
    assert decoded == message
    assert decoded.topic == "iot/demo/sim01/temperature"
    assert decoded.timestamp_iso == "2014-02-13T00:20:00"
    assert decoded.to_dict()["sent_at"].endswith("+08:00")


@pytest.mark.parametrize(
    ("patch", "text"),
    [
        ({"unit": "K"}, "单位"),
        ({"value": float("nan")}, "有限数值"),
        ({"metric": "wind"}, "未知指标"),
        ({"ts": "2014-02-13T00:20:00+08:00"}, "时区"),
        ({"site": "坏站点"}, "site"),
        ({"seq": True}, "seq"),
    ],
)
def test_contract_validation(patch: dict, text: str) -> None:
    data = make_message().to_dict()
    data.update(patch)
    import json

    with pytest.raises(ProtocolError, match=text):
        TelemetryMessage.from_json(json.dumps(data, ensure_ascii=False), topic="iot/demo/sim01/temperature")


def test_invalid_payload_and_topic_mismatch() -> None:
    with pytest.raises(ProtocolError, match="合法 JSON"):
        TelemetryMessage.from_json("{bad", topic="iot/demo/sim01/temperature")
    with pytest.raises(ProtocolError, match="与载荷不符"):
        TelemetryMessage.from_json(make_message().to_json(), topic="iot/demo/sim01/humidity")
    with pytest.raises(ProtocolError, match="UTF-8"):
        TelemetryMessage.from_json(b"\xff\xfe", topic="iot/demo/sim01/temperature")


def test_store_upsert_query_and_idempotency(work_tmp: Path) -> None:
    store = TelemetryStore(work_tmp / "test.db")
    store.initialize()
    temperature = make_message()
    humidity = make_message("humidity", value=75)
    pressure = make_message("pressure", value=994)
    received = "2026-12-20T17:00:01.000+08:00"
    assert store.ingest(temperature, temperature.to_json(), temperature.topic, received) is True
    assert store.ingest(temperature, temperature.to_json(), temperature.topic, received) is False
    assert store.ingest(humidity, humidity.to_json(), humidity.topic, received) is True
    # 只有两项时仍可查询，气压为 NaN，不能被填成 0。
    wide = store.load_wide(site="demo", device="sim01")
    assert list(wide.columns) == ["temperature", "humidity", "pressure"]
    assert len(wide) == 1
    assert float(wide.iloc[0]["temperature"]) == 4.0
    assert pd.isna(wide.iloc[0]["pressure"])
    assert store.ingest(pressure, pressure.to_json(), pressure.topic, received) is True
    assert store.counts() == {"temperature": 1, "humidity": 1, "pressure": 1, "total": 3}
    assert store.devices() == [("demo", "sim01", 3)]
    full = store.load_wide()
    assert float(full.iloc[0]["pressure"]) == 994
    assert store.signature()[0] == 3

    # 第二个观测时间与第一个时间组成按时间排列的宽表。
    later = make_message("temperature", ts="2014-02-13T00:50:00", value=5.5)
    store.ingest(later, later.to_json(), later.topic, received)
    assert list(store.load_wide().index) == list(pd.to_datetime(["2014-02-13T00:20:00", "2014-02-13T00:50:00"]))
    # 时间范围两端包含。
    assert len(store.load_long(start="2014-02-13T00:20:00", end="2014-02-13T00:20:00")) == 3
    # 错误测点查不到数据。
    assert store.load_wide(site="other").empty
    store.clear()
    assert store.counts()["total"] == 0


def test_batch_ingest_is_atomic_and_idempotent(work_tmp: Path) -> None:
    store = TelemetryStore(work_tmp / "batch.db")
    store.initialize()
    received = "2026-12-20T17:00:01.000+08:00"
    items = []
    entries = [
        ("temperature", "2014-02-13T00:00:00", 0.0),
        ("humidity", "2014-02-13T00:00:00", 75.0),
        ("pressure", "2014-02-13T00:00:00", 994.0),
        ("temperature", "2014-02-13T00:00:00", 99.0),
    ]
    for metric, timestamp, value in entries:
        message = make_message(metric, ts=timestamp, value=value)
        items.append((message, message.to_json(), message.topic, received))
    assert store.ingest_batch(items) == (3, 1)
    assert store.counts() == {"temperature": 1, "humidity": 1, "pressure": 1, "total": 3}
    assert store.ingest_batch(items) == (0, 4)
    assert store.ingest_batch([]) == (0, 0)
