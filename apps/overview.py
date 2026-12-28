"""园区首页。离线模拟仅在内存中运行，采集视图读取同机分析端的 SQLite。"""
from __future__ import annotations

import base64

import pandas as pd
import streamlit as st

from iot_system.config import METRIC_KEYS
from iot_system.data_source import DataSourceError, load_wide
from iot_system.farm import HOUSES, House, alerts, outlook
from iot_system.storage import TelemetryStore
from iot_system.ui import ASSETS, PLOTLY_CONFIG, banner, hero, setup_page

setup_page("园区总览")
hero("园区总览", "三座大棚的温湿度、气压和环境提醒")

controls = st.container(horizontal=True, vertical_alignment="center", gap="medium")
source = controls.segmented_control("查看数据", ["离线预览", "分析端采集"], default="离线预览",
                              required=True, label_visibility="collapsed")
preview = source == "离线预览"
store = TelemetryStore()


@st.cache_resource
def samples():
    raw = load_wide()
    return tuple(h.simulate(raw).dropna(how="all") for h in HOUSES)


@st.cache_resource
def board_component():
    image = base64.b64encode((ASSETS / "crops.webp").read_bytes()).decode()
    css = (ASSETS / "board.css").read_text(encoding="utf8").replace("CROP_ASSET", image)
    return st.components.v2.component("farm_board", html='<main id="farm"></main>',
                                      css=css, js=(ASSETS / "board.js").read_text(encoding="utf8"))


def describe(h: House, frame: pd.DataFrame):
    last = frame.iloc[-1].to_dict() if not frame.empty else {}
    issues = alerts(h, last)
    rows = []
    if not frame.empty:
        end = frame.index[-1]
        recent = frame.loc[end - pd.Timedelta(hours=24):, list(METRIC_KEYS)]
        for ts, *values in recent.itertuples(name=None):
            rows.append([int((ts - end).total_seconds() / 60), ts.strftime("%H:%M"),
                         *[float(v) if pd.notna(v) else None for v in values]])
    return dict(crop=h.crop, site=h.site, device=h.device, rows=rows, issues=issues,
                time=frame.index[-1].strftime("%Y-%m-%d %H:%M") if rows else "",
                limits=[h.temperature, h.humidity])


@st.dialog("未来 24 小时温度风险", width="large")
def forecast_dialog(i: int, cutoff: str, offline: bool):
    from iot_system.charts import future_figure
    from iot_system.forecast import MODEL_LABELS, ForecastError, run_temperature_forecast

    h = HOUSES[i]
    frame = samples()[i].loc[:cutoff].dropna(how="all") if offline else store.load_wide(
        site=h.site, device=h.device, end=cutoff)
    st.caption(f"{h.label}　截至 {cutoff}　{'离线模拟' if offline else '分析端数据库'}")
    try:
        with st.spinner("正在按时间回测三个模型…"):
            result = run_temperature_forecast(frame)
    except ForecastError as exc:
        st.warning(str(exc))
        st.caption("请继续回放，或在分析端停止采集后导入三棚模拟历史。")
        return
    series = result.future[result.recommended]
    risk = not series.between(*h.temperature).all()
    banner(outlook(h, series), "warn" if risk else "")
    st.plotly_chart(future_figure(result, [result.recommended]), theme=None, config=PLOTLY_CONFIG)
    st.caption(f"回测优选模型为{MODEL_LABELS[result.recommended]}。以最后一个观测小时为起点，仅作课程演示。")


if preview:
    try:
        frames = samples()
    except DataSourceError as exc:
        st.error(str(exc))
        st.stop()
    playing = controls.toggle("自动回放", value=True)
    st.session_state.setdefault("step", max(1, len(frames[0]) - 101))
else:
    playing = False
    store.initialize()
    st.caption("每 2 秒读取本机分析端数据库，按最新观测时间展示。离线导入的数据也会显示。")


@st.fragment(run_every=2.0 if (not preview or playing) else None)
def dashboard():
    if preview:
        end = st.session_state.step
        if playing:
            end = end + 1 if end < len(frames[0]) else max(1, end - 100)
            st.session_state.step = end
        data = [describe(h, frame.iloc[:end]) for h, frame in zip(HOUSES, frames)]
    else:
        data = [describe(h, store.recent_wide(h.site, h.device)) for h in HOUSES]
        if not any(d["rows"] for d in data):
            st.info("暂无大棚数据。在同机分析端启动采集，再从发布端选择「智慧农业」开始回放。也可以在分析端直接导入三棚模拟历史。")
    result = board_component()(data=data, key=f"board_{preview}", on_forecast_change=lambda: None)
    if result.forecast is not None:
        i = int(result.forecast)
        if 0 <= i < len(HOUSES) and data[i]["time"]:
            forecast_dialog(i, data[i]["time"], preview)


dashboard()
st.caption("2014 年气象数据模拟　·　预警和建议使用课堂示例阈值，不作为种植依据。")
