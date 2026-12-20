"""订阅端：独立连接 Broker，实时展示接收到的主题、载荷与有效遥测。"""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

from iot_system.config import (
    ALL_TELEMETRY_TOPIC,
    DEFAULT_BROKER_HOST,
    DEFAULT_BROKER_PORT,
    METRICS,
)
from iot_system.mqtt_client import MqttConnectionError, ReceivedRecord, TelemetryReceiver
from iot_system.ui import PLOTLY_CONFIG, banner, hero, kpi_card, pill, section, setup_page

setup_page("实时订阅台")

hero(
    "实时订阅台",
    "一个独立的 MQTT 客户端。连接代理、选择主题过滤器，实时观察每条消息的观测时间、读数及格式校验结果。",
    role="订阅端  /  SUBSCRIBER",
    eyebrow="LIVE SUBSCRIPTION  ·  INBOX",
    number="02",
)


def disconnect_subscriber() -> None:
    receiver: TelemetryReceiver | None = st.session_state.get("sub_receiver")
    if receiver is not None:
        receiver.disconnect()
    st.session_state.pop("sub_receiver", None)


receiver: TelemetryReceiver | None = st.session_state.get("sub_receiver")
connected = bool(receiver is not None and receiver.is_connected)
receiver_present = receiver is not None

with st.sidebar:
    st.markdown("## 连接与订阅")
    st.caption("先启动分析端，再启动订阅端，最后回放数据。")
    host = st.text_input("Broker 地址", value=DEFAULT_BROKER_HOST, key="sub_host", disabled=receiver_present)
    port = st.number_input("端口", min_value=1, max_value=65535, value=DEFAULT_BROKER_PORT, step=1, key="sub_port", disabled=receiver_present)
    if st.button("连接并订阅", type="primary", width="stretch", disabled=receiver_present):
        topic_filter = str(st.session_state.get("sub_topic", ALL_TELEMETRY_TOPIC)).strip()
        new_receiver = TelemetryReceiver(host.strip(), int(port), max_records=500)
        try:
            new_receiver.connect()
            new_receiver.subscribe(topic_filter)
        except (MqttConnectionError, ValueError) as exc:
            new_receiver.disconnect()
            banner(f"<b>连接或订阅失败：</b>{exc}", "error")
        else:
            st.session_state.sub_receiver = new_receiver
            st.rerun()
    if st.button("断开连接", width="stretch", disabled=not receiver_present):
        disconnect_subscriber()
        st.rerun()
    if connected and receiver is not None:
        st.markdown(pill("已连接", "on"), unsafe_allow_html=True)
        st.caption(f"客户端 ID：`{receiver.client_id}`")
    elif receiver_present:
        st.markdown(pill("正在重连 Broker", "off"), unsafe_allow_html=True)
    else:
        st.markdown(pill("尚未连接", "off"), unsafe_allow_html=True)
    st.divider()
    st.caption("订阅过滤器支持 MQTT 通配符：`+` 匹配一层，`#` 匹配剩余层级。默认 `iot/+/+/+` 接收全部有效主题的遥测。")

section("主题过滤器")
topic_col, action_col = st.columns([4.2, 1.1])
with topic_col:
    topic_input = st.text_input(
        "订阅主题",
        value=ALL_TELEMETRY_TOPIC,
        key="sub_topic",
        label_visibility="collapsed",
        placeholder="例如 iot/demo/sim01/temperature",
        disabled=not connected,
    )
with action_col:
    subscribe_clicked = st.button("订阅主题", type="primary", width="stretch", disabled=not connected)
    unsubscribe_clicked = st.button("取消该主题", width="stretch", disabled=not connected)

if receiver is not None and receiver.is_connected:
    try:
        if subscribe_clicked:
            receiver.subscribe(topic_input.strip())
            st.rerun()
        if unsubscribe_clicked:
            receiver.unsubscribe(topic_input.strip())
            st.rerun()
    except (MqttConnectionError, ValueError) as exc:
        banner(f"<b>订阅操作失败：</b>{exc}", "error")

if not connected:
    section("从这里开始")
    st.markdown(
        """
        <div class="iot-steps">
          <div class="iot-step"><div class="iot-step-no">STEP 01</div><div class="iot-step-title">连接 Broker</div>
          <div class="iot-step-desc">保持地址 <b>127.0.0.1</b>、端口 <b>1883</b>，点击左侧“连接并订阅”。</div></div>
          <div class="iot-step"><div class="iot-step-no">STEP 02</div><div class="iot-step-title">打开发布端</div>
          <div class="iot-step-desc">连接同一个 Broker，选择日期范围后开始回放。每个时间戳依次发送温度、湿度、气压。</div></div>
          <div class="iot-step"><div class="iot-step-no">STEP 03</div><div class="iot-step-title">观察实时消息</div>
          <div class="iot-step-desc">本页会自动刷新消息列表和计数。无效 JSON 或主题/载荷不匹配的消息会标为“格式异常”。</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def build_table(records: list[ReceivedRecord]) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for record in records:
        timestamp = record.received_at.strftime("%H:%M:%S")
        if record.valid and record.message is not None:
            message = record.message
            rows.append(
                {
                    "接收时间": timestamp,
                    "主题": record.topic,
                    "指标": METRICS[message.metric].label,
                    "观测时间": message.timestamp_iso.replace("T", " "),
                    "读数": message.value,
                    "单位": message.unit,
                    "序号": message.seq,
                    "QoS": record.qos,
                    "质量": "有效",
                    "备注": "",
                }
            )
        else:
            rows.append(
                {
                    "接收时间": timestamp,
                    "主题": record.topic,
                    "指标": "—",
                    "观测时间": "—",
                    "读数": None,
                    "单位": "—",
                    "序号": None,
                    "QoS": record.qos,
                    "质量": "格式异常",
                    "备注": record.error or "无法解析",
                }
            )
    return pd.DataFrame(rows)


@st.fragment(run_every=0.6)
def subscriber_view() -> None:
    live: TelemetryReceiver | None = st.session_state.get("sub_receiver")
    if live is None:
        return
    records, status = live.snapshot()
    online = bool(status["connected"])
    last_at = status["last_received_at"]
    last_text = last_at.strftime("%H:%M:%S") if isinstance(last_at, datetime) else "—"
    cols = st.columns(4)
    with cols[0]:
        st.markdown(kpi_card("连接状态", "已连接" if online else "已断开", "", f"{status['host']}:{status['port']}"), unsafe_allow_html=True)
    with cols[1]:
        st.markdown(kpi_card("累计接收", f"{status['total']:,}", "条", f"最近接收 {last_text}"), unsafe_allow_html=True)
    with cols[2]:
        st.markdown(kpi_card("有效遥测", f"{status['valid']:,}", "条", "通过主题和 JSON 校验"), unsafe_allow_html=True)
    with cols[3]:
        invalid = int(status["invalid"])
        st.markdown(kpi_card("格式异常", f"{invalid:,}", "条", "仅展示，不参与业务判断"), unsafe_allow_html=True)

    current_filters = status["filters"]
    if current_filters:
        chips = " ".join(f"<code>{str(item)}</code>" for item in current_filters)
        st.markdown(f"当前订阅：{chips}", unsafe_allow_html=True)
    if status["last_error"]:
        banner(f"<b>连接提示：</b>{status['last_error']}", "warn")
    if not online:
        banner("连接已断开。正在等待重新连接；恢复后会自动重新订阅此前主题。", "warn")

    section(f"实时消息流 · 最近 {len(records)} 条")
    if not records:
        banner("已连接，正在等待消息。请到发布端选择数据范围并点击“开始回放”。")
        return
    table = build_table(records)
    table_height = min(550, max(90, 41 + 35 * len(table)))
    st.dataframe(
        table,
        hide_index=True,
        width="stretch",
        height=table_height,
        column_config={
            "读数": st.column_config.NumberColumn("读数", format="%.2f"),
            "主题": st.column_config.TextColumn("主题", width="medium"),
            "观测时间": st.column_config.TextColumn("观测时间", width="medium"),
            "备注": st.column_config.TextColumn("备注", width="medium"),
        },
    )
    st.caption("列表按到达顺序倒序排列，最多保留最近 500 条。分析端另行持久化保存，不依赖这个页面保持打开。")


subscriber_view()

if receiver is not None and receiver.is_connected:
    if st.button("清空本页显示", width="content"):
        receiver.clear_records()
        st.rerun()
