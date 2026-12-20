"""真实 Broker 的可选集成测试；没有启动 Mosquitto 时自动跳过。"""

from __future__ import annotations

import socket
import time
import uuid
from datetime import datetime, timedelta

import pytest

from iot_system.config import METRICS, build_metric_filters
from iot_system.mqtt_client import AnalysisCollector, MqttConnectionError, TelemetryPublisher, TelemetryReceiver
from iot_system.protocol import TelemetryMessage
from iot_system.storage import TelemetryStore


def broker_available() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 1883), timeout=0.5):
            return True
    except OSError:
        return False


pytestmark = pytest.mark.skipif(not broker_available(), reason="需要本机 127.0.0.1:1883 上正在运行的 Mosquitto")


def wait_until(predicate, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.03)
    return bool(predicate())


def test_publish_receive_and_persist_without_duplicates(work_tmp) -> None:
    suffix = uuid.uuid4().hex[:8]
    site, device = f"test{suffix}", "sim01"
    store = TelemetryStore(work_tmp / "mqtt.db")
    collector = AnalysisCollector("127.0.0.1", 1883, store, max_records=20)
    viewer = TelemetryReceiver("127.0.0.1", 1883, max_records=20)
    publisher = TelemetryPublisher("127.0.0.1", 1883)
    try:
        collector.connect()
        collector.subscribe(f"iot/{site}/+/{METRICS['temperature'].key}")
        viewer.connect()
        viewer.subscribe(f"iot/{site}/+/+")
        publisher.connect()
        message = TelemetryMessage(
            site=site,
            device=device,
            metric="temperature",
            ts=datetime(2014, 2, 13, 0, 20),
            value=4.0,
            unit=METRICS["temperature"].unit,
            seq=1,
            sent_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        )
        publisher.publish(message)
        assert wait_until(lambda: viewer.snapshot()[1]["valid"] >= 1)
        records, status = viewer.snapshot()
        assert records[0].valid and records[0].message == message
        assert wait_until(lambda: store.counts()["total"] == 1)
        assert store.load_wide(site=site, device=device).iloc[0]["temperature"] == 4.0
        # 相同业务键再次发送：接收端仍看到，但数据库不会重复。
        publisher.publish(message)
        assert wait_until(lambda: collector.stats()["duplicates"] >= 1)
        assert store.counts()["total"] == 1
        stats = collector.stats()
        assert stats["inserted"] == 1
        assert stats["write_errors"] == 0
        assert stats["invalid"] == 0
    finally:
        publisher.disconnect()
        viewer.disconnect()
        collector.disconnect()


def test_connection_error_is_reported() -> None:
    publisher = TelemetryPublisher("127.0.0.1", 1)
    with pytest.raises(MqttConnectionError):
        publisher.connect(timeout=0.4)
    assert publisher.last_error


def test_collector_keeps_up_with_fast_burst(work_tmp) -> None:
    """高频回放回归测试：GUI 回调和 SQLite 落库解耦后不能丢消息。"""

    suffix = uuid.uuid4().hex[:8]
    site = f"burst{suffix}"
    count = 5000
    store = TelemetryStore(work_tmp / "burst.db")
    collector = AnalysisCollector("127.0.0.1", 1883, store, max_records=20)
    publisher = TelemetryPublisher("127.0.0.1", 1883)
    base = datetime(2014, 3, 1, 0, 0)
    try:
        collector.connect()
        collector.subscribe(f"iot/{site}/+/temperature")
        publisher.connect()
        for index in range(count):
            message = TelemetryMessage(
                site=site,
                device="sim01",
                metric="temperature",
                ts=base + timedelta(minutes=index),
                value=float(index % 20),
                unit=METRICS["temperature"].unit,
                seq=index + 1,
            )
            publisher.publish(message)
        assert wait_until(
            lambda: collector.stats()["inserted"] == count and collector.stats()["pending_writes"] == 0,
            timeout=20.0,
        )
        stats = collector.stats()
        assert stats["total"] == count and stats["valid"] == count and stats["invalid"] == 0
        assert stats["inserted"] == count and stats["duplicates"] == 0 and stats["write_errors"] == 0
        assert store.counts()["total"] == count
    finally:
        publisher.disconnect()
        collector.disconnect()


def test_receiver_reconfigures_to_exact_selected_metrics() -> None:
    suffix = uuid.uuid4().hex[:8]
    site = f"select{suffix}"
    viewer = TelemetryReceiver("127.0.0.1", 1883, max_records=50)
    publisher = TelemetryPublisher("127.0.0.1", 1883)

    def message(metric: str, minute: int, value: float) -> TelemetryMessage:
        return TelemetryMessage(
            site=site,
            device="sim01",
            metric=metric,
            ts=datetime(2014, 6, 8, 0, minute),
            value=value,
            unit=METRICS[metric].unit,
            seq=minute,
        )

    try:
        viewer.connect()
        publisher.connect()

        # 只选温度：发布三指标，但订阅端只能看到温度。
        viewer.set_subscriptions(build_metric_filters(["temperature"], site=site))
        assert viewer.subscriptions == [f"iot/{site}/+/temperature"]
        publisher.publish(message("temperature", 1, 17.0))
        publisher.publish(message("humidity", 1, 77.0))
        publisher.publish(message("pressure", 1, 1005.0))
        assert wait_until(lambda: viewer.snapshot()[1]["valid"] == 1)
        time.sleep(0.35)
        records, status = viewer.snapshot()
        assert status["total"] == 1 and status["valid"] == 1 and status["invalid"] == 0
        assert records[0].message is not None and records[0].message.metric == "temperature"

        # 改为湿度和气压：旧温度订阅被取消，旧消息与计数清空，只保留新选择。
        viewer.set_subscriptions(build_metric_filters(["pressure", "humidity"], site=site))
        viewer.reset_activity()
        assert viewer.subscriptions == [
            f"iot/{site}/+/humidity",
            f"iot/{site}/+/pressure",
        ]
        publisher.publish(message("temperature", 2, 18.0))
        publisher.publish(message("humidity", 2, 70.0))
        publisher.publish(message("pressure", 2, 1003.0))
        assert wait_until(lambda: viewer.snapshot()[1]["valid"] == 2)
        time.sleep(0.35)
        records, status = viewer.snapshot()
        assert status["total"] == 2 and status["valid"] == 2
        seen = {record.message.metric for record in records if record.message is not None}
        assert seen == {"humidity", "pressure"}

        # 全部取消后不再命中发布的消息。
        viewer.set_subscriptions([])
        viewer.reset_activity()
        assert viewer.subscriptions == []
        publisher.publish(message("temperature", 3, 19.0))
        time.sleep(0.45)
        records, status = viewer.snapshot()
        assert status["total"] == 0 and records == []
    finally:
        publisher.disconnect()
        viewer.disconnect()
