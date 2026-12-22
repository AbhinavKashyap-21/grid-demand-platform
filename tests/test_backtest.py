import numpy as np
import pandas as pd
import pytest

from grid.models.backtest import GAP, backtest, calibrate, month_folds, scores


def features():
    hours = pd.date_range("2025-09-01", "2025-12-01", freq="h", tz="UTC", inclusive="left")
    noise = np.random.default_rng(0).normal(0, 0.02, len(hours))
    demand = 1000 * (1 + 0.2 * np.sin(2 * np.pi * hours.hour / 24) + noise)
    return pd.DataFrame({
        "region_code": "ERCO", "ts_utc": hours, "local_hour": hours.hour, "scale_mwh": 1000.0,
        "demand_mwh": demand, "operator_forecast_mwh": demand * 1.01,
        "demand_lag_48h": np.roll(demand, 48), "demand_lag_168h": np.roll(demand, 168),
    })


def test_folds_are_whole_months_in_order():
    folds = month_folds("2026-11")
    assert len(folds) == 12
    assert folds[0][0] == pd.Timestamp("2025-12-01", tz="UTC")
    assert folds[-1][1] == pd.Timestamp("2026-12-01", tz="UTC")


def test_model_never_trains_within_the_gap_and_quantiles_do_not_cross():
    frame = features()
    [fold] = month_folds("2025-11", 1)
    clean = backtest(frame, [fold], max_iter=20)
    poisoned = frame.copy()
    poisoned.loc[poisoned["ts_utc"] >= fold[0] - GAP, "demand_mwh"] *= 100
    dirty = backtest(poisoned, [fold], max_iter=20)
    pd.testing.assert_frame_equal(clean[["p10", "p50", "p90"]], dirty[["p10", "p50", "p90"]])
    assert ((clean["p10"] <= clean["p50"]) & (clean["p50"] <= clean["p90"])).all()
    assert scores(clean).loc["ERCO", "operator"] == pytest.approx(1.0)


def test_calibration_widens_a_narrow_range_using_only_earlier_hours():
    hours = pd.date_range("2025-09-01", "2025-12-01", freq="h", tz="UTC", inclusive="left")
    demand = 1000 + np.random.default_rng(0).normal(0, 50, len(hours))
    narrow = pd.DataFrame({"region_code": "ERCO", "ts_utc": hours, "scale_mwh": 1000.0,
                           "demand_mwh": demand, "p10": 990.0, "p50": 1000.0, "p90": 1010.0})
    [fold] = month_folds("2025-11", 1)
    result = calibrate(narrow, [fold])
    assert 0.75 < result["demand_mwh"].between(result["p10"], result["p90"]).mean() < 0.85

    poisoned = narrow.copy()
    poisoned.loc[poisoned["ts_utc"] >= fold[0] - GAP, "demand_mwh"] = 9e9
    pd.testing.assert_frame_equal(result[["p10", "p90"]], calibrate(poisoned, [fold])[["p10", "p90"]])
