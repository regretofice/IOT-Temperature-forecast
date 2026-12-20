from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from iot_system.data_source import (
    DataSourceError,
    file_time_bounds,
    load_wide,
    quality_summary,
    select_window,
)


@pytest.fixture(scope="module")
def wide() -> pd.DataFrame:
    return load_wide()


def test_raw_dataset_structure(wide: pd.DataFrame) -> None:
    assert wide.shape == (8222, 3)
    assert list(wide.columns) == ["temperature", "humidity", "pressure"]
    assert wide.index.is_monotonic_increasing
    assert not wide.index.has_duplicates
    assert wide.index.name == "timestamp"
    first, last = file_time_bounds(wide)
    assert first == pd.Timestamp("2014-02-13 00:00:00")
    assert last == pd.Timestamp("2014-06-08 23:50:00")


def test_quality_counts_and_ranges(wide: pd.DataFrame) -> None:
    summary = quality_summary(wide).set_index("metric")
    assert int(summary.loc["temperature", "有效值"]) == 8207
    assert int(summary.loc["humidity", "有效值"]) == 8207
    assert int(summary.loc["pressure", "有效值"]) == 8203
    assert int(summary.loc["temperature", "缺失值"]) == 15
    assert int(summary.loc["humidity", "缺失值"]) == 15
    assert int(summary.loc["pressure", "缺失值"]) == 19
    assert (float(summary.loc["temperature", "最小值"]), float(summary.loc["temperature", "最大值"])) == (-3.0, 25.0)
    assert (float(summary.loc["humidity", "最小值"]), float(summary.loc["humidity", "最大值"])) == (12.0, 100.0)
    assert (float(summary.loc["pressure", "最小值"]), float(summary.loc["pressure", "最大值"])) == (986.0, 1038.0)
    assert int(wide.notna().all(axis=1).sum()) == 8203
    assert int(wide.isna().all(axis=1).sum()) == 15
    assert int(wide.isna().any(axis=1).sum()) == 19


def test_select_window_is_inclusive_and_does_not_fill_missing(wide: pd.DataFrame) -> None:
    chosen = select_window(wide, date(2014, 2, 13), date(2014, 2, 13), ["temperature"])
    assert list(chosen.columns) == ["temperature"]
    assert len(chosen) == 70
    assert chosen.index.min() == pd.Timestamp("2014-02-13 00:00:00")
    assert chosen.index.max() == pd.Timestamp("2014-02-13 23:50:00")
    assert chosen["temperature"].isna().sum() == 0
    # 2014-02-15 00:00 只有气压为空，温度、湿度仍然存在。
    one = wide.loc["2014-02-15 00:00:00"]
    assert pd.notna(one["temperature"]) and pd.notna(one["humidity"]) and pd.isna(one["pressure"])
    # 原始空字符串被保留成 NaN，而不是 0。
    assert chosen.notna().all().all()


def test_missing_data_file_is_reported(work_tmp, wide: pd.DataFrame) -> None:
    with pytest.raises(DataSourceError, match="缺少原始数据文件"):
        load_wide(work_tmp)
