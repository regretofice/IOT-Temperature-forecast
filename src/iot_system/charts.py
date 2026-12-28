"""温室与原始测点共用图表。"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .analytics import linear_fit
from .config import METRICS, METRIC_KEYS
from .forecast import MODEL_LABELS, MODEL_ORDER, ForecastResult

INK = "#144c3b"
WHITE = "#ffffff"
ORANGE = "#e67b21"
RULE = "#e4eee8"
MUTED = "#637987"
MID_GREY = "#a3a3a3"
DARK_GREY = "#aacbbc"
HOVER = "#eaf7ef"
FONT = '"Helvetica Neue", Inter, Arial, "Microsoft YaHei", sans-serif'


def _base_layout(
    fig: go.Figure,
    *,
    height: int,
    legend: bool = True,
    hovermode: str = "x unified",
) -> go.Figure:
    """共同坐标系统：深绿坐标轴、浅灰水平网格、左对齐的顶部图例。"""

    fig.update_layout(
        height=height,
        margin=dict(l=24, r=20, t=68, b=44),
        paper_bgcolor=WHITE,
        plot_bgcolor=WHITE,
        colorway=[INK, MUTED, MID_GREY, ORANGE],
        font=dict(family=FONT, size=13, color=INK),
        hoverlabel=dict(
            bgcolor=WHITE,
            bordercolor=INK,
            font=dict(family=FONT, size=13, color=INK),
        ),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.035,
            xanchor="left",
            x=0,
            bgcolor=WHITE,
            bordercolor=WHITE,
            borderwidth=0,
            font=dict(family=FONT, size=13, color=INK),
            itemsizing="constant",
        )
        if legend
        else dict(),
        showlegend=legend,
        hovermode=hovermode,
        transition=dict(duration=320),
    )
    fig.update_xaxes(
        showgrid=False,
        showline=True,
        linecolor=INK,
        linewidth=1,
        mirror=False,
        zeroline=False,
        ticks="outside",
        tickcolor=INK,
        ticklen=4,
        tickwidth=1,
        tickfont=dict(family=FONT, size=11, color=INK),
        automargin=True,
    )
    fig.update_yaxes(
        showgrid=True,
        gridcolor=RULE,
        gridwidth=1,
        showline=True,
        linecolor=INK,
        linewidth=1,
        zeroline=False,
        ticks="outside",
        tickcolor=INK,
        ticklen=4,
        tickwidth=1,
        tickfont=dict(family=FONT, size=11, color=INK),
        title_font=dict(family=FONT, size=11, color=INK),
        automargin=True,
    )
    return fig


def _empty_figure(message: str, height: int = 380) -> go.Figure:
    """空状态同样左对齐，不使用居中排版。"""

    fig = go.Figure()
    fig.add_annotation(
        text=message,
        x=0.01,
        y=0.5,
        xref="paper",
        yref="paper",
        xanchor="left",
        yanchor="middle",
        align="left",
        showarrow=False,
        font=dict(family=FONT, size=15, color=INK),
    )
    fig.update_layout(
        height=height,
        margin=dict(l=24, r=20, t=24, b=24),
        paper_bgcolor=WHITE,
        plot_bgcolor=WHITE,
        font=dict(family=FONT, size=15, color=INK),
        xaxis=dict(visible=False),
        yaxis=dict(visible=False),
    )
    return fig


def overview_figure(wide: pd.DataFrame, height: int = 620) -> go.Figure:
    """三个指标共享时间轴，以彩色分面呈现；每个分面的标题左对齐。"""

    titles = [f"{METRICS[m].label}　{METRICS[m].unit}" for m in METRIC_KEYS]
    fig = make_subplots(
        rows=len(METRIC_KEYS),
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.09,
        subplot_titles=titles,
    )
    for row, metric in enumerate(METRIC_KEYS, start=1):
        spec = METRICS[metric]
        series = wide[metric].astype("float64")
        fig.add_trace(
            go.Scatter(
                x=series.index,
                y=series.to_numpy(),
                mode="lines",
                name=spec.label,
                line=dict(color={"temperature":"#e67b21","humidity":"#139975","pressure":"#4788bf"}[metric], width=2.3, shape="linear"),
                connectgaps=False,
                hovertemplate=f"%{{x|%Y-%m-%d %H:%M}}<br><b>%{{y:.{spec.decimals}f}} {spec.unit}</b><extra></extra>",
            ),
            row=row,
            col=1,
        )
        fig.update_yaxes(title_text=spec.unit, title_standoff=8, row=row, col=1)
    _base_layout(fig, height=height, legend=False)
    for annotation in fig.layout.annotations:
        annotation.font = dict(family=FONT, size=15, color=INK)
        annotation.xanchor = "left"
        annotation.x = 0.0
        annotation.yshift = 4
    return fig


def history_figure(wide: pd.DataFrame, metric: str, height: int = 470) -> go.Figure:
    """灰色细线是原始观测，深绿线是日均值，橙色只标记区间末值。"""

    series = wide[metric].astype("float64")
    valid = series.dropna()
    if valid.empty:
        return _empty_figure("当前时间范围内没有该指标的观测", height)
    spec = METRICS[metric]
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=series.index,
            y=series.to_numpy(),
            mode="lines",
            name="原始观测",
            line=dict(color=MUTED, width=1.35),
            connectgaps=False,
            hovertemplate=f"%{{x|%Y-%m-%d %H:%M}}<br><b>%{{y:.{spec.decimals}f}} {spec.unit}</b><extra></extra>",
        )
    )
    daily = series.resample("D").mean().dropna()
    if len(daily) >= 2:
        fig.add_trace(
            go.Scatter(
                x=daily.index + pd.Timedelta(hours=12),
                y=daily.to_numpy(),
                mode="lines+markers",
                name="日均值",
                line=dict(color=INK, width=2.4),
                marker=dict(size=5, color=WHITE, symbol="circle", line=dict(color=INK, width=1.5)),
                hovertemplate=f"%{{x|%Y-%m-%d}}<br>日平均 <b>%{{y:.{spec.decimals}f}} {spec.unit}</b><extra></extra>",
            )
        )
    last_timestamp, last_value = valid.index[-1], float(valid.iloc[-1])
    fig.add_trace(
        go.Scatter(
            x=[last_timestamp],
            y=[last_value],
            mode="markers",
            name="区间末值",
            marker=dict(color=ORANGE, size=8, symbol="circle", line=dict(color=INK, width=1)),
            hovertemplate=f"%{{x|%Y-%m-%d %H:%M}}<br>区间末值 <b>{last_value:.{spec.decimals}f} {spec.unit}</b><extra></extra>",
        )
    )
    _base_layout(fig, height=height)
    fig.update_yaxes(title_text=spec.unit)
    return fig


def correlation_figure(corr: pd.DataFrame, height: int = 380) -> go.Figure:
    """四阶离散灰阶矩阵：强正相关深灰、负相关浅灰，保持单色印刷感。"""

    keys = list(corr.columns)
    labels = [METRICS[m].label for m in keys]
    values = corr.to_numpy(dtype="float64")
    text = [[("—" if not np.isfinite(v) else f"{v:.2f}") for v in row] for row in values]
    # 离散色阶而非装饰性渐变：四个可区分的印刷灰阶。
    steps = [
        [0.0, "#eaf7ef"],
        [0.2499, "#eaf7ef"],
        [0.25, "#e4eee8"],
        [0.4999, "#e4eee8"],
        [0.5, "#cce4d9"],
        [0.7499, "#cce4d9"],
        [0.75, "#aacbbc"],
        [1.0, "#aacbbc"],
    ]
    fig = go.Figure(
        go.Heatmap(
            z=values,
            x=labels,
            y=labels,
            zmin=-1,
            zmax=1,
            colorscale=steps,
            text=text,
            texttemplate="%{text}",
            # 矩阵采用浅色阶和深绿字。
            textfont=dict(family=FONT, size=20, color=INK),
            hovertemplate="%{y} × %{x}<br>相关系数 <b>%{z:.3f}</b><extra></extra>",
            colorbar=dict(
                thickness=12,
                len=0.88,
                tickvals=[-1, -0.5, 0, 0.5, 1],
                ticktext=["−1", "−0.5", "0", "+0.5", "+1"],
                tickfont=dict(family=FONT, size=11, color=INK),
                outlinewidth=0,
                bgcolor=WHITE,
                title=dict(text="r", side="right", font=dict(family=FONT, size=13, color=INK)),
            ),
            xgap=3,
            ygap=3,
            hoverlabel=dict(bgcolor=WHITE, bordercolor=INK, font=dict(family=FONT, size=13, color=INK)),
        )
    )
    fig.update_yaxes(autorange="reversed", showgrid=False, showline=False, ticks="", tickfont=dict(family=FONT, size=15, color=INK))
    fig.update_xaxes(showgrid=False, showline=False, ticks="", tickfont=dict(family=FONT, size=15, color=INK))
    fig.update_layout(
        height=height,
        margin=dict(l=60, r=12, t=24, b=24),
        paper_bgcolor=WHITE,
        plot_bgcolor=WHITE,
        font=dict(family=FONT, size=13, color=INK),
    )
    return fig


def scatter_figure(wide: pd.DataFrame, x_metric: str, y_metric: str, height: int = 430) -> go.Figure:
    pair = wide[[x_metric, y_metric]].dropna().astype("float64")
    if len(pair) < 2:
        return _empty_figure("散点样本不足，至少需要 2 个同时有效的观测", height)
    xspec, yspec = METRICS[x_metric], METRICS[y_metric]
    fig = go.Figure()
    fig.add_trace(
        go.Scattergl(
            x=pair[x_metric],
            y=pair[y_metric],
            mode="markers",
            name="同时有效观测",
            marker=dict(color=INK, size=5, symbol="circle", opacity=0.30, line=dict(width=0)),
            hovertemplate=f"{xspec.label} %{{x:.1f}} {xspec.unit}<br>{yspec.label} <b>%{{y:.1f}} {yspec.unit}</b><extra></extra>",
        )
    )
    slope, intercept = linear_fit(pair[x_metric].to_numpy(), pair[y_metric].to_numpy())
    if math.isfinite(slope):
        x_line = np.linspace(float(pair[x_metric].min()), float(pair[x_metric].max()), 80)
        fig.add_trace(
            go.Scatter(
                x=x_line,
                y=slope * x_line + intercept,
                mode="lines",
                name="线性趋势",
                line=dict(color=ORANGE, width=2.2),
                hoverinfo="skip",
            )
        )
    _base_layout(fig, height=height, hovermode="closest")
    fig.update_xaxes(title_text=f"{xspec.label}（{xspec.unit}）", title_font=dict(family=FONT, size=13, color=INK), title_standoff=10)
    fig.update_yaxes(title_text=f"{yspec.label}（{yspec.unit}）")
    return fig


def _model_palette() -> dict[str, str]:
    # 岭回归使用橙色，两条基线使用灰色。
    return {"persistence": "#a3a3a3", "seasonal_naive": "#637987", "multi_ridge": ORANGE}


def backtest_figure(result: ForecastResult, shown_models: list[str], height: int = 500) -> go.Figure:
    """样本外回测：深绿实际值、灰色基线、橙色岭回归。"""

    context_start = result.test_start - pd.Timedelta(hours=72)
    observed = result.hourly.loc[context_start:]
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=observed.index,
            y=observed.to_numpy(),
            mode="lines",
            name="实际小时温度",
            line=dict(color=INK, width=2.6),
            hovertemplate="%{x|%m-%d %H:%M}<br>实际 <b>%{y:.2f} °C</b><extra></extra>",
        )
    )
    palette = _model_palette()
    for model in MODEL_ORDER:
        if model not in shown_models:
            continue
        is_main = model == "multi_ridge"
        fig.add_trace(
            go.Scatter(
                x=result.predictions.index,
                y=result.predictions[model].to_numpy(),
                mode="lines",
                name=MODEL_LABELS[model],
                line=dict(color=palette[model], width=2.6 if is_main else 1.65),
                hovertemplate=f"%{{x|%m-%d %H:%M}}<br>{MODEL_LABELS[model]} <b>%{{y:.2f}} °C</b><extra></extra>",
            )
        )
    fig.add_vline(x=result.test_start, line_width=1, line_color=INK)
    fig.add_annotation(
        x=result.test_start,
        y=1.055,
        yref="paper",
        text="回测起点 / HOLDOUT",
        showarrow=False,
        xanchor="left",
        font=dict(family=FONT, size=11, color=INK),
    )
    _base_layout(fig, height=height)
    fig.update_yaxes(title_text="温度（°C）")
    return fig


def future_figure(result: ForecastResult, shown_models: list[str], height: int = 440) -> go.Figure:
    """深绿色为最近 48h 实际小时温度，右侧浅绿区域内是未来预测。"""

    tail = result.hourly.iloc[-48:]
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=tail.index,
            y=tail.to_numpy(),
            mode="lines+markers",
            name="最近实际小时温度",
            line=dict(color=INK, width=2.4),
            marker=dict(size=4, color=INK, symbol="circle"),
            hovertemplate="%{x|%m-%d %H:%M}<br>实际 <b>%{y:.2f} °C</b><extra></extra>",
        )
    )
    palette = _model_palette()
    anchor_x = result.hourly.index[-1]
    anchor_y = float(result.hourly.iloc[-1])
    for model in MODEL_ORDER:
        if model not in shown_models:
            continue
        values = result.future[model]
        is_main = model == result.recommended
        x = [anchor_x, *values.index]
        y = [anchor_y, *values.to_numpy(dtype="float64")]
        fig.add_trace(
            go.Scatter(
                x=x,
                y=y,
                mode="lines+markers" if is_main else "lines",
                name=MODEL_LABELS[model],
                line=dict(color=palette[model], width=2.4 if is_main else 1.65),
                marker=dict(size=5, color=WHITE, symbol="circle", line=dict(color=palette[model], width=1.4)) if is_main else dict(),
                hovertemplate=f"%{{x|%m-%d %H:%M}}<br>{MODEL_LABELS[model]} <b>%{{y:.2f}} °C</b><extra></extra>",
            )
        )
    fig.add_vrect(
        x0=anchor_x,
        x1=result.future.index[-1],
        fillcolor=HOVER,
        opacity=1,
        layer="below",
        line_width=0,
    )
    fig.add_vline(x=anchor_x, line_width=1, line_color=INK)
    fig.add_annotation(
        x=anchor_x,
        y=1.055,
        yref="paper",
        text="预测区间 / FORECAST",
        showarrow=False,
        xanchor="left",
        font=dict(family=FONT, size=11, color=INK),
    )
    _base_layout(fig, height=height)
    fig.update_yaxes(title_text="温度（°C）")
    return fig
