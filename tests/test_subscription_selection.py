from __future__ import annotations

import pytest

from iot_system.config import build_metric_filters


def test_default_selection_subscribes_each_metric_not_whole_wildcard() -> None:
    filters = build_metric_filters(["temperature", "humidity", "pressure"])
    assert filters == [
        "iot/+/+/temperature",
        "iot/+/+/humidity",
        "iot/+/+/pressure",
    ]
    assert "iot/+/+/+" not in filters


def test_selected_metrics_keep_canonical_order_and_scope() -> None:
    filters = build_metric_filters(
        ["pressure", "temperature"],
        site="demo",
        device="sim01",
    )
    assert filters == ["iot/demo/sim01/temperature", "iot/demo/sim01/pressure"]
    assert build_metric_filters(["humidity"]) == ["iot/+/+/humidity"]
    assert build_metric_filters(["humidity"], site="demo") == ["iot/demo/+/humidity"]
    assert build_metric_filters(["humidity"], device="sim01") == ["iot/+/sim01/humidity"]
    assert build_metric_filters([]) == []


@pytest.mark.parametrize("site", ["demo/bad", "demo +", "#", "_demo", "站"])
def test_invalid_site_filter_is_rejected(site: str) -> None:
    with pytest.raises(ValueError, match="站点筛选"):
        build_metric_filters(["temperature"], site=site)


def test_invalid_device_filter_and_unknown_metric_are_rejected() -> None:
    with pytest.raises(ValueError, match="设备筛选"):
        build_metric_filters(["temperature"], device="sim01/+")
    with pytest.raises(ValueError, match="未知指标"):
        build_metric_filters(["wind"])
