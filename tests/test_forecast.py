from datetime import date

import numpy as np
import pandas as pd
import pytest

from grid.features.build import WEATHER, build_features, cutoff, target_hours
from grid.models.forecast import forecast_day, train

ZONES = {"ERCO": "America/Chicago", "CISO": "America/Los_Angeles"}
POINTS = {"ERCO": 2, "CISO": 2}
DAY = date(2026, 6, 10)


def data():
    hours = pd.date_range("2026-01-01", "2026-06-12", freq="h", tz="UTC")
    history, weather = [], []
    for number, code in enumerate(ZONES):
        rng = np.random.default_rng(number)
        demand = 40000 + 3000 * np.sin(2 * np.pi * hours.hour / 24) + 500 * rng.normal(size=len(hours))
        past = pd.DataFrame({"region_code": code, "ts_utc": hours, "demand_mwh": demand})
        past["quality_flag"] = "ok"
        history.append(past[past["ts_utc"] < cutoff(DAY) - pd.Timedelta("2h")])
        sky = pd.DataFrame({"region_code": code, "ts_utc": hours, "points": 2})
        for name in WEATHER:
            sky[name] = 20 + 5 * rng.normal(size=len(hours))
        weather.append(sky)
    return pd.concat(history, ignore_index=True), pd.concat(weather, ignore_index=True)


@pytest.fixture(scope="module")
def bundle():
    history, weather = data()
    features = build_features(history.merge(weather, on=["region_code", "ts_utc"]), ZONES, set())
    return train(features, cutoff(DAY), max_iter=5)[0]


def run(bundle, history, weather):
    return forecast_day(bundle, history, weather, DAY, ZONES, set(), POINTS)


def test_every_target_hour_gets_an_ordered_range(bundle):
    rows, failed = run(bundle, *data())
    assert failed == {}
    for code, zone in ZONES.items():
        part = rows[rows["region_code"] == code]
        assert list(part["ts_utc"]) == list(target_hours(DAY, zone))
        assert (part["p10_mwh"] <= part["p50_mwh"]).all() and (part["p50_mwh"] <= part["p90_mwh"]).all()
    assert set(rows["method"]) == {"model"} and set(rows["issued_at"]) == {cutoff(DAY)}


def test_old_demand_or_missing_weather_falls_back_for_that_region_only(bundle):
    history, weather = data()
    stale = (history["region_code"] == "ERCO") & (history["ts_utc"] > cutoff(DAY) - pd.Timedelta("20h"))
    rows, failed = run(bundle, history[~stale], weather)
    assert list(failed) == ["ERCO"]
    assert set(rows.loc[rows["region_code"] == "ERCO", "method"]) == {"naive fallback"}
    assert rows.loc[rows["region_code"] == "ERCO", "p50_mwh"].notna().all()
    assert set(rows.loc[rows["region_code"] == "CISO", "method"]) == {"model"}

    weather.loc[weather["region_code"] == "CISO", "points"] = 1  # a city has stopped reporting
    assert "CISO" in run(bundle, history, weather)[1]
