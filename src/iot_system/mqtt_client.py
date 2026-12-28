"""对 paho-mqtt 2.x 的薄封装，供发布端、订阅端和分析端共用。"""

from __future__ import annotations

import queue
import ssl
import threading
import uuid
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Iterable

import paho.mqtt.client as mqtt

from .config import BrokerSecurity, DEFAULT_QOS, METRICS, resolve_project_path
from .protocol import ProtocolError, TelemetryMessage
from .storage import TelemetryStore


class MqttConnectionError(RuntimeError):
    """连接、订阅或发布失败。"""


def new_client_id(role: str) -> str:
    return f"iot-{role}-{uuid.uuid4().hex[:10]}"


def _reason_is_failure(reason: object) -> bool:
    flag = getattr(reason, "is_failure", None)
    if flag is not None:
        return bool(flag)
    return reason not in (0, "Success")


def apply_client_security(client: mqtt.Client, security: BrokerSecurity) -> None:
    """Attach credentials and TLS verification settings before connecting."""

    security.validate()
    if security.username:
        client.username_pw_set(security.username, security.password or None)
    if not security.tls_enabled:
        return
    ca_certs = str(resolve_project_path(security.ca_certs))
    certfile = str(resolve_project_path(security.certfile)) if security.certfile.strip() else None
    keyfile = str(resolve_project_path(security.keyfile)) if security.keyfile.strip() else None
    try:
        client.tls_set(
            ca_certs=ca_certs,
            certfile=certfile,
            keyfile=keyfile,
            tls_version=ssl.PROTOCOL_TLS_CLIENT,
        )
        # Always verify the broker hostname/certificate; never silently disable it.
        client.tls_insecure_set(False)
    except (ValueError, ssl.SSLError, OSError) as exc:
        raise MqttConnectionError(f"TLS 配置失败：{exc}") from exc


@dataclass(frozen=True)
class ReceivedRecord:
    received_at: datetime
    topic: str
    payload_text: str
    qos: int
    retain: bool
    valid: bool
    message: TelemetryMessage | None = None
    error: str | None = None


class TelemetryPublisher:
    """保持一个后台 MQTT 连接，提供 QoS 1 发布。"""

    def __init__(
        self,
        host: str,
        port: int,
        *,
        client_id: str | None = None,
        keepalive: int = 30,
        security: BrokerSecurity | None = None,
    ) -> None:
        self.host = host.strip()
        self.port = int(port)
        if not self.host:
            raise ValueError("Broker 地址不能为空")
        if not 1 <= self.port <= 65535:
            raise ValueError("端口必须在 1～65535 之间")
        self.security = security or BrokerSecurity.from_env()
        self.client_id = client_id or new_client_id("publisher")
        self.keepalive = keepalive
        self._lock = threading.RLock()
        self._connected_event = threading.Event()
        self._connected = False
        self._closing = False
        self._last_error: str | None = None
        self._client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=self.client_id,
            clean_session=True,
            protocol=mqtt.MQTTv311,
        )
        apply_client_security(self._client, self.security)
        self._client.reconnect_delay_set(min_delay=1, max_delay=8)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_connect_fail = self._on_connect_fail

    @property
    def is_connected(self) -> bool:
        return self._connected and self._client.is_connected()

    @property
    def last_error(self) -> str | None:
        with self._lock:
            return self._last_error

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        with self._lock:
            if _reason_is_failure(reason_code):
                self._connected = False
                self._last_error = f"Broker 拒绝连接：{reason_code}"
                self._connected_event.set()
            else:
                self._connected = True
                self._last_error = None
                self._connected_event.set()

    def _on_connect_fail(self, client, userdata) -> None:
        with self._lock:
            if not self._closing:
                self._connected = False
                hint = "；请检查 TLS 证书、账号密码与端口" if self.security.is_secure else ""
                self._last_error = f"无法连接 {self.host}:{self.port}，请确认 Mosquitto 服务已运行且端口正确{hint}"

    def _on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties) -> None:
        with self._lock:
            self._connected = False
            self._connected_event.clear()
            if not self._closing and _reason_is_failure(reason_code):
                self._last_error = f"与 Broker 的连接已断开：{reason_code}"

    def connect(self, timeout: float = 4.0) -> None:
        if self.is_connected:
            return
        self._closing = False
        self._connected_event.clear()
        try:
            self._client.connect_async(self.host, self.port, keepalive=self.keepalive)
            self._client.loop_start()
        except Exception as exc:  # paho 可能抛出 ValueError/OSError
            self._last_error = str(exc)
            raise MqttConnectionError(f"无法启动 MQTT 连接：{exc}") from exc
        if not self._connected_event.wait(timeout):
            with self._lock:
                error = self._last_error or f"连接 {self.host}:{self.port} 超时"
                self._last_error = error
            self.disconnect()
            raise MqttConnectionError(error)
        if not self.is_connected:
            with self._lock:
                error = self._last_error or "Broker 未接受连接"
            self.disconnect()
            raise MqttConnectionError(error)

    def publish(self, message: TelemetryMessage, qos: int = DEFAULT_QOS) -> None:
        if not self.is_connected:
            raise MqttConnectionError("MQTT 尚未连接，无法发布")
        info = self._client.publish(message.topic, message.to_json(), qos=qos, retain=False)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            raise MqttConnectionError(f"发布失败：{mqtt.error_string(info.rc)}")
        try:
            info.wait_for_publish(timeout=5.0)
        except (RuntimeError, ValueError) as exc:
            raise MqttConnectionError(f"等待 Broker 确认失败：{exc}") from exc
        if not info.is_published():
            raise MqttConnectionError("等待 Broker 确认超时")

    def disconnect(self) -> None:
        with self._lock:
            self._closing = True
            self._connected = False
        try:
            self._client.disconnect()
        except Exception:
            pass
        try:
            self._client.loop_stop()
        except Exception:
            pass
        self._connected_event.clear()

    def status(self) -> dict[str, object]:
        with self._lock:
            return {
                "connected": self.is_connected,
                "host": self.host,
                "port": self.port,
                "client_id": self.client_id,
                "tls": bool(self.security.tls_enabled),
                "username": self.security.username,
                "last_error": self._last_error,
            }


class TelemetryReceiver:
    """后台接收任意主题的消息，保留最近的原始记录并解析有效遥测。"""

    def __init__(
        self,
        host: str,
        port: int,
        *,
        client_id: str | None = None,
        keepalive: int = 30,
        max_records: int = 500,
        on_record: Callable[[ReceivedRecord], None] | None = None,
        security: BrokerSecurity | None = None,
    ) -> None:
        self.host = host.strip()
        self.port = int(port)
        if not self.host:
            raise ValueError("Broker 地址不能为空")
        if not 1 <= self.port <= 65535:
            raise ValueError("端口必须在 1～65535 之间")
        self.security = security or BrokerSecurity.from_env()
        self.client_id = client_id or new_client_id("receiver")
        self.keepalive = keepalive
        self.on_record = on_record
        self._lock = threading.RLock()
        self._connected_event = threading.Event()
        self._connected = False
        self._closing = False
        self._last_error: str | None = None
        self._records: deque[ReceivedRecord] = deque(maxlen=max_records)
        self._filters: dict[str, int] = {}
        self._total = 0
        self._valid = 0
        self._invalid = 0
        self._callback_errors = 0
        self._last_received_at: datetime | None = None
        self._client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=self.client_id,
            clean_session=True,
            protocol=mqtt.MQTTv311,
        )
        apply_client_security(self._client, self.security)
        self._client.reconnect_delay_set(min_delay=1, max_delay=8)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_connect_fail = self._on_connect_fail
        self._client.on_message = self._on_message

    @property
    def is_connected(self) -> bool:
        return self._connected and self._client.is_connected()

    @property
    def subscriptions(self) -> list[str]:
        with self._lock:
            return sorted(self._filters)

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        with self._lock:
            if _reason_is_failure(reason_code):
                self._connected = False
                self._last_error = f"Broker 拒绝连接：{reason_code}"
                self._connected_event.set()
                return
            self._connected = True
            self._last_error = None
            filters = list(self._filters.items())
            self._connected_event.set()
        # clean_session=True，重连后由客户端恢复之前的订阅。
        for topic_filter, qos in filters:
            client.subscribe(topic_filter, qos=qos)

    def _on_connect_fail(self, client, userdata) -> None:
        with self._lock:
            if not self._closing:
                self._connected = False
                hint = "；请检查 TLS 证书、账号密码与端口" if self.security.is_secure else ""
                self._last_error = f"无法连接 {self.host}:{self.port}，请确认 Mosquitto 服务已运行且端口正确{hint}"

    def _on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties) -> None:
        with self._lock:
            self._connected = False
            self._connected_event.clear()
            if not self._closing and _reason_is_failure(reason_code):
                self._last_error = f"与 Broker 的连接已断开：{reason_code}"

    def _on_message(self, client, userdata, mqtt_message) -> None:
        received_at = datetime.now().astimezone()
        payload_text = bytes(mqtt_message.payload).decode("utf-8", errors="replace")
        record: ReceivedRecord
        try:
            parsed = TelemetryMessage.from_json(mqtt_message.payload, topic=mqtt_message.topic)
            record = ReceivedRecord(
                received_at=received_at,
                topic=mqtt_message.topic,
                payload_text=payload_text,
                qos=int(mqtt_message.qos),
                retain=bool(mqtt_message.retain),
                valid=True,
                message=parsed,
            )
        except ProtocolError as exc:
            record = ReceivedRecord(
                received_at=received_at,
                topic=mqtt_message.topic,
                payload_text=payload_text,
                qos=int(mqtt_message.qos),
                retain=bool(mqtt_message.retain),
                valid=False,
                error=str(exc),
            )
        with self._lock:
            self._records.appendleft(record)
            self._total += 1
            if record.valid:
                self._valid += 1
            else:
                self._invalid += 1
            self._last_received_at = received_at
        if record.valid and self.on_record is not None:
            try:
                self.on_record(record)
            except Exception as exc:
                with self._lock:
                    self._callback_errors += 1
                    self._last_error = f"处理消息时出错：{exc}"

    def connect(self, timeout: float = 4.0) -> None:
        if self.is_connected:
            return
        self._closing = False
        self._connected_event.clear()
        try:
            self._client.connect_async(self.host, self.port, keepalive=self.keepalive)
            self._client.loop_start()
        except Exception as exc:
            with self._lock:
                self._last_error = str(exc)
            raise MqttConnectionError(f"无法启动 MQTT 连接：{exc}") from exc
        if not self._connected_event.wait(timeout):
            with self._lock:
                error = self._last_error or f"连接 {self.host}:{self.port} 超时"
                self._last_error = error
            self.disconnect()
            raise MqttConnectionError(error)
        if not self.is_connected:
            with self._lock:
                error = self._last_error or "Broker 未接受连接"
            self.disconnect()
            raise MqttConnectionError(error)

    def subscribe(self, topic_filter: str, qos: int = DEFAULT_QOS) -> None:
        if not self.is_connected:
            raise MqttConnectionError("MQTT 尚未连接，无法订阅")
        cleaned = topic_filter.strip()
        if not cleaned:
            raise ValueError("订阅主题不能为空")
        result, _ = self._client.subscribe(cleaned, qos=qos)
        if result != mqtt.MQTT_ERR_SUCCESS:
            raise MqttConnectionError(f"订阅失败：{mqtt.error_string(result)}")
        with self._lock:
            self._filters[cleaned] = qos

    def unsubscribe(self, topic_filter: str) -> None:
        if not self.is_connected:
            raise MqttConnectionError("MQTT 尚未连接，无法取消订阅")
        result, _ = self._client.unsubscribe(topic_filter)
        if result != mqtt.MQTT_ERR_SUCCESS:
            raise MqttConnectionError(f"取消订阅失败：{mqtt.error_string(result)}")
        with self._lock:
            self._filters.pop(topic_filter, None)

    def set_subscriptions(self, topic_filters: Iterable[str], qos: int = DEFAULT_QOS) -> None:
        """用给定过滤器替换当前订阅，返回后生效的订阅恰好是传入集合。

        先添加新增项再移除旧项，避免中途失败时丢失已经有效的订阅。
        """

        if not self.is_connected:
            raise MqttConnectionError("MQTT 尚未连接，无法修改订阅")
        desired: list[str] = []
        for value in topic_filters:
            cleaned = value.strip()
            if cleaned and cleaned not in desired:
                desired.append(cleaned)
        with self._lock:
            current = set(self._filters)
        for topic_filter in desired:
            if topic_filter not in current:
                self.subscribe(topic_filter, qos=qos)
        for topic_filter in sorted(current.difference(desired)):
            self.unsubscribe(topic_filter)

    def reset_activity(self) -> None:
        """订阅选择改变后清空旧消息与本次会话计数，便于只观察新内容。"""

        with self._lock:
            self._records.clear()
            self._total = 0
            self._valid = 0
            self._invalid = 0
            self._callback_errors = 0
            self._last_received_at = None

    def snapshot(self) -> tuple[list[ReceivedRecord], dict[str, object]]:
        with self._lock:
            records = list(self._records)
            status: dict[str, object] = {
                "connected": self.is_connected,
                "host": self.host,
                "port": self.port,
                "client_id": self.client_id,
                "total": self._total,
                "valid": self._valid,
                "invalid": self._invalid,
                "callback_errors": self._callback_errors,
                "last_received_at": self._last_received_at,
                "filters": sorted(self._filters),
                "last_error": self._last_error,
                "tls": bool(self.security.tls_enabled),
                "username": self.security.username,
            }
        return records, status

    def clear_records(self) -> None:
        with self._lock:
            self._records.clear()

    def disconnect(self) -> None:
        with self._lock:
            self._closing = True
            self._connected = False
        try:
            self._client.disconnect()
        except Exception:
            pass
        try:
            self._client.loop_stop()
        except Exception:
            pass
        self._connected_event.clear()


class AnalysisCollector(TelemetryReceiver):
    """分析端自己的 MQTT 订阅者：回调只入队，后台线程批量写入 SQLite。

    高频回放时不能在 paho 网络线程里逐条开关 SQLite：否则处理速度慢，
    Broker 的内存排队上限会导致消息被丢弃。这里让回调尽快返回，
    由单独的写库线程按批提交；去重仍由 SQLite 主键保证。
    """

    def __init__(
        self,
        host: str,
        port: int,
        store: TelemetryStore,
        *,
        client_id: str | None = None,
        max_records: int = 80,
        security: BrokerSecurity | None = None,
    ) -> None:
        self.store = store
        self.store.initialize()
        self._write_lock = threading.Lock()
        self._inserted = 0
        self._duplicates = 0
        self._write_errors = 0
        self._write_error: str | None = None
        self._write_queue: queue.Queue[tuple[TelemetryMessage, str, str, str] | None] = queue.Queue()
        self._writer = threading.Thread(target=self._writer_loop, name="iot-sqlite-writer", daemon=True)
        self._writer.start()
        super().__init__(
            host,
            port,
            client_id=client_id or new_client_id("analysis"),
            max_records=max_records,
            on_record=self._store_record,
            security=security,
        )

    def _store_record(self, record: ReceivedRecord) -> None:
        if not record.valid or record.message is None:
            return
        self._write_queue.put_nowait(
            (
                record.message,
                record.payload_text,
                record.topic,
                record.received_at.isoformat(timespec="milliseconds"),
            )
        )

    def _writer_loop(self) -> None:
        while True:
            first = self._write_queue.get()
            if first is None:
                return
            batch = [first]
            stop_after_batch = False
            # 把已经到达的小消息合并成一个事务，但限制单批内存占用。
            while len(batch) < 500:
                try:
                    item = self._write_queue.get_nowait()
                except queue.Empty:
                    break
                if item is None:
                    stop_after_batch = True
                    break
                batch.append(item)
            try:
                inserted, duplicates = self.store.ingest_batch(batch)
            except Exception as exc:
                with self._write_lock:
                    self._write_errors += len(batch)
                    self._write_error = str(exc)
            else:
                with self._write_lock:
                    self._inserted += inserted
                    self._duplicates += duplicates
            finally:
                for _ in batch:
                    self._write_queue.task_done()
            if stop_after_batch:
                return

    def flush(self, timeout: float = 10.0) -> bool:
        """等待当前队列全部提交；主要供测试和脚本安全收尾使用。"""

        if not self._writer.is_alive():
            return self._write_queue.empty()
        deadline = threading.Event()
        # Queue.join 没有超时参数，轮询 unfinished_tasks 更便于控制等待上限。
        import time

        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self._write_queue.unfinished_tasks == 0:
                return True
            deadline.wait(0.02)
        return self._write_queue.unfinished_tasks == 0

    def disconnect(self) -> None:
        super().disconnect()
        # 先停止 MQTT 收消息，再投递哨兵，保证队列中的有效消息先落盘。
        if self._writer.is_alive():
            self._write_queue.put(None)
            self._writer.join(timeout=10.0)

    def ingestion_snapshot(self) -> dict[str, object]:
        records, status = self.snapshot()
        with self._write_lock:
            status.update(
                {
                    "inserted": self._inserted,
                    "duplicates": self._duplicates,
                    "write_errors": self._write_errors,
                    "write_error": self._write_error,
                    "pending_writes": self._write_queue.unfinished_tasks,
                }
            )
        return {"records": records, "status": status}

    def stats(self) -> dict[str, object]:
        return self.ingestion_snapshot()["status"]  # type: ignore[return-value]
