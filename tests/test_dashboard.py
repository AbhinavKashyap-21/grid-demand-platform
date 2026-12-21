import pandas as pd

from grid.dashboard import (
    accuracy_summary,
    day_curves,
    forecast_window,
    generation_mix,
    overview,
    stale_regions,
)


def test_overview_takes_the_peak_of_the_newest_day_and_compares_it_with_complete_days():
    hours = pd.date_range("2026-12-22 06:00", periods=3, freq="h", tz="UTC")
    forecast = pd.DataFrame({"region_code": "ERCO", "ts_utc": hours, "p50_mwh": [100, 120, 110]})
    forecast["local_date"] = pd.Timestamp("2026-12-22")
    forecast["p10_mwh"], forecast["p90_mwh"] = forecast["p50_mwh"] - 10, forecast["p50_mwh"] + 10
    forecast["method"], forecast["issued_at"] = "model", pd.Timestamp("2026-12-21 13:00", tz="UTC")
    daily = pd.DataFrame({"region_code": "ERCO", "local_date": pd.to_datetime(["2026-12-20", "2026-12-21"]),
                          "hours": [24, 5], "peak_mwh": [100, 999]})
    row = overview(forecast, daily, {"ERCO": "America/Chicago", "PJM": "America/New_York"}).iloc[0]
    assert (row["peak_mwh"], row["usual_peak_mwh"], round(row["change_pct"])) == (120, 100, 20)
    assert row["peak_time"].hour == 1


def test_error_is_weighted_by_demand_and_rare_fuels_become_other():
    days = pd.to_datetime(["2026-12-01", "2026-12-02"])
    accuracy = pd.DataFrame({"region_code": "PJM", "source": "model", "local_date": days,
                             "abs_error_mwh": [10, 30], "actual_mwh": [100, 900]})
    assert accuracy_summary(accuracy, days[0])["wape_pct"].iloc[0] == 4.0
    monthly = pd.DataFrame({"region_code": "PJM", "month": days[0], "fuel_code": ["OIL", "UES", "NG"],
                            "mwh": [1, 2, 3]})
    mix = generation_mix(monthly, "PJM", days[0])
    assert dict(mix[["fuel", "mwh"]].values) == {"Natural gas": 3, "Other": 3}


def test_a_region_with_old_or_no_demand_is_stale():
    now = pd.Timestamp("2026-12-22 12:00", tz="UTC")
    recent = pd.DataFrame({"region_code": ["ERCO", "PJM"], "demand_mwh": [1.0, 1.0],
                           "ts_utc": [now - pd.Timedelta("3h"), now - pd.Timedelta("40h")]})
    assert stale_regions(recent, ["ERCO", "PJM", "NYIS"], now) == ["PJM", "NYIS"]


def one_day():
    hours = pd.date_range("2026-12-22 06:00", periods=3, freq="h", tz="UTC")
    forecast = pd.DataFrame({"region_code": "ERCO", "ts_utc": hours, "p50_mwh": [100.0, 120.4, 110.0]})
    forecast["local_date"] = pd.Timestamp("2026-12-22")
    forecast["p10_mwh"], forecast["p90_mwh"] = float("nan"), float("nan")
    forecast["method"], forecast["issued_at"] = "naive fallback", pd.Timestamp("2026-12-21 13:00", tz="UTC")
    return hours, forecast


def test_the_curve_for_a_day_carries_its_weather_and_leaves_gaps_empty():
    hours, forecast = one_day()
    daily = pd.DataFrame({"region_code": ["PJM"], "local_date": [pd.Timestamp("2026-12-21")],
                          "hours": [24], "peak_mwh": [1]})
    weather = pd.DataFrame({"region_code": "ERCO", "ts_utc": hours[:2], "temperature_c": [3.6, 8.2],
                            "solar_radiation_wm2": [0.0, 40.0]})
    zones = {"ERCO": "America/Chicago"}
    curve = day_curves(overview(forecast, daily, zones), forecast, weather, zones)[0]
    assert (curve["hours"], curve["tz"], curve["peak_index"], curve["peak"]) == ([0, 1, 2], "CST", 1, 120)
    assert curve["sun"] == [0, 40, None] and (curve["temp_low"], curve["temp_high"]) == (4, 8)
    assert curve["p10"] == [None] * 3 and curve["low"] is None and curve["change"] is None


def test_the_forecast_window_is_one_hourly_axis_ending_with_the_forecast_day():
    hours, forecast = one_day()
    recent = pd.DataFrame({"region_code": "ERCO", "ts_utc": [hours[0] - pd.Timedelta("2h")],
                           "demand_mwh": [90.0], "operator_forecast_mwh": [95.0]})
    window = forecast_window(forecast, recent, "ERCO", pd.Timestamp("2026-12-22"), "America/Chicago", 1)
    assert window["forecast_from"] == 24 and len(window["labels"]) == 27
    assert window["actual"][22] == 90 and window["actual"][23] is None
    assert window["p50"][:24] == [None] * 24 and window["p50"][24:] == [100, 120, 110]
    assert [i for i, _ in window["days"]] == [0, 24]
