"""订阅端：独立连接 Broker，按指标/测点选择内容并实时展示接收到的遥测。"""

from __future__ import annotations

import html
from datetime import datetime

import pandas as pd
import streamlit as st

from iot_system.config import (
    ALL_TELEMETRY_TOPIC,
    DEFAULT_BROKER_HOST,
    DEFAULT_BROKER_PORT,
    METRICS,
    METRIC_KEYS,
    build_metric_filters,
)
from iot_system.message_filters import filter_messages
from iot_system.mqtt_client import MqttConnectionError, ReceivedRecord, TelemetryReceiver
from iot_system.farm import BY_PAIR, HOUSES, alerts
from iot_system.ui import banner, broker_security_inputs, hero, kpi_card, pill, section, setup_page

setup_page("实时订阅台")

hero(
    "实时订阅台",
    "按大棚、设备或指标订阅，查看消息校验结果和温湿度提醒。",
    role="订阅端  /  SUBSCRIBER",
    eyebrow="LIVE SUBSCRIPTION  ·  SELECTIVE INBOX",
    number="02",
)


def reset_table_filters() -> None:
    st.session_state.flow_metrics = []
    st.session_state.flow_quality = "全部"
    st.session_state.flow_query = ""


def disconnect_subscriber() -> None:
    receiver: TelemetryReceiver | None = st.session_state.get("sub_receiver")
    if receiver is not None:
        receiver.disconnect()
    st.session_state.pop("sub_receiver", None)
    reset_table_filters()


receiver: TelemetryReceiver | None = st.session_state.get("sub_receiver")
connected = bool(receiver is not None and receiver.is_connected)
receiver_present = receiver is not None
current_filters = set(receiver.subscriptions) if receiver is not None else set()

with st.sidebar:
    st.markdown("## 连接 Broker")
    st.caption("先连接 Broker，再在主区域选择要订阅的指标或主题。")
    host = st.text_input("Broker 地址", value=DEFAULT_BROKER_HOST, key="sub_host", disabled=receiver_present)
    port = st.number_input("端口", min_value=1, max_value=65535, value=DEFAULT_BROKER_PORT, step=1, key="sub_port", disabled=receiver_present)
    with st.expander("传输安全与账号"):
        security = broker_security_inputs("sub", disabled=receiver_present)
    if st.button("连接 Broker", type="primary", width="stretch", disabled=receiver_present):
        new_receiver = TelemetryReceiver(host.strip(), int(port), max_records=500, security=security)
        try:
            new_receiver.connect()
        except (MqttConnectionError, ValueError) as exc:
            new_receiver.disconnect()
            banner(f"<b>连接失败：</b>{exc}", "error")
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
    st.caption("订阅内容可以随时更改：点击“应用订阅”后只保留新的选择；断线重连时会自动恢复当前订阅。")

section("选择订阅内容")
st.caption("可按指标选择，也可用站点、设备进一步筛选。未选中的主题不会送达本页，也不会出现在实时消息表中。")
mode = st.radio(
    "选择方式",
    options=["metrics", "custom"],
    format_func=lambda value: "按指标和测点选择" if value == "metrics" else "自定义 MQTT 主题过滤器",
    horizontal=True,
    key="sub_mode",
)

desired_filters: list[str] = []
filter_error: str | None = None
if mode == "metrics":
    preset = st.selectbox("大棚快捷选择", [-1, *range(len(HOUSES))],
        format_func=lambda i: "全部测点 / 手动筛选" if i == -1 else HOUSES[i].label,
        key="sub_preset", index=0)
    house = HOUSES[preset] if preset != -1 else None
    metric_col, site_col, device_col = st.columns([2.05, 1.0, 1.0])
    with metric_col:
        selected_metrics = st.multiselect(
            "订阅指标（可多选）",
            options=list(METRIC_KEYS),
            default=list(METRIC_KEYS),
            format_func=lambda metric: f"{METRICS[metric].label} · {METRICS[metric].unit}",
            key="sub_metrics",
        )
    with site_col:
        site_filter = st.text_input(
            "站点筛选（留空 = 全部）",
            placeholder="例如 demo",
            value=house.site if house else "", disabled=bool(house), key=f"sub_site_filter_{preset}",
        )
    with device_col:
        device_filter = st.text_input(
            "设备筛选（留空 = 全部）",
            placeholder="例如 sim01",
            value=house.device if house else "", disabled=bool(house), key=f"sub_device_filter_{preset}",
        )
    try:
        desired_filters = build_metric_filters(
            selected_metrics,
            site=site_filter,
            device=device_filter,
        )
    except ValueError as exc:
        filter_error = str(exc)
        banner(f"<b>筛选条件无效：</b>{html.escape(filter_error)}", "warn")
    if not selected_metrics and filter_error is None:
        banner("<b>尚未选择指标：</b>至少勾选温度、湿度、气压中的一项，才能应用订阅。", "warn")
elif mode == "custom":
    topic_input = st.text_input(
        "自定义 MQTT 主题过滤器",
        value=ALL_TELEMETRY_TOPIC,
        key="sub_custom_topic",
        placeholder="例如 iot/+/+/temperature、iot/demo/sim01/#",
        help="支持 MQTT 通配符：+ 匹配一层，# 匹配剩余层级。也可输入精确主题。",
    )
    if topic_input.strip():
        desired_filters = [topic_input.strip()]
    else:
        banner("<b>主题过滤器为空：</b>请输入一个 MQTT 主题过滤器再应用订阅。", "warn")
    st.caption("高级模式：主题按 MQTT 原始语法提交，单个过滤器可以匹配多个指标。")

if desired_filters:
    preview = "  ".join(f"<code>{html.escape(topic)}</code>" for topic in desired_filters)
    st.markdown(f"<div class='iot-muted'>将应用的 MQTT 主题：{preview}</div>", unsafe_allow_html=True)

action_apply, action_clear, action_note = st.columns([1.05, 1.05, 3.0], vertical_alignment="bottom")
with action_apply:
    apply_clicked = st.button(
        "应用订阅",
        type="primary",
        width="stretch",
        disabled=not connected or filter_error is not None or not desired_filters,
    )
with action_clear:
    clear_subscriptions_clicked = st.button(
        "取消全部订阅",
        width="stretch",
        disabled=not connected or not current_filters,
    )
with action_note:
    st.caption("变更订阅会取消未选中的旧主题，并清空旧消息与本次接收计数。")

notice: str | None = None
if apply_clicked and receiver is not None and receiver.is_connected and desired_filters and filter_error is None:
    before = set(receiver.subscriptions)
    try:
        receiver.set_subscriptions(desired_filters)
    except (MqttConnectionError, ValueError) as exc:
        banner(f"<b>订阅操作失败：</b>{exc}", "error")
    else:
        after = set(receiver.subscriptions)
        if after != before:
            receiver.reset_activity()
            reset_table_filters()
        notice = "订阅已应用：当前仅接收 " + "、".join(sorted(after)) if after else "订阅为空"
if clear_subscriptions_clicked and receiver is not None and receiver.is_connected:
    try:
        receiver.set_subscriptions([])
        receiver.reset_activity()
        reset_table_filters()
    except (MqttConnectionError, ValueError) as exc:
        banner(f"<b>取消订阅失败：</b>{exc}", "error")
    else:
        notice = "已取消全部订阅，当前不会接收任何主题。可重新选择内容后点击“应用订阅”。"
if notice is not None:
    st.session_state.sub_notice = notice
    st.rerun()
notice = st.session_state.pop("sub_notice", None)
if notice:
    banner(f"<b>订阅操作成功：</b>{html.escape(notice)}")

if not connected:
    section("从这里开始")
    st.markdown(
        """
        <div class="iot-steps">
          <div class="iot-step"><div class="iot-step-no">STEP 01</div><div class="iot-step-title">连接 Broker</div>
          <div class="iot-step-desc">保持左侧 Broker 地址和端口 <b>1883</b>（启用 TLS 时通常为 <b>8883</b>），点击“连接 Broker”。连接成功本身不会自动订阅任何内容。</div></div>
          <div class="iot-step"><div class="iot-step-no">STEP 02</div><div class="iot-step-title">选择并应用订阅</div>
          <div class="iot-step-desc">在上方勾选指标，可再填写站点或设备；点击“应用订阅”。例如只选温度，就只会收到温度主题。</div></div>
          <div class="iot-step"><div class="iot-step-no">STEP 03</div><div class="iot-step-title">打开发布端回放</div>
          <div class="iot-step-desc">发布消息后，本页只显示当前订阅命中的内容；可随时修改选择、取消订阅或恢复接收其他指标。</div></div>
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
    section("实时接收状态")
    cols = st.columns(4)
    with cols[0]:
        st.markdown(kpi_card("连接状态", "已连接" if online else "已断开", "", f"{status['host']}:{status['port']}"), unsafe_allow_html=True)
    with cols[1]:
        st.markdown(kpi_card("累计接收", f"{status['total']:,}", "条", f"最近接收 {last_text}"), unsafe_allow_html=True)
    with cols[2]:
        st.markdown(kpi_card("有效遥测", f"{status['valid']:,}", "条", "仅统计当前订阅命中且通过校验的消息"), unsafe_allow_html=True)
    with cols[3]:
        invalid = int(status["invalid"])
        st.markdown(kpi_card("格式异常", f"{invalid:,}", "条", "仅展示，不参与业务判断"), unsafe_allow_html=True)

    current = status["filters"]
    if current:
        chips = " ".join(f"<code>{html.escape(str(item))}</code>" for item in current)
        st.markdown(f"当前订阅（{len(current)} 项）：{chips}", unsafe_allow_html=True)
    else:
        st.markdown("<div class='iot-muted'>当前订阅：无。上方选择指标后点击“应用订阅”即可开始接收。</div>", unsafe_allow_html=True)
    if status["last_error"]:
        banner(f"<b>连接提示：</b>{html.escape(str(status['last_error']))}", "warn")
    if not online:
        banner("连接已断开。正在等待重新连接；恢复后会自动重新订阅此前主题。", "warn")

    section(f"实时消息流 · 最近 {len(records)} 条")
    if not current:
        banner("尚未订阅任何主题。请在上方选择想看的指标或输入主题过滤器，再点击“应用订阅”。")
        return
    metric_col, quality_col, query_col, reset_col = st.columns(
        [1.25, 1.2, 1.55, 0.65], vertical_alignment="bottom", gap="small",
    )
    metrics = metric_col.segmented_control(
        "指标（可多选，留空看全部）", list(METRIC_KEYS), selection_mode="multi",
        format_func=lambda key: METRICS[key].label, key="flow_metrics", width="stretch",
    )
    st.session_state.setdefault("flow_quality", "全部")
    quality = quality_col.segmented_control(
        "消息质量", ["全部", "有效", "异常"], required=True,
        key="flow_quality", width="stretch",
    )
    query = query_col.text_input(
        "主题搜索", placeholder="站点、设备、作物或主题", icon=":material/search:", key="flow_query",
    )
    reset_col.button("重置筛选", key="flow_reset", on_click=reset_table_filters, width="stretch")
    if not records:
        banner("订阅已生效，正在等待消息。可以提前设置表格筛选条件。")
        return
    visible = filter_messages(records, metrics, quality, query)
    st.caption(f"显示 {len(visible)} / {len(records)} 条　仅筛选本表，不影响订阅、接收统计和大棚预警。")
    # 读取到达顺序最新的一行，避免将不同观测时间的值拼成一组。
    latest = {}
    for record in records:
        m = record.message
        if not record.valid or not m:
            continue
        house = BY_PAIR.get((m.site, m.device))
        if house:
            ts, values = latest.setdefault(house, (m.ts, {}))
            if m.ts == ts:
                values.setdefault(m.metric, m.value)
    for house, (ts, values) in latest.items():
        for issue, advice in alerts(house, values):
            banner(f"{house.label}　{ts:%m-%d %H:%M}　{issue} · {advice}（模拟预警）", "warn")
    if not visible:
        st.info("最近的消息中没有匹配项。请调整条件或点击「重置筛选」。")
        return
    table = build_table(visible)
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
