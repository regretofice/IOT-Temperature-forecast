"""园区模拟与演示规则。线上回放和离线预览使用相同的确定性变换。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import cos, pi, isfinite

import pandas as pd


@dataclass(frozen=True)
class House:
    site: str
    device: str
    crop: str
    temperature: tuple[int, int]
    humidity: tuple[int, int]
    warmth: float
    moisture: float

    @property
    def label(self) -> str:
        return f"{self.site[-2:]} 号棚 · {self.crop}"

    def reading(self, metric: str, raw: float, ts: datetime) -> float:
        # 保留室外气象的波动，叠加日照周期；同一时间点不受本次筛选范围影响。
        light = cos(((ts.hour + ts.minute / 60) - 14) * pi / 12)
        if metric == "temperature":
            return round(14 + 0.48 * raw + self.warmth + 2 * light, 1)
        if metric == "humidity":
            return round(min(100, max(0, 31 + 0.57 * raw + self.moisture - 4 * light)), 1)
        return raw  # 同一园区采用相同气压背景

    def simulate(self, frame: pd.DataFrame) -> pd.DataFrame:
        output = frame.copy()
        for key in frame:
            output[key] = [self.reading(key, x, ts) if pd.notna(x) else x
                           for ts, x in frame[key].items()]
        return output


HOUSES = (
    House("greenhouse01", "sim01", "草莓", (15, 26), (55, 80), 0, 0),
    House("greenhouse02", "sim02", "番茄", (17, 29), (50, 75), 2, -4),
    House("greenhouse03", "sim03", "黄瓜", (18, 30), (65, 88), 3, 8),
)
BY_PAIR = {(h.site, h.device): h for h in HOUSES}


def alerts(house: House, values: dict) -> list[tuple[str, str]]:
    """只评价当前有读数的指标，不把缺测解释为正常。"""
    issues = []
    for key, name, limits, actions in (
        ("temperature", "温度", house.temperature, ("检查保温覆盖和门窗", "检查遮阳和通风条件")),
        ("humidity", "湿度", house.humidity, ("核对土壤水分和灌溉记录", "检查叶面结露和通风情况")),
    ):
        value = values.get(key)
        if value is None or not isfinite(value):
            continue
        lo, hi = limits
        if value < lo:
            issues.append((name + "偏低", actions[0]))
        if value > hi:
            issues.append((name + "偏高", actions[1]))
    return issues


def outlook(house: House, prediction: pd.Series) -> str:
    low, high = house.temperature
    series = prediction.dropna()
    if series.empty:
        return "暂无可用的温度预测"
    risks = series[(series < low) | (series > high)]
    summary = f"预测范围 {series.min():.1f}–{series.max():.1f} °C。"
    if risks.empty:
        return summary + "各小时均在演示范围内，继续观察温度变化。"
    first = risks.index[0]
    name, action = alerts(house, {"temperature": risks.iloc[0]})[0]
    return summary + f"共 {len(risks)} 个小时越界，首次在 {first:%m-%d %H:%M} 出现{name}（{risks.iloc[0]:.1f} °C）。建议提前{action}。"
