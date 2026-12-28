"""发布端：读取历史观测，按观测时间顺序通过 MQTT 回放三类指标。"""

from __future__ import annotations

from datetime import date

import streamlit as st

from iot_system.config import (
    DEFAULT_BROKER_HOST,
    DEFAULT_BROKER_PORT,
    DEFAULT_DEVICE,
    DEFAULT_REPLAY_INTERVAL,
    DEFAULT_SITE,
    METRICS,
    METRIC_KEYS,
    format_value,
)
from iot_system.data_source import DataSourceError, file_time_bounds, load_wide, select_window
from iot_system.mqtt_client import MqttConnectionError, TelemetryPublisher
from iot_system.farm import HOUSES
from iot_system.replay import ReplayRunner, ReplaySnapshot
from iot_system.ui import (
    PLOTLY_CONFIG,
    banner,
    broker_security_inputs,
    hero,
    kpi_card,
    pill,
    section,
    setup_page,
)

setup_page("数据发布台")


@st.cache_data(show_spinner=False)
def load_dataset():
    return load_wide()


def duration_text(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    if seconds >= 60:
        return f"{seconds // 60} 分 {seconds % 60} 秒"
    return f"{seconds} 秒"


STATE_LABELS = {
    "idle": ("待命", "off"),
    "running": ("发布中", "on"),
    "paused": ("已暂停", "off"),
    "stopping": ("正在停止", "off"),
    "finished": ("回放完成", "on"),
    "stopped": ("已停止", "off"),
    "error": ("发布出错", "warn"),
}


def disconnect_publisher() -> None:
    runner: ReplayRunner | None = st.session_state.get("pub_runner")
    if runner is not None:
        runner.stop()
        runner.join(timeout=1.0)
    client: TelemetryPublisher | None = st.session_state.get("pub_client")
    if client is not None:
        client.disconnect()
    st.session_state.pop("pub_client", None)
    st.session_state.pop("pub_runner", None)


hero(
    "数据发布台",
    "回放原始气象记录，或为三座大棚模拟传感器数据。",
    role="发布端  /  PUBLISHER",
    eyebrow="SENSOR REPLAY  ·  MQTT QOS 1",
    number="01",
)

try:
    wide = load_dataset()
    first_ts, last_ts = file_time_bounds(wide)
except DataSourceError as exc:
    banner(f"<b>无法读取原始数据：</b>{exc}", "error")
    st.stop()

client: TelemetryPublisher | None = st.session_state.get("pub_client")
runner: ReplayRunner | None = st.session_state.get("pub_runner")
connected = bool(client is not None and client.is_connected)
client_present = client is not None
snapshot: ReplaySnapshot | None = runner.snapshot() if runner is not None else None
active = bool(snapshot is not None and snapshot.is_active)

mode = st.segmented_control("数据来源", ["课程验收", "智慧农业"], default="课程验收",
                            required=True, disabled=active, key="source_mode")
farm = mode == "智慧农业"
houses = ()
if farm:
    selected = st.multiselect("回放大棚", list(range(len(HOUSES))), default=list(range(len(HOUSES))),
                              format_func=lambda i: HOUSES[i].label, key="pub_houses", disabled=active)
    houses = tuple(HOUSES[i] for i in selected)
    if not houses:
        st.warning("请选择至少一个大棚")
    else:
        st.caption("模拟读数沿用原始观测时间和缺测位置。 " + "　".join(
            f"{h.crop}  {h.site}/{h.device}" for h in houses))
else:
    st.caption("原始三指标按观测时间回放。默认全量共 24,617 条，保留缺测。")

with st.sidebar:
    st.markdown("## 连接控制")
    st.caption("本机演示使用 127.0.0.1；跨主机时填写 Broker 电脑的局域网 IP。")
    host = st.text_input("Broker 地址", value=DEFAULT_BROKER_HOST, key="pub_host", disabled=client_present or active)
    port = st.number_input(
        "端口", min_value=1, max_value=65535, value=DEFAULT_BROKER_PORT, step=1,
        key="pub_port", disabled=client_present or active,
    )
    site = st.text_input("站点标识 site", value=DEFAULT_SITE, max_chars=32, key="pub_site", disabled=farm or client_present or active)
    device = st.text_input("设备标识 device", value=DEFAULT_DEVICE, max_chars=32, key="pub_device", disabled=farm or client_present or active)
    st.caption("农业模式使用各棚固定测点，上方标识仅在课程模式生效。" if farm else "站点和设备决定 MQTT 主题。")
    with st.expander("传输安全与账号"):
        security = broker_security_inputs("pub", disabled=client_present or active)
    if st.button("连接 Broker", type="primary", width="stretch", disabled=client_present or active):
        try:
            new_client = TelemetryPublisher(host.strip(), int(port), security=security)
            new_client.connect()
        except (MqttConnectionError, ValueError) as exc:
            banner(f"<b>连接失败：</b>{exc}", "error")
        else:
            st.session_state.pub_client = new_client
            st.rerun()
    if st.button("断开连接", width="stretch", disabled=not client_present and not active):
        disconnect_publisher()
        st.rerun()
    if connected and client is not None:
        st.markdown(pill("Broker 已连接", "on"), unsafe_allow_html=True)
        st.caption(f"客户端 ID：`{client.client_id}`")
    elif active:
        st.markdown(pill("正在回放", "on"), unsafe_allow_html=True)
    elif client_present:
        st.markdown(pill("正在重连 Broker", "off"), unsafe_allow_html=True)
        if client is not None and client.last_error:
            st.caption(client.last_error)
    else:
        st.markdown(pill("尚未连接", "off"), unsafe_allow_html=True)
        if client is not None and client.last_error:
            st.caption(client.last_error)
    st.divider()
    st.caption("演示顺序：Broker → 分析端 → 订阅端 → 发布端。QoS 1 可能重复投递，分析端使用幂等写入去重。")

section("原始数据概览")
overview_cols = st.columns(4)
cards = [
    ("观测日数", f"{wide.index.normalize().nunique():,}", "天", f"{first_ts:%Y-%m-%d} 至 {last_ts:%Y-%m-%d}"),
    ("对齐时间戳", f"{len(wide):,}", "条", "三个指标共用同一时间索引"),
    ("三项完整观测", f"{int(wide.notna().all(axis=1).sum()):,}", "条", "原始缺失不填零、不伪造"),
    ("原始采样点", f"{int(wide.notna().sum().sum()):,}", "个", "温度 · 湿度 · 气压合计"),
]
for col, (label, value, unit, caption) in zip(overview_cols, cards):
    with col:
        st.markdown(kpi_card(label, value, unit, caption), unsafe_allow_html=True)

section("回放参数")
control_left, control_mid, control_right = st.columns([1.25, 1.15, 1.2])
with control_left:
    date_value = st.date_input(
        "观测日期范围（含首尾）",
        value=(first_ts.date(), last_ts.date()),
        min_value=first_ts.date(),
        max_value=last_ts.date(),
        key="pub_dates",
        disabled=active,
    )
with control_mid:
    selected_metrics = st.multiselect(
        "发布指标",
        options=list(METRIC_KEYS),
        default=list(METRIC_KEYS),
        format_func=lambda key: f"{METRICS[key].label} · {METRICS[key].unit}",
        key="pub_metrics",
        disabled=active,
    )
with control_right:
    interval = st.slider(
        "每个时间戳的间隔（秒）",
        min_value=0.01,
        max_value=1.0,
        value=float(DEFAULT_REPLAY_INTERVAL),
        step=0.01,
        key="pub_interval",
        disabled=active,
        help="间隔越小回放越快。全部 8222 个时间戳、每个 0.02 秒约需 2 分 44 秒。",
    )

start_date: date
end_date: date
if isinstance(date_value, (tuple, list)):
    if len(date_value) == 2:
        start_date, end_date = date_value
    elif len(date_value) == 1:
        start_date = end_date = date_value[0]
    else:
        start_date, end_date = first_ts.date(), last_ts.date()
else:
    start_date = end_date = date_value

if start_date > end_date:
    banner("<b>日期范围无效：</b>开始日期不能晚于结束日期。", "warn")
    selected_wide = wide.iloc[0:0]
else:
    selected_wide = select_window(wide, start_date, end_date, selected_metrics)

planned_messages = int(selected_wide[selected_metrics].notna().sum().sum()) if selected_metrics else 0
if farm:
    planned_messages *= len(houses)
planned_ticks = int(selected_wide[selected_metrics].notna().any(axis=1).sum()) if selected_metrics else 0
estimate = duration_text(planned_ticks * float(interval))
plan_cols = st.columns(4)
plan_values = [
    ("本次计划消息", f"{planned_messages:,}", "条", "空读数自动跳过"),
    ("涉及时间戳", f"{planned_ticks:,}", "个", "按观测时间升序发送"),
    ("预计用时", estimate, "", f"每个时间戳间隔 {float(interval):.2f} 秒"),
    ("发布目标", f"{len(houses)} 座大棚" if farm else f"{site.strip() or '—'}/{device.strip() or '—'}", "", "主题：iot/site/device/metric"),
]
for col, (label, value, unit, caption) in zip(plan_cols, plan_values):
    with col:
        st.markdown(kpi_card(label, value, unit, caption), unsafe_allow_html=True)

section("回放控制")
actions = st.columns(4)
with actions[0]:
    start_clicked = st.button("开始回放", type="primary", width="stretch", disabled=not connected or planned_messages == 0 or active)
with actions[1]:
    pause_clicked = st.button("暂停", width="stretch", disabled=not active or (snapshot is not None and snapshot.state == "paused"))
with actions[2]:
    resume_clicked = st.button("继续", width="stretch", disabled=not active or (snapshot is not None and snapshot.state != "paused"))
with actions[3]:
    stop_clicked = st.button("停止", width="stretch", disabled=not active)

if start_clicked and client is not None and selected_metrics:
    new_runner = ReplayRunner(client.publish, site=site.strip(), device=device.strip(), houses=houses)
    try:
        new_runner.start(selected_wide, selected_metrics, interval=float(interval))
    except (ValueError, RuntimeError) as exc:
        banner(f"<b>无法开始回放：</b>{exc}", "error")
    else:
        st.session_state.pub_runner = new_runner
        st.rerun()
if pause_clicked and runner is not None:
    runner.pause()
    st.rerun()
if resume_clicked and runner is not None:
    runner.resume()
    st.rerun()
if stop_clicked and runner is not None:
    runner.stop()
    st.rerun()


@st.fragment(run_every=0.6)
def live_status() -> None:
    live_client: TelemetryPublisher | None = st.session_state.get("pub_client")
    live_runner: ReplayRunner | None = st.session_state.get("pub_runner")
    is_online = bool(live_client is not None and live_client.is_connected)
    live_snapshot = live_runner.snapshot() if live_runner is not None else None
    state = live_snapshot.state if live_snapshot is not None else "idle"
    if active and state in {"stopped", "error"}:
        st.rerun()
    state_text, state_kind = STATE_LABELS.get(state, (state, "off"))

    cols = st.columns(4)
    with cols[0]:
        st.markdown(
            kpi_card("Broker 连接", "在线" if is_online else "离线", "", live_client.host + f":{live_client.port}" if live_client else "点击左侧按钮连接"),
            unsafe_allow_html=True,
        )
    with cols[1]:
        st.markdown(
            kpi_card("回放状态", state_text, "", f"当前序号 {live_snapshot.seq:,}" if live_snapshot else "等待开始"),
            unsafe_allow_html=True,
        )
    with cols[2]:
        st.markdown(
            kpi_card("已发送消息", f"{live_snapshot.sent_messages:,}" if live_snapshot else "0", "条",
                     f"计划 {live_snapshot.planned_messages:,} 条" if live_snapshot else "连接后选择范围"),
            unsafe_allow_html=True,
        )
    with cols[3]:
        last_time = f"{live_snapshot.last_timestamp:%Y-%m-%d %H:%M}" if live_snapshot and live_snapshot.last_timestamp else "—"
        st.markdown(
            kpi_card("最近观测时间", last_time, "", "回放保留原始观测时间" if live_snapshot else "等待第一条数据"),
            unsafe_allow_html=True,
        )

    if live_snapshot is not None:
        st.progress(live_snapshot.progress, text=f"回放进度 · {live_snapshot.completed_ticks:,}/{live_snapshot.planned_ticks:,} 个时间戳")
        if live_snapshot.last_values:
            parts = "　".join(
                f"{METRICS[m].label} <b>{format_value(m, v)} {METRICS[m].unit}</b>"
                for m, v in live_snapshot.last_values.items()
            )
            source = live_snapshot.last_source
            banner(f"{source} · 最近一组读数：{parts}　<span style='color:#718096'>观测于 {last_time}</span>")
        if live_snapshot.error:
            banner(f"<b>发布中断：</b>{live_snapshot.error}", "error")
        elif live_snapshot.state == "finished":
            if active:
                st.rerun()
            banner("回放完成。请在接收端核对本次订阅范围和计数。")
        elif not is_online:
            banner("发布连接已断开。历史回放可重新连接后从头开始；已入库的数据不受影响。", "warn")


live_status()
