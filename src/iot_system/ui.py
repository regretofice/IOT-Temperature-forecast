"""三个 Streamlit 页面共用的 Swiss International 视觉系统。

设计依据：StyleKit `swiss-style`（Helvetica 系无衬线、严格网格、左对齐、
黑/白/信号红、零圆角、无阴影、无装饰渐变）。这里只负责视觉层，
业务逻辑仍在独立模块中。
"""

from __future__ import annotations

import html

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

# StyleKit Swiss International 的原始设计令牌。
BLACK = "#000000"
WHITE = "#ffffff"
RED = "#ff0000"
RULE = "#d4d4d4"
HOVER = "#f0f0f0"
FONT_SANS = '"Helvetica Neue", Inter, Arial, "Microsoft YaHei", sans-serif'

_CSS = """
<style>
:root {
  --swiss-black: #000000;
  --swiss-white: #ffffff;
  --swiss-red: #ff0000;
  --swiss-rule: #d4d4d4;
  --swiss-muted: #666666;
  --swiss-hover: #f0f0f0;
  --swiss-yellow: #ffcc00;
  --swiss-sans: "Helvetica Neue", Inter, Arial, "Microsoft YaHei", sans-serif;
  --swiss-display: 88px;
  --swiss-heading-lg: 56px;
  --swiss-heading: 32px;
  --swiss-body-lg: 20px;
  --swiss-body: 15px;
  --swiss-small: 13px;
  --swiss-label: 11px;
}

/* 结构优先：全站拒绝圆角、投影和装饰性渐变。 */
*, *::before, *::after {
  border-radius: 0 !important;
  box-shadow: none !important;
}
html, body, .stApp, button, input, textarea, select,
[class*="css"], [data-testid="stMarkdownContainer"] {
  font-family: var(--swiss-sans) !important;
}
.stApp {
  background: var(--swiss-white) !important;
  background-image: none !important;
  color: var(--swiss-black) !important;
}
.block-container {
  max-width: 1200px !important;
  padding: 48px 24px 96px 24px !important;
}
[data-testid="stHorizontalBlock"] { gap: 24px !important; }
[data-testid="stMain"] p, [data-testid="stMain"] li {
  color: var(--swiss-black);
  font-size: var(--swiss-body);
  font-weight: 400;
  line-height: 1.5;
}
.stApp h1, .stApp h2, .stApp h3, .stApp h4 {
  color: var(--swiss-black) !important;
  font-family: var(--swiss-sans) !important;
  font-weight: 700 !important;
  letter-spacing: -.02em;
  padding: 0 !important;
}
.stApp h2 { font-size: var(--swiss-heading) !important; line-height: 1.05 !important; }
.stApp h3 { font-size: var(--swiss-body-lg) !important; line-height: 1.4 !important; }
.stApp strong, .stApp b { font-weight: 700 !important; }
.stApp a, .stApp a:visited {
  color: var(--swiss-black);
  font-weight: 700;
  text-decoration: underline;
  text-decoration-thickness: 2px;
  text-underline-offset: 4px;
}
.stApp a:hover { text-decoration-color: var(--swiss-red); }
.stApp code {
  padding: 1px 4px;
  color: var(--swiss-black) !important;
  background: var(--swiss-hover) !important;
  font-family: var(--swiss-sans) !important;
  font-size: var(--swiss-small) !important;
  font-weight: 400 !important;
}

/* 页面头部：8/4 栏，黄色海报色块 + 编号信息栏，全左对齐。 */
.iot-hero {
  display: grid;
  grid-template-columns: minmax(0, 8fr) minmax(0, 4fr);
  margin: 0;
  padding: 0;
  overflow: hidden;
  border-top: 2px solid var(--swiss-black);
  border-bottom: 1px solid var(--swiss-black);
  background: var(--swiss-white);
}
.iot-hero-title {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 360px;
  padding: 48px;
  background: var(--swiss-yellow);
  color: var(--swiss-black);
  text-align: left;
}
.iot-eyebrow {
  margin: 0 0 auto;
  color: var(--swiss-black);
  font-size: var(--swiss-label);
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: .08em;
  text-transform: uppercase;
}
.iot-hero h1 {
  margin: 48px 0 0 0 !important;
  padding: 0 !important;
  color: var(--swiss-black) !important;
  font-size: clamp(56px, 7vw, 88px) !important;
  font-weight: 700 !important;
  line-height: .98 !important;
  letter-spacing: -.03em !important;
  text-align: left;
}
.iot-hero-aside {
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: 24px;
  border-left: 2px solid var(--swiss-black);
  background: var(--swiss-white);
  color: var(--swiss-black);
  text-align: left;
}
.iot-hero-index {
  color: var(--swiss-black);
  font-size: var(--swiss-heading-lg);
  font-weight: 700;
  line-height: 1;
  letter-spacing: -.02em;
  font-variant-numeric: tabular-nums;
}
.iot-hero-slash { color: var(--swiss-red); }
.iot-role {
  margin-top: 24px;
  color: var(--swiss-black);
  font-size: var(--swiss-label);
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: .08em;
  text-transform: uppercase;
}
.iot-hero p.iot-hero-copy {
  margin: 24px 0 0 0;
  padding: 0;
  color: var(--swiss-black) !important;
  font-size: var(--swiss-body-lg);
  font-weight: 400;
  line-height: 1.4;
  text-align: left;
}

/* Section Label：红色索引符号 + 24px 黑线 + 11px/700/0.08em 标签。 */
.iot-section {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 96px 0 24px 0;
  color: var(--swiss-black);
  font-size: var(--swiss-label);
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: .08em;
  text-transform: uppercase;
  text-align: left;
}
.iot-section-mark { color: var(--swiss-red); }
.iot-section-rule { display: block; width: 24px; height: 2px; background: var(--swiss-black); }
.iot-section-title { display: block; }

/* 状态不使用胶囊和底色：仅以方形标记 + 11px 结构标签呈现。 */
.iot-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  padding: 0;
  border: 0 !important;
  border-radius: 0 !important;
  background: transparent !important;
  color: var(--swiss-black);
  font-size: var(--swiss-label);
  font-weight: 700;
  line-height: 1.5;
  letter-spacing: .08em;
  text-transform: uppercase;
}
.iot-pill::before { content: ""; display: block; width: 8px; height: 8px; background: var(--swiss-red); }
.iot-pill.off { color: var(--swiss-muted); }
.iot-pill.off::before { background: var(--swiss-rule); }
.iot-pill.warn { color: var(--swiss-black); }
.iot-pill.warn::before { background: var(--swiss-white); outline: 2px solid var(--swiss-red); outline-offset: -2px; }

/* 指标信息块：无卡片边框，只用 2px 黑线、超大字号和留白分组。 */
.iot-kpi {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 152px;
  margin: 0 0 24px 0;
  padding: 8px 24px 24px 0;
  border: 0;
  border-top: 2px solid var(--swiss-black);
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  text-align: left;
}
.iot-kpi-label {
  display: block;
  margin: 0;
  color: var(--swiss-black);
  font-size: var(--swiss-label);
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: .08em;
  text-transform: uppercase;
}
.iot-kpi-label::before { content: "/"; margin-right: 8px; color: var(--swiss-red); }
.iot-kpi-value {
  margin-top: 24px;
  color: var(--swiss-black);
  font-size: var(--swiss-heading);
  font-weight: 700;
  line-height: 1.05;
  letter-spacing: -.02em;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}
.iot-kpi-value.is-compact { margin-top: 27px; font-size: var(--swiss-body-lg); line-height: 1.3; letter-spacing: -.01em; }
.iot-kpi-unit {
  margin-left: 8px;
  color: var(--swiss-black);
  font-size: var(--swiss-body);
  font-weight: 400;
  line-height: 1.4;
  letter-spacing: 0;
}
.iot-kpi-caption {
  margin-top: 8px;
  color: var(--swiss-muted);
  font-size: var(--swiss-small);
  font-weight: 400;
  line-height: 1.5;
}

/* 提示条是排版规则，不是彩色卡片。 */
.iot-banner {
  margin: 16px 0 24px 0;
  padding: 16px 0;
  border-top: 1px solid var(--swiss-black);
  border-bottom: 1px solid var(--swiss-black);
  border-left: 0;
  background: var(--swiss-white);
  color: var(--swiss-black);
  font-size: var(--swiss-body);
  font-weight: 400;
  line-height: 1.5;
  text-align: left;
}
.iot-banner b { color: var(--swiss-black); font-weight: 700; }
.iot-banner.warn {
  padding-left: 16px;
  border-left: 2px solid var(--swiss-red);
  background: var(--swiss-hover);
}
.iot-banner.error {
  padding: 16px;
  border: 0;
  border-left: 2px solid var(--swiss-red);
  background: var(--swiss-black);
  color: var(--swiss-white);
}
.iot-banner.error b { color: var(--swiss-white); }
.iot-banner.error code { color: var(--swiss-white) !important; background: transparent !important; }
.iot-muted {
  color: var(--swiss-muted);
  font-size: var(--swiss-small);
  font-weight: 400;
  line-height: 1.5;
  text-align: left;
}

/* Structural List Row：2px 灰线、无底色、无圆角；hover 仅激活边线与灰底。 */
.iot-steps {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 24px;
  margin: 24px 0 0 0;
}
.iot-step {
  min-height: 64px;
  padding: 16px;
  border: 0;
  border-left: 2px solid var(--swiss-rule);
  background: transparent;
  transition: border-color 200ms ease, background-color 200ms ease;
}
.iot-step:hover { border-left-color: var(--swiss-red); background: var(--swiss-hover); }
.iot-step-no {
  color: var(--swiss-red);
  font-size: var(--swiss-label);
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: .08em;
  text-transform: uppercase;
}
.iot-step-title {
  margin-top: 8px;
  color: var(--swiss-black);
  font-size: var(--swiss-body-lg);
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: -.01em;
}
.iot-step-desc {
  margin-top: 8px;
  color: var(--swiss-black);
  font-size: var(--swiss-body);
  font-weight: 400;
  line-height: 1.5;
}

/* Streamlit 原生控件适配 */
header[data-testid="stHeader"] { background: var(--swiss-white) !important; box-shadow: none !important; }
[data-testid="stSidebar"] {
  background: var(--swiss-white) !important;
  border-right: 1px solid var(--swiss-black) !important;
}
[data-testid="stSidebar"] .block-container { padding: 32px 24px 64px 24px !important; }
[data-testid="stSidebar"] h2 { margin-bottom: 16px !important; font-size: var(--swiss-heading) !important; }
[data-testid="stSidebar"] p, [data-testid="stSidebar"] li { color: var(--swiss-black); }
[data-testid="stSidebar"] hr { margin: 24px 0 !important; border-color: var(--swiss-black) !important; }

/* 按钮：主按钮用实心黑块，次按钮用 2px 下划线；hover 只激活红色结构线/底色。 */
.stButton > button, .stDownloadButton > button {
  justify-content: flex-start !important;
  min-height: 40px;
  padding: 8px 0 !important;
  border: 0 !important;
  border-bottom: 2px solid var(--swiss-black) !important;
  border-radius: 0 !important;
  background: var(--swiss-white) !important;
  color: var(--swiss-black) !important;
  box-shadow: none !important;
  font-family: var(--swiss-sans) !important;
  font-size: var(--swiss-small) !important;
  font-weight: 700 !important;
  line-height: 1.3 !important;
  letter-spacing: .08em !important;
  text-align: left !important;
  text-transform: uppercase;
  transform: none !important;
  transition: border-color 200ms ease, background-color 150ms ease, color 150ms ease, opacity 150ms ease !important;
}
.stButton > button p, .stDownloadButton > button p {
  margin: 0 !important;
  color: inherit !important;
  font: inherit !important;
  letter-spacing: inherit !important;
  text-transform: inherit !important;
}
.stButton > button > div, .stDownloadButton > button > div { justify-content: flex-start !important; }
.stButton > button:hover:not(:disabled), .stDownloadButton > button:hover:not(:disabled) {
  border-bottom-color: var(--swiss-red) !important;
  background: var(--swiss-white) !important;
  color: var(--swiss-black) !important;
  transform: none !important;
}
.stButton > button:active:not(:disabled), .stDownloadButton > button:active:not(:disabled) {
  border-bottom-width: 3px !important;
  color: var(--swiss-black) !important;
  transform: none !important;
}
.stButton > button[kind="primary"],
.stButton > button[data-testid="stBaseButton-primary"],
.stButton > button[data-testid="stBaseButton-primaryFormSubmit"],
.stDownloadButton > button[kind="primary"],
.stDownloadButton > button[data-testid="stBaseButton-primary"] {
  justify-content: flex-start !important;
  min-height: 44px;
  padding: 12px 24px !important;
  border: 1px solid var(--swiss-black) !important;
  background: var(--swiss-black) !important;
  color: var(--swiss-white) !important;
  opacity: 1;
}
.stButton > button[kind="primary"]:hover:not(:disabled),
.stButton > button[data-testid="stBaseButton-primary"]:hover:not(:disabled),
.stButton > button[data-testid="stBaseButton-primaryFormSubmit"]:hover:not(:disabled),
.stDownloadButton > button[kind="primary"]:hover:not(:disabled),
.stDownloadButton > button[data-testid="stBaseButton-primary"]:hover:not(:disabled) {
  border-color: var(--swiss-red) !important;
  background: var(--swiss-red) !important;
  color: var(--swiss-white) !important;
}
.stButton > button[kind="primary"]:active:not(:disabled),
.stButton > button[data-testid="stBaseButton-primary"]:active:not(:disabled) {
  border-bottom-width: 1px !important;
  opacity: .8;
}
.stButton > button:disabled, .stDownloadButton > button:disabled {
  border-bottom-color: var(--swiss-rule) !important;
  background: var(--swiss-white) !important;
  color: var(--swiss-muted) !important;
  cursor: not-allowed !important;
  opacity: .38 !important;
}
.stButton > button:focus-visible, .stDownloadButton > button:focus-visible {
  outline: 2px solid var(--swiss-red) !important;
  outline-offset: 3px !important;
}

/* 输入：无外框，只用 1px 黑底线；聚焦时底线切换为 2px 红色。 */
.stTextInput [data-baseweb="input"],
.stNumberInput [data-baseweb="input"],
.stDateInput [data-baseweb="input"],
.stTextArea [data-baseweb="textarea"],
.stSelectbox [data-baseweb="select"] > div,
.stMultiSelect [data-baseweb="select"] > div {
  min-height: 40px;
  padding-left: 0 !important;
  border: 0 !important;
  border-bottom: 1px solid var(--swiss-black) !important;
  border-radius: 0 !important;
  background: var(--swiss-white) !important;
  box-shadow: none !important;
  color: var(--swiss-black) !important;
  font-family: var(--swiss-sans) !important;
  font-size: var(--swiss-body) !important;
  font-weight: 400 !important;
  transition: border-color 150ms ease !important;
}
.stTextInput [data-baseweb="input"]:focus-within,
.stNumberInput [data-baseweb="input"]:focus-within,
.stDateInput [data-baseweb="input"]:focus-within,
.stTextArea [data-baseweb="textarea"]:focus-within,
.stSelectbox [data-baseweb="select"] > div:focus-within,
.stMultiSelect [data-baseweb="select"] > div:focus-within {
  border-bottom: 2px solid var(--swiss-red) !important;
  outline: none !important;
}
.stTextInput [data-baseweb="input"] button,
.stNumberInput [data-baseweb="input"] button,
.stDateInput [data-baseweb="input"] button,
.stSelectbox [data-baseweb="select"] button,
.stMultiSelect [data-baseweb="select"] button {
  border: 0 !important;
  background: transparent !important;
  color: var(--swiss-black) !important;
}
.stTextInput input, .stNumberInput input, .stDateInput input, .stTextArea textarea {
  color: var(--swiss-black) !important;
  background: transparent !important;
  font-family: var(--swiss-sans) !important;
  font-size: var(--swiss-body) !important;
  font-weight: 400 !important;
}
[data-baseweb="popover"] [role="listbox"], [data-baseweb="popover"] [role="dialog"] {
  border: 1px solid var(--swiss-black) !important;
  border-radius: 0 !important;
  background: var(--swiss-white) !important;
  box-shadow: none !important;
}
[role="option"] { font-family: var(--swiss-sans) !important; font-size: var(--swiss-body) !important; font-weight: 400 !important; }
[role="option"]:hover, [aria-selected="true"][role="option"] { background: var(--swiss-hover) !important; color: var(--swiss-black) !important; }
.stMultiSelect [data-tag], [data-baseweb="tag"] {
  border: 0 !important;
  border-radius: 0 !important;
  background: var(--swiss-black) !important;
  color: var(--swiss-white) !important;
  font-family: var(--swiss-sans) !important;
  font-size: var(--swiss-small) !important;
  font-weight: 700 !important;
}
.stMultiSelect [data-tag] span, .stMultiSelect [data-tag] svg,
.stMultiSelect [data-tag] button { color: var(--swiss-white) !important; }
.stMultiSelect [data-tag] button { background: transparent !important; }
label[data-testid="stWidgetLabel"] p,
[data-testid="stWidgetLabel"] p {
  margin-bottom: 4px !important;
  color: var(--swiss-black) !important;
  font-family: var(--swiss-sans) !important;
  font-size: var(--swiss-label) !important;
  font-weight: 700 !important;
  line-height: 1.3 !important;
  letter-spacing: .08em !important;
  text-transform: uppercase;
}
[data-testid="stCaptionContainer"] p, [data-testid="stCaptionContainer"] {
  color: var(--swiss-muted) !important;
  font-family: var(--swiss-sans) !important;
  font-size: var(--swiss-small) !important;
  font-weight: 400 !important;
  line-height: 1.5 !important;
}
.stRadio [role="radiogroup"] { gap: 16px !important; }
html body .stApp .stRadio input[type="radio"],
html body .stApp .stCheckbox input[type="checkbox"],
html body .stApp [role="radio"] { border-radius: 0 !important; }
.stRadio [role="radiogroup"] label p { color: var(--swiss-black) !important; font-size: var(--swiss-body) !important; font-weight: 400 !important; }
.stSlider [data-baseweb="slider"] div { border-radius: 0 !important; }
.stSlider [data-rac] > div[style*="touch-action"] > div:first-child {
  background-image: none !important;
  background-color: var(--swiss-rule) !important;
}
.stProgress > div > div > div { background: var(--swiss-hover) !important; border-radius: 0 !important; }
.stProgress > div > div > div > div { height: 8px !important; background: var(--swiss-black) !important; border-radius: 0 !important; }
.stProgress p { color: var(--swiss-black) !important; font-size: var(--swiss-small) !important; font-weight: 400 !important; }

/* 数据表：黑色 1px 框线，黑底白字表头由主题配置控制。 */
[data-testid="stDataFrame"], [data-testid="stTable"] {
  overflow: hidden;
  border: 1px solid var(--swiss-black) !important;
  border-radius: 0 !important;
  background: var(--swiss-white) !important;
}

/* Tabs：无圆角、无底色，仅用黑色基线与激活项的红色短线。 */
.stTabs [data-baseweb="tab-list"] {
  gap: 32px !important;
  border-bottom: 2px solid var(--swiss-black) !important;
  background: transparent !important;
}
.stTabs [data-baseweb="tab"] {
  height: auto !important;
  padding: 12px 0 !important;
  border: 0 !important;
  border-bottom: 2px solid transparent !important;
  border-radius: 0 !important;
  background: transparent !important;
  color: var(--swiss-muted) !important;
  font-family: var(--swiss-sans) !important;
  font-size: var(--swiss-body) !important;
  font-weight: 700 !important;
  letter-spacing: .02em;
  transition: border-color 200ms ease, color 200ms ease;
}
.stTabs [data-baseweb="tab"] p { margin: 0 !important; color: inherit !important; font-size: var(--swiss-body) !important; font-weight: 700 !important; line-height: 1.5 !important; }
.stTabs [data-baseweb="tab"]:hover { color: var(--swiss-black) !important; border-bottom-color: var(--swiss-black) !important; }
.stTabs [aria-selected="true"] { background: var(--swiss-white) !important; color: var(--swiss-black) !important; border-bottom-color: var(--swiss-red) !important; }
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] { display: none !important; }
/* 隐藏标签仍以真实宽度参与布局，避免 Plotly 在 display:none 时按 700px 初始化后不回弹。 */
.stTabs [data-testid="stTabPanel"]:not([role="tabpanel"]) {
  display: block !important;
  height: 0 !important;
  min-height: 0 !important;
  margin: 0 !important;
  padding: 0 !important;
  overflow: hidden !important;
  visibility: hidden !important;
  pointer-events: none !important;
}

/* 图表是编辑式插图：上下 1px 黑线，不套圆角/阴影卡片。 */
[data-testid="stPlotlyChart"] {
  overflow: hidden;
  padding: 8px 0 0 0;
  border: 0 !important;
  border-top: 1px solid var(--swiss-black) !important;
  border-bottom: 1px solid var(--swiss-black) !important;
  border-radius: 0 !important;
  background: var(--swiss-white) !important;
  box-shadow: none !important;
}
[data-testid="stPlotlyChart"] .plot-container, [data-testid="stPlotlyChart"] .plotly,
[data-testid="stPlotlyChart"] .svg-container, [data-testid="stPlotlyChart"] svg {
  font-family: var(--swiss-sans) !important;
}
/* 侧栏拖拽手柄只保留原生交互，不显示装饰性渐变。 */
[data-testid="stSidebarResizeHandle"] { background-image: none !important; background-color: transparent !important; }
.modebar { background: transparent !important; }
.stPlotlyChart .modebar-btn path { fill: var(--swiss-black) !important; }

/* 其他原生容器：同样不使用圆角卡片。 */
div[data-testid="stExpander"] {
  margin: 24px 0 0 0 !important;
  border: 0 !important;
  border-top: 1px solid var(--swiss-black) !important;
  border-bottom: 1px solid var(--swiss-black) !important;
  border-radius: 0 !important;
  background: var(--swiss-white) !important;
}
div[data-testid="stExpander"] details { border: 0 !important; border-radius: 0 !important; background: var(--swiss-white) !important; }
div[data-testid="stExpander"] summary {
  padding: 12px 0 !important;
  color: var(--swiss-black) !important;
  font-size: var(--swiss-small) !important;
  font-weight: 700 !important;
  letter-spacing: .04em;
  transition: background-color 200ms ease;
}
div[data-testid="stExpander"] summary:hover { background: var(--swiss-hover) !important; }
[data-testid="stAlert"] {
  border: 1px solid var(--swiss-black) !important;
  border-radius: 0 !important;
  background: var(--swiss-white) !important;
  color: var(--swiss-black) !important;
}
[data-testid="stAlert"] p { color: var(--swiss-black) !important; }

@media (max-width: 900px) {
  .iot-hero { grid-template-columns: 1fr; }
  .iot-hero-title { min-height: 0; padding: 32px; }
  .iot-eyebrow { margin-bottom: 32px; }
  .iot-hero-aside { border-left: 0; border-top: 2px solid var(--swiss-black); }
}
/* 桌面端保持 24px 栏间距时不换行；Streamlit 的 flex-basis 会随可用宽度自动收缩。 */
@media (min-width: 1000px) {
  [data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; }
  [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { min-width: 0 !important; }
}
@media (max-width: 760px) {
  .block-container { padding: 32px 16px 64px 16px !important; }
  .iot-steps { grid-template-columns: 1fr; }
  .iot-section { margin-top: 64px; }
  .iot-hero h1 { font-size: 48px !important; }
  [data-testid="stHorizontalBlock"] { gap: 16px !important; }
}
@media (max-width: 420px) {
  .iot-hero-title { padding: 24px; }
  .iot-hero-aside { padding: 24px 16px; }
  .iot-hero h1 { font-size: 38px !important; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { transition: none !important; animation: none !important; scroll-behavior: auto !important; }
}
</style>
"""


def setup_page(title: str, *, icon: str = "◼") -> None:
    """每个页面脚本的第一条 Streamlit 指令。"""

    st.set_page_config(
        page_title=f"{title} · {PROJECT_NAME}",
        page_icon=icon,
        layout="wide",
        initial_sidebar_state="auto",
    )
    st.markdown(_CSS, unsafe_allow_html=True)


def hero(
    title: str,
    subtitle: str,
    *,
    role: str,
    eyebrow: str = "IOT ENVIRONMENT MONITOR",
    number: str = "01",
) -> None:
    """Swiss poster header：8/4 栏、黄色色块、巨型左对齐标题。"""

    st.markdown(
        f"""
        <header class="iot-hero">
          <div class="iot-hero-title">
            <div class="iot-eyebrow">{html.escape(eyebrow)}</div>
            <h1>{html.escape(title)}</h1>
          </div>
          <div class="iot-hero-aside">
            <div class="iot-hero-index"><span class="iot-hero-slash">/</span>{html.escape(number)}</div>
            <div class="iot-role">{html.escape(role)}</div>
            <p class="iot-hero-copy">{html.escape(subtitle)}</p>
          </div>
        </header>
        """,
        unsafe_allow_html=True,
    )


def section(title: str) -> None:
    st.markdown(
        '<div class="iot-section"><span class="iot-section-mark">/</span>'
        '<span class="iot-section-rule"></span>'
        f'<span class="iot-section-title">{html.escape(title)}</span></div>',
        unsafe_allow_html=True,
    )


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
    """返回瑞士风格指标信息块。

    ``accent`` / ``soft`` 是旧版彩色卡片接口的兼容参数，在 Swiss 版本中
    不再产生不同颜色：红只用于 label 前的单个斜线字符。
    """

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

    st.markdown("### 传输安全")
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
