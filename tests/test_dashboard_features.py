from pathlib import Path

import pandas as pd

from grid.dashboard import (
    age,
    biggest_gap,
    comparisons,
    daily_health,
    daily_summary,
    day_error,
    peak_risk,
    renewable_share,
    replay_days,
    rolling_average,
    rolling_error,
    season_rank,
    signed_pct,
    takeaway,
    weekday_error,
    worst_days,
)


def daily(dates, peaks, region="ERCO", hours=24):
    return pd.DataFrame({"region_code": region, "local_date": pd.to_datetime(dates), "hours": hours,
                         "peak_mwh": peaks})


def test_peak_risk_is_near_within_three_percent_and_upper_when_only_the_range_passes_the_high():
    table = pd.DataFrame({"region_code": ["A", "B", "C"], "day": pd.Timestamp("2026-12-22"),
                          "peak_mwh": [97.0, 90.0, 66.0], "high_mwh": [99.0, 101.0, 70.0]})
    past = pd.concat([daily(["2026-07-01", "2019-07-01"], [100, 150], code) for code in "ABC"])
    risk = peak_risk(table, past)
    assert [risk[code]["level"] for code in "ABC"] == ["near", "upper", "normal"]
    assert (risk["C"]["year_high"], risk["C"]["all_time"], round(risk["C"]["below_pct"])) == (100, 150, 34)


def test_biggest_gap_is_signed_and_needs_both_forecasts():
    assert biggest_gap([None, 102, 90], [100, 100, 100]) == (2, -10.0)
    assert biggest_gap([None, 1], [1, None]) is None


def test_comparisons_match_local_hours_and_leave_unloaded_days_empty():
    hours = pd.date_range("2026-12-13 06:00", "2026-12-21 14:00", freq="h", tz="UTC")
    recent = pd.DataFrame({"region_code": "ERCO", "ts_utc": hours, "demand_mwh": range(len(hours))})
    ahead = pd.Series(pd.date_range("2026-12-22 06:00", periods=2, freq="h", tz="UTC"))
    found = {c["key"]: c for c in comparisons(recent, "ERCO", "America/Chicago",
                                              pd.Timestamp("2026-12-22"), ahead)}
    assert str(found["yesterday"]["day"]) == "2026-12-20"
    assert found["yesterday"]["values"] == [168, 169]
    assert found["week"]["values"] == [48, 49]
    assert found["year"]["values"] is None


def test_a_day_can_be_replayed_only_when_every_hour_has_actual_demand():
    hours = pd.date_range("2026-12-20 06:00", periods=48, freq="h", tz="UTC")
    days_of = [pd.Timestamp("2026-12-20")] * 24 + [pd.Timestamp("2026-12-21")] * 24
    forecast = pd.DataFrame({"region_code": "ERCO", "ts_utc": hours, "p10_mwh": 90, "p50_mwh": 110,
                             "p90_mwh": 120,
                             "local_date": days_of})
    recent = pd.DataFrame({"region_code": "ERCO", "ts_utc": hours[:30], "demand_mwh": 100.0})
    days = replay_days(forecast, recent, "ERCO")
    assert days == [pd.Timestamp("2026-12-20")]
    assert day_error(forecast, recent, "ERCO", days[0]) == {"wape_pct": 10.0, "inside": 24, "ranged": 24,
                                                            "hours": 24}


def test_the_rolling_average_counts_calendar_days_not_rows():
    rows = daily(["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04", "2026-01-20"], [1, 2, 3, 6, 100])
    averages = rolling_average(rows)
    assert averages.iloc[3] == 3 and pd.isna(averages.iloc[4]) and pd.isna(averages.iloc[0])


def test_the_latest_peak_is_ranked_against_the_same_week_of_earlier_years():
    rows = daily(["2024-12-16", "2024-12-18", "2025-12-17", "2025-06-01", "2026-12-16"],
                 [90, 120, 80, 500, 100])
    rank = season_rank(rows)
    assert rank["highs"] == {2024: 120, 2025: 80} and (rank["rank"], rank["of"]) == (2, 3)


def test_renewable_share_ignores_negative_generation():
    mix = pd.DataFrame({"month": pd.Timestamp("2026-01-01"),
                        "fuel": ["Wind", "Solar", "Natural gas", "Battery storage"], "mwh": [20, 5, 75, -10]})
    assert renewable_share(mix).iloc[0] == 25


def test_the_takeaway_names_the_regions_where_a_forecast_does_not_win():
    summary = pd.DataFrame({"region_code": ["ERCO"] * 3 + ["CISO"] * 3,
                            "source": ["operator", "naive_48h", "naive_168h"] * 2,
                            "wape_pct": [1, 6, 8, 9, 7, 8]})
    names = {"ERCO": "Texas", "CISO": "California"}
    assert takeaway(summary, names) == ("The grid operator beats both simple baselines in 1 of 2 regions; "
                                        "not in California.")


def test_error_breakdowns_are_weighted_by_demand():
    days = pd.to_datetime(["2026-12-07", "2026-12-08", "2026-12-14"])
    accuracy = pd.DataFrame({"region_code": "PJM", "source": "operator", "local_date": days,
                             "abs_error_mwh": [10, 90, 30], "actual_mwh": [100, 900, 100]})
    monday = weekday_error(accuracy, "PJM", days[0]).query("weekday == 0")["wape_pct"].iloc[0]
    assert monday == 20
    rolled = rolling_error(accuracy, "PJM", days[1])
    assert list(rolled["wape_pct"].round(1)) == [10.0, 12.0]
    assert list(worst_days(accuracy, "PJM", "operator", days[0], 1)["local_date"]) == [days[2]]


def test_daily_health_marks_the_cut_off_and_running_days():
    hours = pd.date_range("2026-12-01 12:00", "2026-12-03 03:00", freq="h", tz="UTC")
    recent = pd.DataFrame({"region_code": "ERCO", "ts_utc": hours, "demand_mwh": 1.0, "quality_flag": "ok"})
    recent.loc[20, "quality_flag"] = "suspect"
    days = daily_health(recent, "ERCO", "UTC")
    assert list(days["hours"]) == [12, 24, 4]
    assert list(days["suspect"]) == [0, 1, 0] and list(days["partial"]) == [True, False, True]


def test_the_summary_and_small_formats():
    regions = [{"name": "Texas", "change": 2.0, "risk": "normal"},
               {"name": "New York", "change": -4.4, "risk": "near"}]
    said = daily_summary(regions, {"name": "PJM", "time": "17:00", "pct": 2.1})
    assert said[0] == "New York is furthest from normal, with a peak 4.4% below its 28-day average."
    assert said[1].startswith("New York is forecast close to") and "2.1% higher" in said[2]
    assert len(daily_summary([{"name": "Texas", "change": None, "risk": "normal"}], None)) == 1
    assert (signed_pct(4.94), signed_pct(-4.4)) == ("+4.9%", "−4.4%")
    now = pd.Timestamp("2026-12-21 17:00", tz="UTC")
    assert age(now - pd.Timedelta("2h30min"), now) == "2 h ago"
    assert age(now - pd.Timedelta("5min"), now) == "5 min ago"


def test_no_stylesheet_imports_in_the_middle_of_a_frame():
    # The parts are joined into one <style>, where an @import anywhere but first is silently ignored.
    sheets = list((Path(__file__).resolve().parents[1] / "app" / "web").glob("*.css"))
    assert sheets
    assert not [sheet.name for sheet in sheets if "@import" in sheet.read_text(encoding="utf-8")]

