"""青禾园区共用布局及 MQTT 安全设置。"""
import base64
import html
from pathlib import Path

import streamlit as st

from .config import (
    DEFAULT_TLS_ENABLED,
    DEFAULT_MQTT_PASSWORD,
    DEFAULT_MQTT_USERNAME,
    DEFAULT_TLS_CA,
    DEFAULT_TLS_CERT,
    DEFAULT_TLS_KEY,
    METRICS,
    PROJECT_NAME,
    BrokerSecurity,
)


ASSETS = Path(__file__).with_name("assets")
PAGES = {"园区总览": 8504, "数据发布台": 8501, "实时订阅台": 8502, "数据分析舱": 8503}


def icon_image(svg: str, cls: str) -> str:
    encoded = base64.b64encode(svg.encode()).decode("ascii")
    return f'<img class="{cls}" alt="" src="data:image/svg+xml;base64,{encoded}">'


LEAF = icon_image('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 28 28" fill="none" stroke="white" stroke-width="2.2" stroke-linecap="round">\n    <path d="M5 23Q6 15 19 10M9 19Q2 5 24 4Q25 23 9 19Z"/></svg>', "grove-leaf")


WEATHER = icon_image('<svg xmlns="http://www.w3.org/2000/svg" class="grove-sun" aria-hidden="true" viewBox="0 0 72 64">\n        <circle cx="44" cy="25" r="17" fill="#ffb22c"/>\n        <path fill="white" d="M16 55a12 12 0 0 1 0-24 17 17 0 0 1 33-1 13 13 0 1 1 2 25Z"/>\n      </svg>', "grove-sun")


def setup_page(title: str, *, icon: str = "🌱") -> None:
    st.set_page_config(page_title=f"{title} · {PROJECT_NAME}", page_icon=icon, layout="wide")
    st.html(ASSETS / "style.css")
    labels = ("园区总览", "数据发布", "实时订阅", "数据分析")
    links = "".join(
        f'<a href="http://localhost:{port}" target="_blank" rel="noopener" '
        f'class="{"active" if title == name else ""}">{label}</a>'
        for (name, port), label in zip(PAGES.items(), labels)
    )
    st.html(f"""<div class="grove-nav">
    <div class="grove-brand">{LEAF}青禾园区</div>
    <nav class="grove-links">{links}</nav></div>""")


def hero(title: str, subtitle: str, **kwargs) -> None:
    st.html(f"""<div class="grove-head"><div><h1>{html.escape(title)}</h1>
      <p>{html.escape(subtitle)}</p></div>
      {WEATHER}</div>""")


def section(title: str) -> None:
    st.html(f'<div class="iot-section">{html.escape(title)}</div>')


def pill(text: str, state: str = "on") -> str:
    return f'<span class="iot-pill {html.escape(state)}">{html.escape(text)}</span>'


def kpi_card(
    label: str,
    value: str,
    unit: str = "",
    caption: str = "",
    *,
    accent: str | None = None,
    soft: str | None = None,
) -> str:
    unit_html = f'<span class="iot-kpi-unit">{html.escape(unit)}</span>' if unit else ""
    size_class = " is-compact" if len(str(value)) > 9 else ""
    return f"""
    <div class="iot-kpi">
      <div class="iot-kpi-label">{html.escape(label)}</div>
      <div class="iot-kpi-value{size_class}">{html.escape(str(value))}{unit_html}</div>
      <div class="iot-kpi-caption">{html.escape(caption)}</div>
    </div>
    """


def metric_card(metric: str, value: float | None, caption: str = "") -> str:
    from .config import format_value

    spec = METRICS[metric]
    shown = "—" if value is None else format_value(metric, value)
    return kpi_card(spec.label, shown, spec.unit, caption or spec.description)


def banner(text: str, kind: str = "") -> None:
    st.markdown(f'<div class="iot-banner {html.escape(kind)}">{text}</div>', unsafe_allow_html=True)


def muted(text: str) -> None:
    st.markdown(f'<div class="iot-muted">{text}</div>', unsafe_allow_html=True)


PLOTLY_CONFIG = {
    "displaylogo": False,
    "responsive": True,
    "modeBarButtonsToRemove": ["lasso2d", "select2d", "autoScale2d"],
}


def broker_security_inputs(prefix: str, *, disabled: bool = False) -> BrokerSecurity:
    """Sidebar controls shared by all three MQTT roles."""


    tls_enabled = st.checkbox(
        "启用 TLS 加密（MQTTS，通常端口 8883）",
        value=DEFAULT_TLS_ENABLED,
        key=f"{prefix}_tls",
        disabled=disabled,
    )
    tls_disabled = disabled or not tls_enabled
    ca_certs = st.text_input(
        "CA 证书路径",
        value=DEFAULT_TLS_CA,
        key=f"{prefix}_ca",
        disabled=tls_disabled,
        help="服务端证书由该 CA 签发；客户端会校验证书与主机名，不能关闭校验。",
    )
    certfile = st.text_input(
        "客户端证书（可选，双向 TLS）",
        value=DEFAULT_TLS_CERT,
        key=f"{prefix}_cert",
        disabled=tls_disabled,
        help="仅当 Broker 要求客户端证书（require_certificate true）时填写。",
    )
    keyfile = st.text_input(
        "客户端私钥（可选，双向 TLS）",
        value=DEFAULT_TLS_KEY,
        key=f"{prefix}_key",
        disabled=tls_disabled,
        help="必须与客户端证书同时填写。",
    )
    username = st.text_input(
        "MQTT 用户名",
        value=DEFAULT_MQTT_USERNAME,
        key=f"{prefix}_username",
        disabled=disabled,
        help="留空表示 Broker 允许匿名；安全模式下应填写账号。",
    )
    password = st.text_input(
        "MQTT 密码",
        value=DEFAULT_MQTT_PASSWORD,
        type="password",
        key=f"{prefix}_password",
        disabled=disabled,
    )
    st.caption("TLS 保护链路加密与完整性；用户名/密码用于客户端认证，Broker ACL 限制发布/订阅权限。")
    return BrokerSecurity(
        tls_enabled=bool(tls_enabled),
        ca_certs=ca_certs.strip(),
        certfile=certfile.strip(),
        keyfile=keyfile.strip(),
        username=username.strip(),
        password=password,
    )
