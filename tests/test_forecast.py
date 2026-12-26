from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from iot_system.data_source import load_wide
from iot_system.forecast import (
    MODEL_ORDER,
    ForecastError,
    run_temperature_forecast,
    to_hourly_environment,
)
from iot_system.storage import TelemetryStore


@pytest.fixture(scope="module")
def wide() -> pd.DataFrame:
    return load_wide()


@pytest.fixture(scope="module")
def result(wide: pd.DataFrame):
    return run_temperature_forecast(wide, horizon_hours=24, holdout_days=7)


def test_hourly_preparation_only_interpolates_short_internal_gaps(wide: pd.DataFrame) -> None:
    hourly, counts = to_hourly_environment(wide)
    assert len(hourly) == 2784
    assert list(hourly.columns) == ["temperature", "humidity", "pressure"]
    assert counts["temperature"] == 16
    assert counts["humidity"] == 16
    assert counts["pressure"] == 16
    assert hourly.notna().all().all()
    assert hourly.index.freq is not None
    # 原始宽表不受影响。
    assert int(wide.isna().sum().sum()) == 49


def test_chronological_split_without_leakage(result) -> None:
    assert result.test_start == pd.Timestamp("2014-06-02 00:00:00")
    assert result.test_end == pd.Timestamp("2014-06-08 23:00:00")
    assert result.train_end < result.test_start
    assert result.train_end == result.test_start - pd.Timedelta(hours=1)
    assert len(result.actual) == 7 * 24
    assert list(result.predictions.index) == list(result.actual.index)
    assert result.train_start == result.hourly.index[0]
    assert len(result.hourly) == len(result.actual) + int((result.train_end - result.train_start).total_seconds() // 3600) + 1


def test_predictions_are_finite_and_metrics_are_consistent(result) -> None:
    assert set(MODEL_ORDER) == set(result.predictions.columns)
    assert np.isfinite(result.predictions.to_numpy()).all()
    for name in MODEL_ORDER:
        predicted = result.predictions[name].to_numpy()
        actual = result.actual.to_numpy()
        rmse = float(np.sqrt(np.mean((predicted - actual) ** 2)))
        assert result.metrics.loc[name, "RMSE"] == pytest.approx(rmse, rel=1e-10)
        assert result.metrics.loc[name, "MAE"] == pytest.approx(float(np.mean(np.abs(predicted - actual))), rel=1e-10)
    # 这些数值是固定数据、固定随机性下的回归保护，不是对未知数据的性能保证。
    assert result.recommended == "multi_ridge"
    assert result.metrics.loc["multi_ridge", "R²"] > 0.70
    assert result.metrics.loc["multi_ridge", "RMSE"] < result.metrics.loc["seasonal_naive", "RMSE"]
    assert result.metrics.loc["multi_ridge", "RMSE"] < result.metrics.loc["persistence", "RMSE"]


def test_future_forecast_is_after_last_observation(result) -> None:
    assert len(result.future) == 24
    assert result.future.index[0] == result.hourly.index[-1] + pd.Timedelta(hours=1)
    assert result.future.index[-1] == result.hourly.index[-1] + pd.Timedelta(hours=24)
    assert np.isfinite(result.future.to_numpy()).all()
    # 合理温度范围仅用于捕获单位或外推方向错误。
    assert result.future["multi_ridge"].between(-20, 50).all()
    assert int(result.future["persistence"].nunique()) == 1
    seasonal = result.future["seasonal_naive"].to_numpy()
    assert np.allclose(seasonal[:24], result.hourly.iloc[-24:].to_numpy())


def test_different_horizon_and_insufficient_data(wide: pd.DataFrame) -> None:
    short = run_temperature_forecast(wide, horizon_hours=6, holdout_days=3)
    assert len(short.actual) == 72
    assert len(short.future) == 6
    assert np.isfinite(short.predictions.to_numpy()).all()
    with pytest.raises(ForecastError, match="至少需要"):
        run_temperature_forecast(wide.iloc[:600])
    with pytest.raises(ForecastError, match="预测时长"):
        run_temperature_forecast(wide, horizon_hours=48)


def test_import_wide_into_store_then_forecast(tmp_path, wide: pd.DataFrame) -> None:
    store = TelemetryStore(tmp_path / "import_history.db")
    store.initialize()
    inserted, duplicates = store.import_wide(wide)
    assert inserted == 24617
    assert duplicates == 0
    again, repeated = store.import_wide(wide)
    assert again == 0
    assert repeated == 24617
    stored = store.load_wide(site="demo", device="sim01")
    result = run_temperature_forecast(stored, horizon_hours=24, holdout_days=7)
    assert len(result.future) == 24
    assert result.recommended == "multi_ridge"
    assert result.metrics.loc["multi_ridge", "R²"] > 0.70
