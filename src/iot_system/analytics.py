"""纯 pandas/NumPy 的数据概览与相关性分析，不依赖 Streamlit。"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .config import METRICS, METRIC_KEYS


def metric_summary(wide: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for metric in METRIC_KEYS:
        spec = METRICS[metric]
        valid = wide[metric].dropna().astype("float64") if metric in wide else pd.Series(dtype="float64")
        rows.append(
            {
                "metric": metric,
                "指标": spec.label,
                "单位": spec.unit,
                "有效点数": int(valid.size),
                "缺失点数": int(wide[metric].isna().sum()) if metric in wide else 0,
                "最小值": float(valid.min()) if valid.size else math.nan,
                "最大值": float(valid.max()) if valid.size else math.nan,
                "均值": float(valid.mean()) if valid.size else math.nan,
                "中位数": float(valid.median()) if valid.size else math.nan,
                "标准差": float(valid.std()) if valid.size > 1 else math.nan,
            }
        )
    return pd.DataFrame(rows)


def correlation_matrix(wide: pd.DataFrame, method: str = "pearson") -> pd.DataFrame:
    columns = [metric for metric in METRIC_KEYS if metric in wide.columns]
    return wide[columns].astype("float64").corr(method=method, min_periods=3)


def correlation_value(wide: pd.DataFrame, x: str, y: str, method: str = "pearson") -> tuple[float, int]:
    pair = wide[[x, y]].dropna().astype("float64")
    if len(pair) < 3:
        return math.nan, len(pair)
    return float(pair[x].corr(pair[y], method=method)), len(pair)


def linear_fit(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """返回一元线性拟合的斜率、截距；样本不足时返回 NaN。"""

    mask = np.isfinite(x) & np.isfinite(y)
    if mask.sum() < 2 or np.ptp(x[mask]) == 0:
        return math.nan, math.nan
    slope, intercept = np.polyfit(x[mask], y[mask], 1)
    return float(slope), float(intercept)


def interp_gaps(wide: pd.DataFrame) -> dict[str, int]:
    """仅用于数据质量概览：统计各指标时间轴上的可见缺口。"""

    result: dict[str, int] = {}
    for metric in METRIC_KEYS:
        if metric not in wide:
            result[metric] = 0
            continue
        timestamps = pd.DatetimeIndex(wide.index)
        if len(timestamps) < 2:
            result[metric] = 0
            continue
        expected = pd.date_range(timestamps.min(), timestamps.max(), freq="10min")
        actual = set(timestamps[wide[metric].notna()])
        result[metric] = int(sum(1 for ts in expected if ts not in actual))
    return result
