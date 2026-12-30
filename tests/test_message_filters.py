from datetime import datetime

from iot_system.config import METRICS
from iot_system.message_filters import filter_messages
from iot_system.mqtt_client import ReceivedRecord
from iot_system.protocol import TelemetryMessage


def reading(site, metric):
    ts = datetime(2014, 4, 23, 11, 50)
    msg = TelemetryMessage(site, "sim01", metric, ts, 22, METRICS[metric].unit)
    return ReceivedRecord(ts, msg.topic, msg.to_json(), 1, False, True, msg)


def test_filter_combines_conditions_without_changing_buffer():
    rows = [
        reading("greenhouse01", "pressure"),
        reading("demo", "temperature"),
        reading("greenhouse01", "humidity"),
        reading("greenhouse01", "temperature"),
    ]
    original = rows.copy()
    assert filter_messages(rows, ["humidity", "temperature"], "有效", "草莓") == original[2:]
    assert filter_messages(rows, query=" DEMO/SIM01 ") == [original[1]]
    assert filter_messages(rows, query="sim01") == original
    assert filter_messages(rows, query=".*") == []
    assert filter_messages(rows, quality="异常") == []
    assert filter_messages(rows) == original == rows


def test_malformed_payload_still_matches_topic_and_quality():
    good = reading("demo", "temperature")
    bad = ReceivedRecord(good.received_at, good.topic, "bad json", 1, False, False)
    rows = [bad, good]
    assert filter_messages(rows, ["temperature"], "异常", "demo") == [bad]
    assert filter_messages(rows, ["humidity"], "异常") == []
    assert filter_messages(rows, quality="有效") == [good]
    assert filter_messages(rows) == rows
