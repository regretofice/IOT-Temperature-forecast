"""Optional MQTTS integration test against a local secure Mosquitto on 8883.

Run ``scripts/setup_broker_tls.cmd`` and start Mosquitto with
``config/mosquitto.secure.conf`` to enable it; otherwise the test is skipped.
"""

from __future__ import annotations

import socket
import time
import uuid
from datetime import datetime

import pytest

from iot_system.config import BrokerSecurity, METRICS, resolve_project_path
from iot_system.mqtt_client import MqttConnectionError, TelemetryPublisher, TelemetryReceiver
from iot_system.protocol import TelemetryMessage


def secure_broker_available() -> bool:
    ca = resolve_project_path("config/certs/ca.crt")
    if not ca.is_file():
        return False
    try:
        with socket.create_connection(("127.0.0.1", 8883), timeout=0.5):
            return True
    except OSError:
        return False


pytestmark = pytest.mark.skipif(
    not secure_broker_available(),
    reason="需要本地 8883 MQTTS 安全 Broker 与 config/certs/ca.crt",
)


def test_mqtts_authenticated_publish_receive() -> None:
    ca = resolve_project_path("config/certs/ca.crt")
    publisher_security = BrokerSecurity(
        tls_enabled=True,
        ca_certs=str(ca),
        username="iot_publisher",
        password="IotPub#2026",
    )
    receiver_security = BrokerSecurity(
        tls_enabled=True,
        ca_certs=str(ca),
        username="iot_subscriber",
        password="IotSub#2026",
    )
    suffix = uuid.uuid4().hex[:8]
    publisher = TelemetryPublisher("127.0.0.1", 8883, security=publisher_security)
    viewer = TelemetryReceiver("127.0.0.1", 8883, security=receiver_security, max_records=10)
    try:
        viewer.connect()
        publisher.connect()
        assert publisher.status()["tls"] is True
        viewer.subscribe(f"iot/{suffix}/+/+")
        time.sleep(0.25)
        message = TelemetryMessage(
            site=suffix,
            device="sim01",
            metric="temperature",
            ts=datetime(2026, 12, 28, 10, 30),
            value=12.5,
            unit=METRICS["temperature"].unit,
            seq=1,
        )
        publisher.publish(message)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            records, status = viewer.snapshot()
            if status["valid"] >= 1:
                break
            time.sleep(0.05)
        records, status = viewer.snapshot()
        assert status["valid"] == 1
        assert records[0].message == message
    finally:
        publisher.disconnect()
        viewer.disconnect()


def test_mqtts_wrong_password_is_rejected() -> None:
    ca = resolve_project_path("config/certs/ca.crt")
    bad = TelemetryPublisher(
        "127.0.0.1",
        8883,
        security=BrokerSecurity(
            tls_enabled=True,
            ca_certs=str(ca),
            username="iot_publisher",
            password="wrong-password",
        ),
    )
    try:
        with pytest.raises(MqttConnectionError):
            bad.connect(timeout=2.0)
    finally:
        bad.disconnect()
