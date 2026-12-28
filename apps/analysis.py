"""分析端：独立订阅 → SQLite 持久化 → 实时/历史/相关性/预测。"""

from __future__ import annotations

from datetime import date, datetime

import pandas as pd
import streamlit as st

from iot_system.analytics import correlation_matrix, correlation_value, metric_summary
from iot_system.charts import (
    backtest_figure,
    correlation_figure,
    future_figure,
    history_figure,
    overview_figure,
    scatter_figure,
)
from iot_system.config import (
    ALL_TELEMETRY_TOPIC,
    DEFAULT_BROKER_HOST,
    DEFAULT_BROKER_PORT,
    DEFAULT_HOLDOUT_DAYS,
    DEFAULT_HORIZON_HOURS,
    METRICS,
    METRIC_KEYS,
    format_value,
)
from iot_system.data_source import load_wide, select_window
from iot_system.forecast import (
    MODEL_LABELS,
    MODEL_ORDER,
    ForecastError,
    ForecastResult,
    run_temperature_forecast,
)
from iot_system.mqtt_client import AnalysisCollector, MqttConnectionError
from iot_system.storage import TelemetryStore
from iot_system.farm import BY_PAIR, HOUSES, alerts, outlook
from iot_system.ui import PLOTLY_CONFIG, banner, broker_security_inputs, hero, kpi_card, pill, section, setup_page

setup_page("数据分析舱")

store = TelemetryStore()
store.initialize()


@st.cache_data(show_spinner=False, ttl=60)
def cached_forecast(
    db_path: str,
    site: str,
    device: str,
    signature: tuple[int, str, str],
    horizon_hours: int,
    holdout_days: int,
) -> ForecastResult:
    local_store = TelemetryStore(db_path)
    local_wide = local_store.load_wide(site=site, device=device)
    return run_temperature_forecast(local_wide, horizon_hours=horizon_hours, holdout_days=holdout_days)


def stop_collector() -> None:
    collector: AnalysisCollector | None = st.session_state.get("analysis_collector")
    if collector is not None:
        collector.disconnect()
    st.session_state.pop("analysis_collector", None)


hero(
    "数据分析舱",
    "分棚查看历史环境变化、指标关联和未来 24 小时温度风险。",
    role="数据处理与分析端  /  ANALYST",
    eyebrow="SUBSCRIBE  ·  STORE  ·  EXPLAIN  ·  FORECAST",
    number="03",
)

collector: AnalysisCollector | None = st.session_state.get("analysis_collector")
collecting = bool(collector is not None and collector.is_connected)
collector_present = collector is not None

with st.sidebar:
    st.markdown("## 数据采集")
    st.caption("分析端直接连接 Broker 订阅并入库，不依赖订阅端页面。")
    host = st.text_input("Broker 地址", value=DEFAULT_BROKER_HOST, key="analysis_host", disabled=collector_present)
    port = st.number_input(
        "端口", min_value=1, max_value=65535, value=DEFAULT_BROKER_PORT, step=1,
        key="analysis_port", disabled=collector_present,
    )
    with st.expander("传输安全与账号"):
        security = broker_security_inputs("analysis", disabled=collector_present)
    if st.button("启动采集并写入", type="primary", width="stretch", disabled=collector_present):
        new_collector = AnalysisCollector(host.strip(), int(port), store, security=security)
        try:
            new_collector.connect()
            new_collector.subscribe(ALL_TELEMETRY_TOPIC)
        except (MqttConnectionError, ValueError) as exc:
            new_collector.disconnect()
            banner(f"<b>启动采集失败：</b>{exc}", "error")
        else:
            st.session_state.analysis_collector = new_collector
            st.rerun()
    if st.button("停止采集", width="stretch", disabled=not collector_present):
        stop_collector()
        st.rerun()
    if collecting and collector is not None:
        st.markdown(pill("分析端订阅中", "on"), unsafe_allow_html=True)
        st.caption(f"客户端 ID：`{collector.client_id}`")
    elif collector_present:
        st.markdown(pill("正在重连 Broker", "off"), unsafe_allow_html=True)
    else:
        st.markdown(pill("采集未启动", "off"), unsafe_allow_html=True)
    st.divider()
    st.markdown("## 数据视图")
    st.button("刷新数据与图表", width="stretch")
    st.caption(f"本地数据库：`{store.path.name}`")
    st.caption("先让发布端回放完整历史，再查看预测标签页，模型会使用数据库中已接收的全部数据。")
    if st.button("导入三棚模拟历史", width="stretch", disabled=collector_present,
                 help="仅限演示。每棚独立入库，不修改原始测点。验收时请使用空数据库。"):
        with st.spinner("正在生成三座大棚的历史记录…"):
            raw = load_wide()
            added = sum(store.import_wide(h.simulate(raw), site=h.site, device=h.device)[0] for h in HOUSES)
        st.success(f"本次新增 {added:,} 条模拟读数，重复记录已跳过。")
    if st.button("导入原始数据（离线全量）", width="stretch", help="直接读取 data/raw 三份文件并幂等写入 SQLite，用于快速补齐演示/预测所需历史；正常联调仍走 MQTT 回放。"):
        with st.spinner("正在展开原始文件并写入数据库…"):
            raw_wide = load_wide()
            inserted, duplicates = store.import_wide(raw_wide)
        st.success(
            f"原始数据导入完成：新增 {inserted:,} 条，重复忽略 {duplicates:,} 条。"
        )
        st.rerun()


@st.fragment(run_every=1.0)
def collection_status() -> None:
    live: AnalysisCollector | None = st.session_state.get("analysis_collector")
    stats: dict[str, object] = live.stats() if live is not None else {}
    online = bool(stats.get("connected", False))
    db_counts = store.counts()
    cols = st.columns(4)
    with cols[0]:
        st.markdown(
            kpi_card("订阅服务", "采集中" if online else ("重连中" if live is not None else "未启动"), "",
                     f"{stats.get('host', DEFAULT_BROKER_HOST)}:{stats.get('port', DEFAULT_BROKER_PORT)} · SQLite 持久化" if live is not None else "在左侧启动采集"),
            unsafe_allow_html=True,
        )
    with cols[1]:
        inserted = int(stats.get("inserted", 0))
        duplicates = int(stats.get("duplicates", 0))
        st.markdown(kpi_card("本次写入", f"{inserted:,}", "条", f"重复投递 {duplicates:,} 条已幂等忽略"), unsafe_allow_html=True)
    with cols[2]:
        st.markdown(kpi_card("数据库总观测", f"{db_counts['total']:,}", "条", "温 / 湿 / 压三类读数合计"), unsafe_allow_html=True)
    with cols[3]:
        invalid = int(stats.get("invalid", 0))
        write_errors = int(stats.get("write_errors", 0))
        st.markdown(kpi_card("异常消息", f"{invalid + write_errors:,}", "条", f"格式异常 {invalid} · 写入错误 {write_errors}"), unsafe_allow_html=True)
    if live is not None and (stats.get("last_error") or stats.get("write_error")):
        detail = stats.get("write_error") or stats.get("last_error")
        banner(f"<b>采集提示：</b>{detail}", "warn")


section("采集状态")
collection_status()
devices = store.devices()
if not devices:
    section("数据库还是空的")
    banner(
        "<b>第一步：</b>在左侧点击“启动采集并写入”，分析端会订阅 <code>iot/+/+/+</code>。"
        "然后打开发布端，选择日期范围并开始回放。收到消息后，点击左侧“刷新数据与图表”。"
    )
    st.markdown(
        """
        <div class="iot-steps">
          <div class="iot-step"><div class="iot-step-no">01 · 启动</div><div class="iot-step-title">启动采集</div>
          <div class="iot-step-desc">Mosquitto 服务保持运行，本页点击“启动采集并写入”。无需打开其他端口。</div></div>
          <div class="iot-step"><div class="iot-step-no">02 · 回放</div><div class="iot-step-title">发布端发送数据</div>
          <div class="iot-step-desc">打开 127.0.0.1:8501，连接并开始回放。默认完整回放约 2 分 44 秒。</div></div>
          <div class="iot-step"><div class="iot-step-no">03 · 分析</div><div class="iot-step-title">刷新查看结果</div>
          <div class="iot-step-desc">上方写入计数自动更新；点击“刷新数据与图表”即可查看最新曲线和预测。</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.stop()

device_pairs = sorted((site, device) for site, device, _ in devices)
toolbar_left, toolbar_right = st.columns([3.2, 1.1], vertical_alignment="bottom")
with toolbar_left:
    chosen_device = st.selectbox(
        "当前分析测点",
        options=device_pairs,
        format_func=lambda pair: (BY_PAIR[pair].label + "　" if pair in BY_PAIR else "") + f"{pair[0]} / {pair[1]}",
        key="analysis_device",
    )
with toolbar_right:
    st.caption(f"视图刷新于 {datetime.now():%H:%M:%S}")

site, device = chosen_device
house = BY_PAIR.get(chosen_device)
wide = store.load_wide(site=site, device=device)
if wide.empty:
    banner("该测点当前没有可读取的数据，请稍后刷新。", "warn")
    st.stop()

obs_min, obs_max = pd.Timestamp(wide.index.min()), pd.Timestamp(wide.index.max())
signature = store.signature()
tabs = st.tabs(["实时监控", "历史曲线", "相关性", "温度预测"])


def latest_caption(metric: str) -> str:
    series = wide[metric].dropna()
    if series.empty:
        return "该指标暂无有效观测"
    spec = METRICS[metric]
    digits = max(1, spec.decimals)
    if len(series) >= 2:
        delta = float(series.iloc[-1] - series.iloc[-2])
        return f"较上次 {delta:+.{digits}f} {spec.unit} · {series.index[-1]:%m-%d %H:%M}"
    return f"首次观测 · {series.index[-1]:%m-%d %H:%M}"


with tabs[0]:
    st.caption("最新有效读数和最近一段观测时间的连续曲线。横轴沿用 2014 年的原始观测时间，不表示当前实时时钟。")
    cols = st.columns(3)
    for col, metric in zip(cols, METRIC_KEYS):
        series = wide[metric].dropna()
        value = float(series.iloc[-1]) if not series.empty else None
        with col:
            st.markdown(
                kpi_card(
                    f"{METRICS[metric].label} · 最新读数",
                    "—" if value is None else format_value(metric, value),
                    METRICS[metric].unit,
                    latest_caption(metric),
                ),
                unsafe_allow_html=True,
            )
    if house:
        st.caption(f"{house.label}　模拟预警范围　{house.temperature[0]}–{house.temperature[1]} °C　{house.humidity[0]}–{house.humidity[1]} %RH")
        for issue, advice in alerts(house, wide.iloc[-1].to_dict()):
            banner(f"{issue} · {advice}（演示建议）", "warn")
    window_label = st.radio(
        "观察窗口（相对最新观测时间）",
        ["最近 6 小时", "最近 24 小时", "最近 3 天", "最近 7 天", "全部"],
        index=1,
        horizontal=True,
        key="live_window",
    )
    window_hours = {"最近 6 小时": 6, "最近 24 小时": 24, "最近 3 天": 72, "最近 7 天": 168, "全部": None}[window_label]
    latest_observation = wide.dropna(how="all").index.max()
    live_wide = wide if window_hours is None else wide.loc[wide.index >= latest_observation - pd.Timedelta(hours=window_hours)]
    st.plotly_chart(overview_figure(live_wide), theme=None, config=PLOTLY_CONFIG)
    st.caption(f"当前窗口包含 {len(live_wide):,} 个观测时间戳；折线在缺失值处断开，原始缺失不会被替换成 0。")
    with st.expander("最近 8 组观测记录"):
        recent = wide.dropna(how="all").tail(8).sort_index(ascending=False).reset_index()
        recent.columns = ["观测时间", "温度（°C）", "湿度（%RH）", "气压（hPa）"]
        st.dataframe(recent, hide_index=True, width="stretch")

with tabs[1]:
    st.caption("按日期范围查看原始折线和日均值。原始数据采样间隔不规则，因此保留真实时间轴，不做等间隔美化。")
    filter_col1, filter_col2 = st.columns([1.4, 2.2], vertical_alignment="bottom")
    with filter_col1:
        history_dates = st.date_input(
            "观测日期范围",
            value=(obs_min.date(), obs_max.date()),
            min_value=obs_min.date(),
            max_value=obs_max.date(),
            key="history_dates",
        )
    with filter_col2:
        history_metric = st.radio(
            "查看指标",
            options=list(METRIC_KEYS),
            format_func=lambda m: f"{METRICS[m].label} {METRICS[m].unit}",
            horizontal=True,
            key="history_metric",
        )
    if isinstance(history_dates, (tuple, list)) and len(history_dates) == 2:
        hs, he = history_dates
    else:
        hs, he = obs_min.date(), obs_max.date()
    if hs > he:
        banner("<b>日期范围无效：</b>开始日期不能晚于结束日期。", "warn")
    else:
        history_wide = select_window(wide, hs, he)
        if history_wide.empty:
            banner("所选范围内没有观测数据。", "warn")
        else:
            st.plotly_chart(history_figure(history_wide, history_metric), theme=None, config=PLOTLY_CONFIG)
            summary = metric_summary(history_wide)
            display = summary.drop(columns=["metric"]).set_index("指标")
            for column in ["最小值", "最大值", "均值", "中位数", "标准差"]:
                display[column] = display[column].map(lambda value: f"{value:.2f}" if pd.notna(value) else "—")
            st.markdown("**当前范围内统计**")
            st.dataframe(display, width="stretch")
            export = history_wide.reset_index()
            export.columns = ["观测时间", "温度（°C）", "湿度（%RH）", "气压（hPa）"]
            st.download_button(
                "下载当前范围 CSV",
                data=export.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"environment_history_{hs}_{he}.csv",
                mime="text/csv",
            )

with tabs[2]:
    st.caption("使用每个指标对都同时非空的观测计算相关系数，避免把缺失值当作 0。相关只说明共同变化，不能直接解释为因果。")
    method_label = st.radio("相关系数类型", ["Pearson 线性相关", "Spearman 秩相关"], horizontal=True, key="corr_method")
    method = "pearson" if method_label.startswith("Pearson") else "spearman"
    corr = correlation_matrix(wide, method=method)
    left, right = st.columns([1.02, 1.16], gap="large")
    with left:
        st.markdown("**相关系数矩阵**")
        st.plotly_chart(correlation_figure(corr), theme=None, config=PLOTLY_CONFIG)
        st.caption("颜色由浅到深表示相关系数从 −1 增至 1，格内数字为相关系数。")
    with right:
        st.markdown("**两两散点与线性趋势**")
        select_x, select_y = st.columns(2)
        with select_x:
            x_metric = st.selectbox("横轴指标", options=list(METRIC_KEYS), index=0, format_func=lambda m: f"{METRICS[m].label} {METRICS[m].unit}", key="corr_x")
        with select_y:
            y_metric = st.selectbox("纵轴指标", options=list(METRIC_KEYS), index=1, format_func=lambda m: f"{METRICS[m].label} {METRICS[m].unit}", key="corr_y")
        if x_metric == y_metric:
            banner("请选择两个不同的指标来观察散点关系。", "warn")
        else:
            r_value, n_pairs = correlation_value(wide, x_metric, y_metric, method=method)
            strength = "极弱或几乎无单调关系"
            if pd.notna(r_value):
                magnitude = abs(r_value)
                strength = "强" if magnitude >= 0.7 else ("中等" if magnitude >= 0.4 else ("弱" if magnitude >= 0.2 else "极弱或几乎无关系"))
                direction = "正" if r_value > 0 else "负"
                summary_text = f"<b>{method_label} r = {r_value:.3f}</b>，n = {n_pairs:,}。呈{direction}向{strength}相关。"
            else:
                summary_text = f"同时有效的样本只有 {n_pairs} 个，无法计算相关系数。"
            banner(summary_text)
            st.plotly_chart(scatter_figure(wide, x_metric, y_metric), theme=None, config=PLOTLY_CONFIG)
            st.caption("橙色实线为普通最小二乘线性趋势，仅用于直观辅助；Spearman 秩相关下线性趋势的参考意义有限。")

with tabs[3]:
    st.caption("默认目标是温度。先按整点取小时均值，再用时间外回测比较基线；预测曲线仅代表统计模型的估计，不是确定事实。")
    settings_left, settings_right, settings_note = st.columns([1.3, 1.5, 3.0], vertical_alignment="bottom")
    with settings_left:
        horizon_hours = st.radio("预测时长", [6, 12, 24], index=2, horizontal=True, format_func=lambda h: f"{h} 小时", key="forecast_horizon")
    with settings_right:
        holdout_days = st.slider("回测期长度", min_value=3, max_value=14, value=DEFAULT_HOLDOUT_DAYS, step=1, key="forecast_holdout", format="%d 天")
    with settings_note:
        st.caption("训练 / 回测按时间切分，不随机打乱；每次仅用预测起点之前的数据。")
    try:
        result = cached_forecast(str(store.path), site, device, signature, int(horizon_hours), int(holdout_days))
    except ForecastError as exc:
        result = None
        banner(f"<b>暂时还不能给出预测：</b>{exc}", "warn")
    if result is not None:
        if house:
            section(f"{house.label} · 未来 {horizon_hours} 小时风险")
            predicted = result.future[result.recommended]
            warning = not predicted.between(*house.temperature).all()
            banner(outlook(house, predicted), "warn" if warning else "")
            st.caption(f"按回测优选模型「{MODEL_LABELS[result.recommended]}」与模拟阈值 {house.temperature[0]}–{house.temperature[1]} °C 计算。仅供演示。")
        recommended_metrics = result.metrics.loc[result.recommended]
        cards = st.columns(4)
        values = [
            ("回测优选模型", MODEL_LABELS[result.recommended], "", "按时间外 RMSE 最低选择"),
            ("RMSE", f"{recommended_metrics['RMSE']:.2f}", "°C", f"{len(result.actual):,} 个小时回测点"),
            ("MAE", f"{recommended_metrics['MAE']:.2f}", "°C", "平均绝对误差"),
            ("R²", f"{recommended_metrics['R²']:.3f}", "", "1 为完美拟合，越接近 1 越好"),
        ]
        for col, (label, value, unit, caption) in zip(cards, values):
            with col:
                st.markdown(kpi_card(label, value, unit, caption), unsafe_allow_html=True)
        interp_total = sum(result.interpolated_hours.values())
        banner(
            f"<b>时间切分：</b>训练 {result.train_start:%Y-%m-%d %H:%M} 至 {result.train_end:%Y-%m-%d %H:%M}；"
            f"回测 {result.test_start:%Y-%m-%d %H:%M} 至 {result.test_end:%Y-%m-%d %H:%M}。"
            f"小时聚合覆盖 {len(result.hourly):,} 小时；为构造连续序列，在短内部缺口按时间线性插值，"
            f"温度 {result.interpolated_hours['temperature']} 小时、湿度 {result.interpolated_hours['humidity']} 小时、"
            f"气压 {result.interpolated_hours['pressure']} 小时。"
        )
        shown_models = st.multiselect(
            "图中对比模型",
            options=list(MODEL_ORDER),
            default=["seasonal_naive", "multi_ridge"],
            format_func=lambda name: MODEL_LABELS[name],
            key="forecast_models",
        )
        section(f"时间外回测 · 最后 {holdout_days} 天")
        st.plotly_chart(backtest_figure(result, shown_models), theme=None, config=PLOTLY_CONFIG)
        st.caption("深绿色实线为实际小时温度，橙色为直接多步岭回归（选中时），灰色为基线预测。基线越简单越容易看出模型是否真正有增益。")
        metrics_display = result.metrics[["模型", "MAE", "RMSE", "R²"]].copy()
        for column in ["MAE", "RMSE", "R²"]:
            metrics_display[column] = metrics_display[column].round(3)
        st.dataframe(metrics_display, hide_index=True, width="stretch")
        st.caption("回测期也按每 24 小时滚动一次起点；日周期基线直接复用前一日的 24 个真实小时值，岭回归使用起点可获得的温湿度、气压历史特征及目标时刻的日历特征。")
        section(f"下一段预测 · 未来 {horizon_hours} 小时")
        st.markdown(
            f"<span class='iot-muted'>已知最后一个小时为 <b>{result.hourly.index[-1]:%Y-%m-%d %H:%M}</b>；"
            f"预测区间为 <b>{result.future.index[0]:%Y-%m-%d %H:%M}</b> 至 <b>{result.future.index[-1]:%Y-%m-%d %H:%M}</b>。"
            "下图只展示最近 48 小时真实值作为背景。</span>",
            unsafe_allow_html=True,
        )
        st.plotly_chart(future_figure(result, shown_models), theme=None, config=PLOTLY_CONFIG)
        st.caption("右侧浅绿区域为未来预测区间：橙色为岭回归模型（选中时），灰色为基线。未来真实值尚未发生，不能用这部分计算误差；模型优劣只参考上方的历史时间外回测。")
        download_frame = result.future.copy()
        download_frame.index.name = "观测时间"
        download_frame.columns = [MODEL_LABELS[column] for column in download_frame.columns]
        st.download_button(
            f"下载未来 {horizon_hours} 小时预测 CSV",
            data=download_frame.to_csv(float_format="%.3f").encode("utf-8-sig"),
            file_name=f"temperature_forecast_{result.future.index[0]:%Y%m%d_%H%M}.csv",
            mime="text/csv",
        )
