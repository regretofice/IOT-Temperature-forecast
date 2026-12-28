from __future__ import annotations

import pandas as pd
import pytest

from iot_system.config import METRIC_KEYS, build_metric_filters
from iot_system.data_source import load_wide
from iot_system.farm import BY_PAIR, HOUSES, alerts, outlook
from iot_system.forecast import run_temperature_forecast
from iot_system.replay import ReplayRunner
from iot_system.storage import TelemetryStore


@pytest.fixture(scope="module")
def raw():
    return load_wide()


def test_simulation_preserves_source_and_gaps(raw):
    before = raw.copy()
    assert len(BY_PAIR) == 3
    for house in HOUSES:
        values = house.simulate(raw)
        assert values.isna().equals(raw.isna())
        assert values["humidity"].dropna().between(0, 100).all()
        assert values["pressure"].equals(raw["pressure"])
        assert values.count().sum() == 24617
        pd.testing.assert_frame_equal(house.simulate(raw.tail(7)), values.tail(7))
    pd.testing.assert_frame_equal(raw, before)


def test_selective_replay_and_import_match(raw, tmp_path):
    sample = raw.iloc[:150].copy()
    sample.iloc[2, 0] = float("nan")
    sent = []
    runner = ReplayRunner(sent.append, houses=HOUSES)
    runner.start(sample, METRIC_KEYS, interval=0)
    runner.join(5)
    assert runner.snapshot().state == "finished"
    assert len(sent) == runner.snapshot().planned_messages == 3 * sample.count().sum()
    assert [m.seq for m in sent] == list(range(1, len(sent) + 1))
    assert [m.ts for m in sent] == sorted(m.ts for m in sent)
    store = TelemetryStore(tmp_path / "mixed.db")
    store.initialize()
    assert store.recent_wide("greenhouse01", "sim01").empty
    store.import_wide(sample)
    store.ingest_batch((m, m.to_json(), m.topic, m.sent_at) for m in sent)
    for house in HOUSES:
        filters = build_metric_filters(["temperature"], site=house.site, device=house.device)
        selected = [m for m in sent if m.topic in filters]
        assert len(selected) == sample.temperature.count()
        expected = house.simulate(sample)
        pair = dict(site=house.site, device=house.device)
        assert store.import_wide(expected, **pair) == (0, sample.count().sum())
        got = store.load_wide(**pair)
        pd.testing.assert_frame_equal(got, expected.dropna(how="all"), check_names=False)
        recent = store.recent_wide(**pair)
        pd.testing.assert_frame_equal(recent, got.loc[got.index[-1] - pd.Timedelta(hours=24):])
    assert store.counts()["total"] == 4 * sample.count().sum()


def test_one_house_one_metric(raw):
    out = []
    runner = ReplayRunner(out.append, houses=(HOUSES[1],))
    runner.start(raw.head(7), ["humidity"], interval=0)
    runner.join(3)
    assert runner.snapshot().last_source == HOUSES[1].label
    assert len(out) == raw.head(7)["humidity"].count()
    assert {m.topic for m in out} == {"iot/greenhouse02/sim02/humidity"}


@pytest.mark.parametrize("house", HOUSES)
def test_alert_thresholds_and_risk_timing(house):
    low, high = house.temperature
    dry, damp = house.humidity
    assert not alerts(house, {"temperature": low, "humidity": damp})
    assert not alerts(house, {"temperature": high, "humidity": dry})
    assert not alerts(house, {"temperature": float("nan")})
    assert len(alerts(house, {"temperature": low - 1, "humidity": damp + 1})) == 2
    times = pd.date_range("2014-06-08 23:00", periods=3, freq="h")
    risk = outlook(house, pd.Series([low, high + 1, low - 2], index=times))
    assert "2 个小时越界" in risk and "06-09 00:00" in risk and "偏高" in risk
    assert "范围内" in outlook(house, pd.Series([low, high]))


def test_greenhouse_forecast_is_per_device(raw):
    house = HOUSES[0]
    frame = house.simulate(raw)
    forecast = run_temperature_forecast(frame)
    series = forecast.future[forecast.recommended]
    assert len(series) == 24
    assert series.index.min() > frame.index.max()
    assert "预测范围" in outlook(house, series)
