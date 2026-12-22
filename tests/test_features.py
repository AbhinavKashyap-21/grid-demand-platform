from datetime import date

import numpy as np
import pandas as pd
import pytest

from grid.features.build import WEATHER, build_features, cutoff, target_hours

ZONES = {"ERCO": "America/Chicago", "CISO": "America/Los_Angeles"}
DAY = date(2026, 3, 20)


def history():
    hours = pd.date_range("2026-01-01", "2026-03-23", freq="h", tz="UTC")
    frames = []
    for number, code in enumerate(ZONES):
        noise = np.random.default_rng(number).normal(size=len(hours))
        frame = pd.DataFrame({"region_code": code, "ts_utc": hours, "quality_flag": "ok"})
        frame["demand_mwh"] = 40000 + 1000 * noise
        for name in WEATHER:
            frame[name] = 20 + 5 * noise
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


def target_rows(frame, code):
    built = build_features(frame, ZONES, {date(2026, 3, 19)})
    wanted = (built["region_code"] == code) & built["ts_utc"].isin(target_hours(DAY, ZONES[code]))
    return built[wanted].drop(columns="demand_mwh").reset_index(drop=True)


@pytest.mark.parametrize("code", list(ZONES))
def test_nothing_after_the_cutoff_changes_the_features(code):
    clean, dirty = history(), history()
    # Demand not yet published at the cutoff, and weather forecasts not yet issued.
    late_demand = dirty["ts_utc"] >= cutoff(DAY) - pd.Timedelta("4h")
    late_weather = dirty["ts_utc"] > cutoff(DAY) + pd.Timedelta("48h")
    dirty.loc[late_demand, "demand_mwh"] = 9e9
    dirty.loc[late_demand, "quality_flag"] = "suspect"
    dirty.loc[late_weather, list(WEATHER)] = -999.0

    pd.testing.assert_frame_equal(target_rows(clean, code), target_rows(dirty, code))
    assert target_rows(clean, code)["demand_lag_48h"].notna().all()


def test_lags_are_in_hours_even_with_gaps_and_suspect_values_are_ignored():
    frame = history().query("region_code == 'ERCO'")
    at = pd.Timestamp("2026-03-01 12:00", tz="UTC")
    frame = frame[frame["ts_utc"] != at - pd.Timedelta("10h")].copy()
    frame.loc[frame["ts_utc"] == at - pd.Timedelta("168h"), "quality_flag"] = "suspect"
    row = build_features(frame, ZONES, set()).set_index("ts_utc").loc[at]
    value = frame.set_index("ts_utc")["demand_mwh"]
    assert row["demand_lag_48h"] == value[at - pd.Timedelta("48h")]
    assert np.isnan(row["demand_lag_168h"])


def test_calendar_and_clock_changes():
    assert len(target_hours(date(2026, 3, 8), "America/Chicago")) == 23
    assert len(target_hours(date(2026, 11, 1), "America/Chicago")) == 25
    assert cutoff(DAY) == pd.Timestamp("2026-03-19 13:00", tz="UTC")
    rows = target_rows(history(), "ERCO")
    assert rows["day_after_holiday"].all() and not rows["is_holiday"].any()
