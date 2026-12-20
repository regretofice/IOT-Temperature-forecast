"""项目配置与指标元数据。

这里只放跨角色共享的常量。运行时的 Broker 地址、端口和数据范围
由各页面提供默认值并允许用户修改，便于以后从 localhost 切换到局域网。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


PROJECT_NAME = "区域温湿度气压物联数据平台"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = PROJECT_ROOT / "data" / "raw"
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "iot_history.db"

DEFAULT_BROKER_HOST = os.environ.get("IOT_BROKER_HOST", "127.0.0.1")
DEFAULT_BROKER_PORT = int(os.environ.get("IOT_BROKER_PORT", "1883"))
DEFAULT_SITE = os.environ.get("IOT_SITE_ID", "demo")
DEFAULT_DEVICE = os.environ.get("IOT_DEVICE_ID", "sim01")

DEFAULT_QOS = 1
DEFAULT_REPLAY_INTERVAL = 0.02
DEFAULT_HORIZON_HOURS = 24
DEFAULT_HOLDOUT_DAYS = 7

ALL_TELEMETRY_TOPIC = "iot/+/+/+"


@dataclass(frozen=True)
class MetricSpec:
    """一个环境指标的展示和校验信息。"""

    key: str
    label: str
    unit: str
    color: str
    soft_color: str
    decimals: int
    description: str
    filename: str


METRICS: dict[str, MetricSpec] = {
    "temperature": MetricSpec(
        key="temperature",
        label="温度",
        unit="°C",
        color="#000000",
        soft_color="#f0f0f0",
        decimals=1,
        description="近地面空气温度，单位为摄氏度。",
        filename="temperature.txt",
    ),
    "humidity": MetricSpec(
        key="humidity",
        label="湿度",
        unit="%RH",
        color="#000000",
        soft_color="#f0f0f0",
        decimals=0,
        description="相对湿度，单位为百分比。",
        filename="humidity.txt",
    ),
    "pressure": MetricSpec(
        key="pressure",
        label="气压",
        unit="hPa",
        color="#000000",
        soft_color="#f0f0f0",
        decimals=0,
        description="大气压强，单位为百帕。",
        filename="pressure.txt",
    ),
}

METRIC_KEYS: tuple[str, ...] = tuple(METRICS)


def get_data_dir() -> Path:
    """原始三份文本所在目录，可用 IOT_DATA_DIR 覆盖。"""

    return Path(os.environ.get("IOT_DATA_DIR", str(DEFAULT_DATA_DIR)))


def get_db_path() -> Path:
    """分析端 SQLite 数据库路径，可用 IOT_DB_PATH 覆盖。"""

    return Path(os.environ.get("IOT_DB_PATH", str(DEFAULT_DB_PATH)))


def topic_for(site: str, device: str, metric: str) -> str:
    return f"iot/{site}/{device}/{metric}"


_TOPIC_LEVEL = re.compile(r"^(?:\+|[A-Za-z0-9][A-Za-z0-9_-]{0,31})$")


def build_metric_filters(
    metrics: Iterable[str],
    *,
    site: str = "",
    device: str = "",
) -> list[str]:
    """把订阅端的可读选项转换成一组具体到指标层的 MQTT 主题过滤器。

    站点、设备留空表示该层使用 ``+``（任意单个层级）；不提供整包通配符
    ``iot/+/+/+``，因此每个选中的指标都有明确、可取消的订阅。
    """

    requested = set(metrics)
    unknown = requested.difference(METRIC_KEYS)
    if unknown:
        raise ValueError(f"未知指标：{', '.join(sorted(unknown))}")
    chosen = [metric for metric in METRIC_KEYS if metric in requested]
    site_level = site.strip() or "+"
    device_level = device.strip() or "+"
    for label, level in (("站点", site_level), ("设备", device_level)):
        if not _TOPIC_LEVEL.fullmatch(level):
            raise ValueError(f"{label}筛选只能填写字母、数字、下划线或连字符；留空表示全部，也可填 +")
    return [topic_for(site_level, device_level, metric) for metric in chosen]


def format_value(metric: str, value: float) -> str:
    spec = METRICS[metric]
    return f"{float(value):.{spec.decimals}f}"
