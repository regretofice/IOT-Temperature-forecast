"""温度预测：小时重采样、直接多步岭回归、时间外回测。

最终方案来自对真实数据的比较：
* 持续性基线和日周期基线提供参照；
* 递归的一步模型误差会逐步累积，树模型在样本外也弱于线性模型；
* 因此使用“直接多步岭回归”：未来第 h 小时单独训练一个模型，输入包括
  预测起点可获得的温度/湿度/气压滞后、滑动统计以及目标时刻的日历特征。

防止数据泄漏的约定：
* 测试期固定为最后 holdout_days 天，绝不随机打乱；
* 训练目标全部早于测试期，参数也不在测试期上重新拟合；
* 测试期采用滚动起点：预测下一段 24 小时时，只允许使用该起点前的实际值。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .config import DEFAULT_HOLDOUT_DAYS, DEFAULT_HORIZON_HOURS, METRICS, METRIC_KEYS


class ForecastError(ValueError):
    """数据不足或无法完成预测。"""


MIN_ORIGIN = 168
MAX_INTERPOLATE_HOURS = 6
RIDGE_ALPHA = 100.0
MODEL_ORDER = ("persistence", "seasonal_naive", "multi_ridge")
MODEL_LABELS = {
    "persistence": "持续性基线",
    "seasonal_naive": "日周期基线（前一日同时刻）",
    "multi_ridge": "直接多步岭回归",
}


@dataclass
class ForecastResult:
    hourly: pd.Series
    interpolated_hours: dict[str, int]
    train_start: pd.Timestamp
    train_end: pd.Timestamp
    test_start: pd.Timestamp
    test_end: pd.Timestamp
    actual: pd.Series
    predictions: pd.DataFrame
    metrics: pd.DataFrame
    future: pd.DataFrame
    recommended: str
    horizon_hours: int
    holdout_days: int


def to_hourly_environment(wide: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """把三种指标聚合到整点小时均值，只用于建模。

    原始图表和数据库不调用此函数，因此原始缺失不会被悄悄填平。
    建模时只为很短的内部缺口按时间线性插值，最多连续 6 小时；
    若仍有长缺口则明确报错，不用猜测的数据训练模型。
    """

    if "temperature" not in wide or wide["temperature"].notna().sum() < 24:
        raise ForecastError("温度数据不足 24 条，暂时不能预测")
    raw_temperature = wide["temperature"].dropna().astype("float64").sort_index()
    raw_temperature.index = pd.DatetimeIndex(raw_temperature.index)
    temp_hourly = raw_temperature.resample("1h").mean().dropna()
    first_hour = temp_hourly.index.min().ceil("h")
    last_hour = temp_hourly.index.max().floor("h")
    grid = pd.date_range(first_hour, last_hour, freq="h")
    frame = pd.DataFrame(index=grid)
    counts: dict[str, int] = {}
    for metric in METRIC_KEYS:
        if metric not in wide or wide[metric].notna().sum() == 0:
            raise ForecastError(f"缺少{METRICS[metric].label}数据，无法构造辅助特征")
        series = wide[metric].dropna().astype("float64").sort_index()
        series.index = pd.DatetimeIndex(series.index)
        hourly = series.resample("1h").mean().reindex(grid)
        valid_before = int(hourly.notna().sum())
        hourly = hourly.interpolate(method="time", limit=MAX_INTERPOLATE_HOURS, limit_area="inside")
        counts[metric] = int(hourly.notna().sum()) - valid_before
        if hourly.isna().any():
            raise ForecastError(
                f"{METRICS[metric].label}按小时聚合后仍有超过 {MAX_INTERPOLATE_HOURS} 小时的连续缺口，无法建模"
            )
        frame[metric] = hourly.astype("float64")
    frame.index.name = "timestamp"
    return frame, counts


def to_hourly_temperature(wide: pd.DataFrame) -> tuple[pd.Series, int]:
    """兼容便捷接口：返回温度小时序列及温度插值小时数。"""

    frame, counts = to_hourly_environment(wide)
    series = frame["temperature"].copy()
    series.name = "temperature"
    return series, counts["temperature"]


class _FeatureBuilder:
    """从小时序列构造直接多步模型所需的特征。

    pos 表示预测起点（最后一个已知观测的位置），目标位置为 pos + h。
    h 不超过 24 时，seasonal 使用的是起点时刻及以前的真实温度。
    """

    def __init__(self, hourly: pd.DataFrame) -> None:
        self.index = pd.DatetimeIndex(hourly.index)
        self.values = {metric: hourly[metric].to_numpy(dtype="float64") for metric in METRIC_KEYS}
        self.rolling: dict[str, dict[str, np.ndarray]] = {}
        for metric in METRIC_KEYS:
            series = pd.Series(self.values[metric])
            self.rolling[metric] = {
                "mean24": series.rolling(24).mean().to_numpy(),
                "std24": series.rolling(24).std().to_numpy(),
                "mean72": series.rolling(72).mean().to_numpy(),
                "mean168": series.rolling(168).mean().to_numpy(),
            }

    def frame(
        self,
        positions: np.ndarray,
        horizon: int,
        *,
        target_index: pd.DatetimeIndex | None = None,
    ) -> pd.DataFrame:
        pos = np.asarray(positions, dtype="int64")
        if target_index is None:
            times = self.index[pos + horizon]
        else:
            times = pd.DatetimeIndex(target_index)
        values = self.values
        features: dict[str, np.ndarray] = {}

        v = values["temperature"]
        stats = self.rolling["temperature"]
        features.update(
            {
                "temp_last": v[pos],
                "temp_lag1": v[pos - 1],
                "temp_lag2": v[pos - 2],
                "temp_lag3": v[pos - 3],
                "temp_lag6": v[pos - 6],
                "temp_lag24": v[pos - 24],
                "temp_lag48": v[pos - 48],
                "temp_std24": stats["std24"][pos],
                "temp_d1": v[pos] - v[pos - 1],
                "temp_dday": v[pos] - v[pos - 24],
                "temp_mean24": stats["mean24"][pos],
                "temp_mean72": stats["mean72"][pos],
                "temp_mean168": stats["mean168"][pos],
                "seasonal": v[pos + horizon - 24],
                "seasonal_gap_recent": v[pos] - v[pos + horizon - 24],
            }
        )

        for metric in ("humidity", "pressure"):
            v = values[metric]
            stats = self.rolling[metric]
            base = stats["mean24"][pos]
            features[f"{metric}_last"] = v[pos]
            features[f"{metric}_lag1"] = v[pos - 1]
            features[f"{metric}_lag24"] = v[pos - 24]
            features[f"{metric}_mean24"] = base
            features[f"{metric}_mean168"] = stats["mean168"][pos]
            features[f"{metric}_d1"] = v[pos] - v[pos - 1]
            features[f"{metric}_dday"] = v[pos] - v[pos - 24]
            features[f"{metric}_above_mean"] = v[pos] - base

        hour = 2 * np.pi * times.hour.to_numpy(dtype=float) / 24
        day_of_year = times.day_of_year.to_numpy(dtype=float)
        day_of_week = times.day_of_week.to_numpy(dtype=float)
        year_angle = 2 * np.pi * day_of_year / 365.25
        week_angle = 2 * np.pi * day_of_week / 7
        days = (times - self.index[0]).days.to_numpy(dtype=float)
        for k in (1, 2, 3):
            features[f"hour_sin{k}"] = np.sin(k * hour)
            features[f"hour_cos{k}"] = np.cos(k * hour)
        for k in (1, 2):
            features[f"doy_sin{k}"] = np.sin(k * year_angle)
            features[f"doy_cos{k}"] = np.cos(k * year_angle)
        features["dow_sin"] = np.sin(week_angle)
        features["dow_cos"] = np.cos(week_angle)
        features["trend"] = days / 100.0
        features["trend2"] = (days / 100.0) ** 2
        return pd.DataFrame(features)


def _fit_direct_models(
    builder: _FeatureBuilder,
    target_end_exclusive: int,
    horizon: int,
) -> dict[int, object]:
    """为 1..horizon 的每个步长各拟合一个岭回归模型。"""

    target_values = builder.values["temperature"]
    models: dict[int, object] = {}
    for step in range(1, horizon + 1):
        origins = np.arange(MIN_ORIGIN, target_end_exclusive - step)
        if len(origins) < 400:
            raise ForecastError("可用于训练的历史时段太短，请再回放一些历史数据")
        X = builder.frame(origins, step)
        y = target_values[origins + step]
        model = make_pipeline(StandardScaler(), Ridge(alpha=RIDGE_ALPHA))
        model.fit(X, y)
        models[step] = model
    return models


def _predict_direct(
    models: dict[int, object],
    builder: _FeatureBuilder,
    origin_position: int,
    target_index: pd.DatetimeIndex,
) -> np.ndarray:
    predictions: list[float] = []
    for step, timestamp in enumerate(target_index, start=1):
        if step not in models:
            raise ForecastError("预测步长超过已训练模型范围")
        X = builder.frame(
            np.asarray([origin_position]), step, target_index=pd.DatetimeIndex([timestamp])
        )
        predictions.append(float(models[step].predict(X)[0]))
    return np.asarray(predictions, dtype="float64")


def _baseline_predictions(
    model_name: str,
    history: pd.Series,
    target_index: pd.DatetimeIndex,
) -> np.ndarray:
    horizon = len(target_index)
    if len(history) < 24:
        raise ForecastError("基线预测至少需要 24 小时历史数据")
    if model_name == "persistence":
        return np.full(horizon, float(history.iloc[-1]))
    if model_name == "seasonal_naive":
        if horizon > 24:
            raise ForecastError("日周期基线当前只实现 24 小时预测")
        return history.iloc[-24:].to_numpy(dtype="float64")[:horizon].copy()
    raise ValueError(f"未知基线：{model_name}")


def _regression_metrics(actual: np.ndarray, predicted: np.ndarray) -> dict[str, float]:
    error = predicted - actual
    sse = float(np.sum(error**2))
    sst = float(np.sum((actual - actual.mean()) ** 2))
    return {
        "MAE": float(np.mean(np.abs(error))),
        "RMSE": float(math.sqrt(np.mean(error**2))),
        "R²": 1.0 - sse / sst if sst > 0 else math.nan,
    }


def run_temperature_forecast(
    wide: pd.DataFrame,
    *,
    horizon_hours: int = DEFAULT_HORIZON_HOURS,
    holdout_days: int = DEFAULT_HOLDOUT_DAYS,
) -> ForecastResult:
    """在最后 holdout_days 天上滚动回测，并给出之后 horizon_hours 的预测。"""

    if not 1 <= horizon_hours <= 24:
        raise ForecastError("预测时长必须在 1～24 小时之间")
    if not 3 <= holdout_days <= 30:
        raise ForecastError("回测天数必须在 3～30 天之间")

    hourly_env, interpolated = to_hourly_environment(wide)
    hourly = hourly_env["temperature"].copy()
    hourly.name = "temperature"
    n_hours = len(hourly)
    test_hours = holdout_days * 24
    required = MIN_ORIGIN + 400 + test_hours + horizon_hours
    if n_hours < required:
        raise ForecastError(
            f"目前只有 {n_hours} 小时的小时序列，至少需要 {required} 小时；"
            "请继续回放历史数据，或在左侧点击“导入原始数据（离线全量）”补齐。"
        )

    test_start_pos = n_hours - test_hours
    test_start = hourly.index[test_start_pos]
    test_end = hourly.index[-1]
    train = hourly.iloc[:test_start_pos]
    actual = hourly.iloc[test_start_pos:].copy()
    builder = _FeatureBuilder(hourly_env)

    # 所有模型参数仅使用测试开始之前的目标值拟合。
    direct_models = _fit_direct_models(builder, test_start_pos, horizon_hours)
    predictions = pd.DataFrame(index=actual.index, columns=list(MODEL_ORDER), dtype="float64")

    # 每 24 小时滚动一次预测起点；起点前（含起点）的全部实际值可作为历史特征。
    for offset in range(0, len(actual), horizon_hours):
        target_index = actual.index[offset : offset + horizon_hours]
        origin_position = test_start_pos + offset - 1
        history = hourly.iloc[: origin_position + 1]
        for name in MODEL_ORDER[:2]:
            predictions.loc[target_index, name] = _baseline_predictions(name, history, target_index)
        predictions.loc[target_index, "multi_ridge"] = _predict_direct(
            direct_models, builder, origin_position, target_index
        )

    rows: list[dict[str, object]] = []
    actual_values = actual.to_numpy(dtype="float64")
    for name in MODEL_ORDER:
        values = predictions[name].to_numpy(dtype="float64")
        rows.append({"模型": MODEL_LABELS[name], "代码": name, **_regression_metrics(actual_values, values)})
    metrics = pd.DataFrame(rows).set_index("代码")
    recommended = str(metrics["RMSE"].idxmin())

    # 真正的外推：用全部已知历史重新拟合，预测最后一个观测之后的 horizon_hours 小时。
    future_index = pd.date_range(
        hourly.index[-1] + pd.Timedelta(hours=1), periods=horizon_hours, freq="h"
    )
    future = pd.DataFrame(index=future_index, columns=list(MODEL_ORDER), dtype="float64")
    future_models = _fit_direct_models(builder, n_hours, horizon_hours)
    for name in MODEL_ORDER[:2]:
        future[name] = _baseline_predictions(name, hourly, future_index)
    future["multi_ridge"] = _predict_direct(future_models, builder, n_hours - 1, future_index)

    return ForecastResult(
        hourly=hourly,
        interpolated_hours=interpolated,
        train_start=train.index[0],
        train_end=train.index[-1],
        test_start=test_start,
        test_end=test_end,
        actual=actual,
        predictions=predictions.astype("float64"),
        metrics=metrics,
        future=future.astype("float64"),
        recommended=recommended,
        horizon_hours=horizon_hours,
        holdout_days=holdout_days,
    )
