from datetime import UTC, date, datetime

import pytest
from test_agent_tools import frames

from grid.agent.backend import SnapshotBackend
from grid.agent.charts import chart_spec, describe, shown
from grid.agent.tools import Toolbox


@pytest.fixture(scope="module")
def box():
    return Toolbox(SnapshotBackend(frames(), datetime(2026, 12, 22, 14, tzinfo=UTC)), date(2026, 12, 22))


def metric(box, **args):
    return box.call("query_metrics", args)


def test_a_forecast_is_drawn_as_a_band_over_the_day(box):
    result = box.call("get_forecast", {"region": "ERCO", "local_date": "2026-12-23"})
    spec = chart_spec([result])
    assert spec["kind"] == "band" and spec["region"] == "ERCO"
    assert spec["x"] == list(range(24)) and len(spec["p10"]) == len(spec["p50"]) == len(spec["p90"]) == 24
    assert spec["p10"][0] <= spec["p50"][0] <= spec["p90"][0]
    assert "23" in spec["title"]


def test_regions_are_compared_with_bars(box):
    result = metric(
        box, metrics=["demand_total_mwh"], group_by=["region"], start="2026-01-01", end="2026-12-21"
    )
    spec = chart_spec([result])
    assert spec["kind"] == "bar" and spec["by"] == "region"
    assert sorted(spec["x"]) == ["ERCO", "PJM"] and len(spec["y"]) == 2


def test_one_bar_is_not_worth_a_chart(box):
    result = metric(
        box, metrics=["demand_total_mwh"], group_by=["region"], order_by="demand_total_mwh", limit=1
    )
    assert len(result["rows"]) == 1 and chart_spec([result]) is None


def test_a_comparison_of_two_years_draws_the_change(box):
    result = metric(box, metrics=["generation_mwh"], group_by=["region"], compare_years=[2025, 2026])
    spec = chart_spec([result])
    assert spec is None or spec["kind"] == "bar"  # one region has generation in this data
    two = metric(box, metrics=["demand_total_mwh"], group_by=["region"], compare_years=[2025, 2026])
    spec = chart_spec([two])
    assert spec["kind"] == "bar" and spec["unit"] == "%"
    assert spec["y"] == [r["change_pct"] for r in two["rows"]]


def test_a_trend_over_years_is_a_line(box):
    result = metric(box, metrics=["demand_total_mwh"], regions=["ERCO"], group_by=["year"])
    spec = chart_spec([result])
    assert spec["kind"] == "line" and spec["period"] == "year" and list(spec["series"]) == [""]
    assert len(spec["series"][""]["x"]) >= 2


def test_a_trend_for_several_regions_has_one_line_each(box):
    result = metric(box, metrics=["demand_total_mwh"], group_by=["region", "month"], start="2026-01-01")
    spec = chart_spec([result])
    assert spec["kind"] == "line" and sorted(spec["series"]) == ["ERCO", "PJM"]


def test_a_single_number_or_a_definition_has_no_chart(box):
    one = metric(box, metrics=["demand_peak_mwh"], regions=["ERCO"], start="2026-12-10", end="2026-12-10")
    assert chart_spec([one]) is None
    assert chart_spec([box.call("get_definition", {"term": "WAPE"})]) is None
    assert chart_spec([]) is None


def test_failed_and_empty_results_are_never_drawn(box):
    failed = box.call("query_metrics", {"metrics": ["not_a_metric"]})
    assert "error" in failed and chart_spec([failed]) is None
    empty = metric(
        box, metrics=["demand_total_mwh"], group_by=["region"], start="1999-01-01", end="1999-12-31"
    )
    assert chart_spec([empty]) is None


def test_the_newest_result_that_suits_a_chart_is_the_one_drawn(box):
    bars = metric(
        box, metrics=["demand_total_mwh"], group_by=["region"], start="2026-01-01", end="2026-12-21"
    )
    band = box.call("get_forecast", {"region": "ERCO", "local_date": "2026-12-23"})
    single = metric(box, metrics=["demand_peak_mwh"], regions=["ERCO"], start="2026-12-10", end="2026-12-10")
    assert chart_spec([band, bars])["kind"] == "bar"
    assert chart_spec([bars, band, single])["kind"] == "band"


def test_the_description_of_a_band_names_the_highest_hour(box):
    spec = chart_spec([box.call("get_forecast", {"region": "ERCO", "local_date": "2026-12-23"})])
    text = describe(spec)
    assert "23:00" in text and "1,023 MWh" in text and "P10 to P90" in text


def test_the_description_of_bars_gives_every_bar(box):
    spec = chart_spec(
        [metric(box, metrics=["demand_total_mwh"], group_by=["region"], start="2026-01-01", end="2026-12-21")]
    )
    text = describe(spec)
    assert text.startswith("Bar chart") and all(
        f"{x}: {y:,.1f}" in text for x, y in zip(spec["x"], spec["y"], strict=True)
    )


def test_the_description_of_a_line_gives_its_first_and_last_points(box):
    spec = chart_spec([metric(box, metrics=["demand_total_mwh"], regions=["ERCO"], group_by=["year"])])
    series = spec["series"][""]
    text = describe(spec)
    assert (
        text.startswith("Line chart")
        and f"{series['y'][0]:,.1f}" in text
        and f"{series['y'][-1]:,.1f}" in text
    )


def test_a_tiny_negative_number_is_not_shown_as_minus_zero():
    assert shown(-0.04) == "0.0" and shown(-0.06) == "-0.1" and shown(1234.56) == "1,234.6"
    spec = {"kind": "bar", "title": "Change", "unit": "%", "by": "region", "x": ["CISO"], "y": [-0.03]}
    assert "CISO: 0.0%" in describe(spec)
