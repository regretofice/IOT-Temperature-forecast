from __future__ import annotations

import pytest

from iot_system.config import BrokerSecurity
from iot_system.mqtt_client import TelemetryPublisher, apply_client_security


def test_security_from_env(monkeypatch) -> None:
    monkeypatch.setenv("IOT_TLS_ENABLED", "1")
    monkeypatch.setenv("IOT_TLS_CA", "config/certs/ca.crt")
    monkeypatch.setenv("IOT_TLS_CERT", "config/certs/client.crt")
    monkeypatch.setenv("IOT_TLS_KEY", "config/certs/client.key")
    monkeypatch.setenv("IOT_MQTT_USERNAME", "iot_publisher")
    monkeypatch.setenv("IOT_MQTT_PASSWORD", "secret")

    security = BrokerSecurity.from_env()

    assert security.tls_enabled is True
    assert security.ca_certs == "config/certs/ca.crt"
    assert security.certfile == "config/certs/client.crt"
    assert security.keyfile == "config/certs/client.key"
    assert security.username == "iot_publisher"
    assert security.password == "secret"
    assert security.is_secure is True


def test_security_validation_rejects_incomplete_credentials(tmp_path) -> None:
    ca = tmp_path / "ca.crt"
    ca.write_text("test", encoding="utf-8")

    with pytest.raises(ValueError, match="用户名"):
        BrokerSecurity(tls_enabled=True, ca_certs=str(ca), username="iot_publisher").validate()
    with pytest.raises(ValueError, match="密码"):
        BrokerSecurity(tls_enabled=True, ca_certs=str(ca), password="secret").validate()
    with pytest.raises(ValueError, match="CA 证书不存在"):
        BrokerSecurity(tls_enabled=True, ca_certs=str(tmp_path / "missing.crt")).validate()
    with pytest.raises(ValueError, match="客户端证书"):
        BrokerSecurity(
            tls_enabled=True,
            ca_certs=str(ca),
            certfile=str(tmp_path / "client.crt"),
        ).validate()
    with pytest.raises(ValueError, match="客户端证书不存在"):
        missing = tmp_path / "missing-client.crt"
        missing_key = tmp_path / "missing-client.key"
        BrokerSecurity(
            tls_enabled=True,
            ca_certs=str(ca),
            certfile=str(missing),
            keyfile=str(missing_key),
        ).validate()


def test_apply_client_security_sets_username_and_strict_tls(tmp_path) -> None:
    ca = tmp_path / "ca.crt"
    ca.write_text("test", encoding="utf-8")

    class FakeClient:
        def __init__(self) -> None:
            self.username = None
            self.password = None
            self.tls = None
            self.insecure = None

        def username_pw_set(self, username, password=None):
            self.username = username
            self.password = password

        def tls_set(self, *, ca_certs, certfile, keyfile, tls_version):
            self.tls = (ca_certs, certfile, keyfile, tls_version)

        def tls_insecure_set(self, value):
            self.insecure = value

    client = FakeClient()
    apply_client_security(
        client,
        BrokerSecurity(
            tls_enabled=True,
            ca_certs=str(ca),
            username="iot_publisher",
            password="secret",
        ),
    )

    assert client.username == "iot_publisher"
    assert client.password == "secret"
    assert client.tls[0] == str(ca)
    assert client.insecure is False


def test_status_does_not_expose_password() -> None:
    publisher = TelemetryPublisher(
        "127.0.0.1",
        1883,
        security=BrokerSecurity(username="iot_publisher", password="secret"),
    )
    try:
        status = publisher.status()
    finally:
        publisher.disconnect()
    assert status["tls"] is False
    assert status["username"] == "iot_publisher"
    assert "secret" not in str(status)
