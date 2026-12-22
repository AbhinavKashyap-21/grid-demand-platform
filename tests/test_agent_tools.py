from datetime import UTC, date, datetime

import pandas as pd
import pytest

from grid.agent.backend import SnapshotBackend
from grid.agent.tools import MAX_ROWS, Toolbox, tool_specs
from grid.dashboard import accuracy_summary, generation_mix

TODAY = date(2026, 12, 22)


def frames() -> dict[str, pd.DataFrame]:
    days = pd.date_range("2025-12-01", "2026-12-21", freq="D")
    demand = pd.DataFrame(
        [
            {
                "region_code": r,
                "local_date": d,
                "hours": 24,
                "total_mwh": 24 * base + d.day,
                "peak_mwh": base + 10 + d.day,
                "min_mwh": base - 10,
            }
            for r, base in (("ERCO", 1000.0), ("PJM", 3000.0))
            for d in days
        ]
    )
    months = pd.date_range("2025-01-01", "2026-11-01", freq="MS")
    generation = pd.DataFrame(
        [
            {"region_code": "ERCO", "month": m, "fuel_code": f, "mwh": v}
            for m in months
            for f, v in (("WND", 300.0), ("NG", 600.0), ("SUN", 100.0))
        ]
    )
    accuracy = pd.DataFrame(
        [
            {
                "region_code": r,
                "local_date": d,
                "source": s,
                "hours": 24,
                "abs_error_mwh": err,
                "actual_mwh": 1000.0,
                "hours_in_range": 20,
            }
            for r in ("ERCO", "PJM")
            for d in days[-30:]
            for s, err in (("operator", 50.0), ("naive_48h", 90.0))
        ]
    )
    stamps = pd.date_range("2026-12-23 06:00", periods=24, freq="h", tz="UTC")
    forecast = pd.DataFrame(
        {
            "region_code": "ERCO",
            "ts_utc": stamps,
            "issued_at": pd.Timestamp("2026-12-22 13:00", tz="UTC"),
            "local_date": pd.Timestamp("2026-12-23"),
            "p10_mwh": 900.0,
            "p50_mwh": [1000.0 + h for h in range(24)],
            "p90_mwh": 1200.0,
            "method": "model",
            "model_version": "1",
        }
    )
    return {"demand": demand, "generation": generation, "accuracy": accuracy, "forecast": forecast}


@pytest.fixture(scope="module")
def box():
    return Toolbox(SnapshotBackend(frames(), datetime(2026, 12, 22, 14, tzinfo=UTC)), TODAY)


def test_peak_and_average_follow_the_definitions(box):
    r = box.call(
        "query_metrics",
        {
            "metrics": ["demand_peak_mwh", "demand_avg_mwh"],
            "regions": ["ERCO"],
            "start": "2026-12-10",
            "end": "2026-12-10",
        },
    )
    assert r["rows"] == [{"demand_peak_mwh": 1020.0, "demand_avg_mwh": 1000.4167}]
    assert r["units"]["demand_peak_mwh"] == "MWh"


def test_every_result_names_its_sql_query_id_snapshot_and_source(box):
    r = box.call("query_metrics", {"metrics": ["demand_total_mwh"], "group_by": ["region"]})
    assert r["sql"].startswith("SELECT") and "?" not in r["sql"]
    assert r["query_id"].startswith("q_") and r["snapshot"] and r["sources"]
    assert (
        box.call("query_metrics", {"metrics": ["demand_total_mwh"], "group_by": ["region"]})["query_id"]
        == r["query_id"]
    )


def test_ranking_orders_and_limits_rows(box):
    r = box.call(
        "query_metrics",
        {"metrics": ["demand_total_mwh"], "group_by": ["region"], "order_by": "demand_total_mwh", "limit": 1},
    )
    assert [x["region"] for x in r["rows"]] == ["PJM"] and r["truncated"] is True


def test_compare_years_gives_change(box):
    r = box.call(
        "query_metrics",
        {"metrics": ["generation_mwh"], "group_by": ["region"], "compare_years": [2025, 2026]},
    )
    row = r["rows"][0]
    assert row["value_2025"] == 12000.0 and row["value_2026"] == 11000.0
    assert row["change_pct"] == pytest.approx(-8.3333, abs=1e-3)


def test_fuel_share_and_renewable_share(box):
    r = box.call(
        "query_metrics",
        {"metrics": ["fuel_share_pct"], "fuels": ["WND"], "start": "2025-01-01", "end": "2025-12-31"},
    )
    assert r["rows"][0]["fuel_share_pct"] == 30.0
    r = box.call(
        "query_metrics", {"metrics": ["renewable_share_pct"], "start": "2025-01-01", "end": "2025-12-31"}
    )
    assert r["rows"][0]["renewable_share_pct"] == 40.0


def test_generation_is_monthly_and_dates_must_align(box):
    r = box.call("query_metrics", {"metrics": ["generation_mwh"], "start": "2025-01-05", "end": "2025-02-28"})
    assert "monthly" in r["error"]


def test_forecast_reports_local_hour_range_issue_time_and_fallback_flag(box):
    r = box.call("get_forecast", {"region": "ERCO", "local_date": "2026-12-23"})
    s = r["summary"]
    assert len(r["rows"]) == 24 and s["peak_p50_mwh"] == 1023.0 and s["peak_hour_local"] == 23
    assert s["peak_p10_mwh"] == 900.0 and s["peak_p90_mwh"] == 1200.0
    assert s["issued_at_local"].startswith("2026-12-22T07:00") and s["fallback"] is False


def test_missing_forecast_is_a_note_not_an_error(box):
    r = box.call("get_forecast", {"region": "PJM", "local_date": "2026-12-23"})
    assert "error" not in r and r["rows"] == [] and "No forecast" in r["note"]


def test_explain_forecast_says_drivers_are_not_available(box):
    r = box.call("explain_forecast", {"region": "ERCO", "local_date": "2026-12-23"})
    assert "not available" in r["note"] and r["rows"] == []


def test_definitions_come_from_the_metrics_file(box):
    r = box.call("get_definition", {"term": "demand_peak_mwh"})
    assert r["rows"][0]["unit"] == "MWh" and "highest" in r["rows"][0]["definition"]


@pytest.mark.parametrize(
    "tool,args",
    [
        ("query_metrics", {"metrics": ["demand_total_mwh"], "regions": ["ERCO'; DROP TABLE demand; --"]}),
        ("query_metrics", {"metrics": ["demand_total_mwh; DROP TABLE demand"]}),
        ("query_metrics", {"metrics": ["demand_total_mwh"], "group_by": ["region; DROP TABLE demand"]}),
        ("query_metrics", {"metrics": ["demand_total_mwh"], "start": "2025-01-01'; DROP TABLE demand; --"}),
        ("query_metrics", {"metrics": ["demand_total_mwh"], "order_by": "1; DROP TABLE demand"}),
        ("query_metrics", {"metrics": ["demand_total_mwh"], "sql": "SELECT * FROM demand"}),
        ("query_metrics", {"metrics": ["demand_total_mwh"], "limit": MAX_ROWS + 1}),
        ("query_metrics", {"metrics": ["demand_total_mwh"], "start": "2027-01-01"}),
        ("query_metrics", {"metrics": ["demand_total_mwh", "generation_mwh"]}),
        ("query_metrics", {"metrics": ["fuel_share_pct"]}),
        ("query_metrics", {"metrics": ["demand_total_mwh"], "fuels": ["WND"]}),
        ("get_forecast", {"region": "TEXAS", "local_date": "2026-12-23"}),
        ("get_forecast", {"region": "ERCO", "local_date": "tomorrow"}),
        ("get_definition", {"term": "everything"}),
        ("delete_everything", {}),
    ],
)
def test_bad_requests_become_plain_messages(box, tool, args):
    r = box.call(tool, args)
    assert r["error"] and "Traceback" not in r["error"] and "DuckDB" not in r["error"]


def test_nothing_in_the_backend_can_be_changed_through_the_tools(box):
    before = len(box.backend.run("SELECT * FROM demand"))
    box.call("query_metrics", {"metrics": ["demand_total_mwh"], "regions": ["ERCO'; DELETE FROM demand; --"]})
    assert len(box.backend.run("SELECT * FROM demand")) == before


def test_tool_numbers_match_the_dashboard_functions(box):
    f = frames()
    since = pd.Timestamp("2026-12-01")
    dash = accuracy_summary(f["accuracy"], since).set_index(["region_code", "source"])["wape_pct"]
    r = box.call(
        "query_metrics",
        {"metrics": ["forecast_wape_pct"], "group_by": ["region", "source"], "start": "2026-12-01"},
    )
    for row in r["rows"]:
        assert row["forecast_wape_pct"] == pytest.approx(dash[(row["region"], row["source"])], abs=1e-3)
    mix = generation_mix(f["generation"], "ERCO", pd.Timestamp("2025-01-01"))
    wind = mix[mix["fuel"] == "Wind"]["mwh"].sum()
    r = box.call(
        "query_metrics",
        {
            "metrics": ["generation_mwh"],
            "regions": ["ERCO"],
            "fuels": ["WND"],
            "start": "2025-01-01",
            "end": "2026-11-30",
        },
    )
    assert r["rows"][0]["generation_mwh"] == wind


def test_specs_list_exactly_the_four_tools_with_fixed_choices():
    specs = {s["name"]: s for s in tool_specs()}
    assert set(specs) == {"query_metrics", "get_forecast", "explain_forecast", "get_definition"}
    assert specs["get_forecast"]["parameters"]["properties"]["region"]["enum"] == [
        "ERCO",
        "CISO",
        "PJM",
        "MISO",
        "NYIS",
    ]
