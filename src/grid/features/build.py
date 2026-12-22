"""Features for the next local day, using only what is known at 13:00 UTC the day before.

Every demand input is at least 48 hours older than the hour it predicts, and every weather input is a
forecast issued 48 hours ahead, so training and daily scoring see the same thing.
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

LAGS = (48, 168, 336)
WEATHER = ("temperature_c", "relative_humidity_pct", "wind_speed_kmh", "solar_radiation_wm2")
COMFORT_C = 18.0


def cutoff(target_day: date) -> pd.Timestamp:
    noon = datetime(target_day.year, target_day.month, target_day.day, 13)
    return pd.Timestamp(noon, tz="UTC") - timedelta(days=1)


def target_hours(target_day: date, timezone: str) -> pd.DatetimeIndex:
    """UTC hours of one local day: 24, or 23 or 25 when the clocks change."""
    zone = ZoneInfo(timezone)
    start = pd.Timestamp(target_day, tz=zone)
    end = pd.Timestamp(target_day + timedelta(1), tz=zone)
    return pd.date_range(start.tz_convert("UTC"), end.tz_convert("UTC"), freq="h", inclusive="left")


def build_features(history: pd.DataFrame, timezones: dict[str, str], holidays: set[date]) -> pd.DataFrame:
    """One row per region and hour in `history` (UTC `ts_utc`, hour-beginning).

    To score a future day, include its hours with the weather filled in and demand empty.
    """
    return pd.concat(
        [_region(rows, code, timezones[code], holidays) for code, rows in history.groupby("region_code")],
        ignore_index=True,
    )


def _region(rows: pd.DataFrame, code: str, timezone: str, holidays: set[date]) -> pd.DataFrame:
    rows = rows.set_index("ts_utc").sort_index()
    # A complete hourly grid, so that shifting by N rows means shifting by N hours.
    grid = pd.date_range(rows.index[0], rows.index[-1], freq="h")
    present = grid.isin(rows.index)
    rows = rows.reindex(grid)
    demand = rows["demand_mwh"].where(rows["quality_flag"] != "suspect").astype(float)

    out = pd.DataFrame(index=grid)
    for lag in LAGS:
        out[f"demand_lag_{lag}h"] = demand.shift(lag)
    known = demand.shift(48)
    out["demand_mean_24h"] = known.rolling(24, min_periods=18).mean()
    out["demand_mean_168h"] = known.rolling(168, min_periods=126).mean()
    out["scale_mwh"] = known.rolling(672, min_periods=336).mean()

    for name in WEATHER:
        out[name] = rows[name].astype(float)
    out["heating_degrees"] = np.maximum(COMFORT_C - out["temperature_c"], 0)
    out["cooling_degrees"] = np.maximum(out["temperature_c"] - COMFORT_C, 0)
    out["temperature_mean_24h"] = out["temperature_c"].rolling(24, min_periods=18).mean()

    local = grid.tz_convert(timezone)
    days = local.date
    out["local_date"] = days
    out["local_hour"] = local.hour
    out["weekday"] = local.weekday
    out["month"] = local.month
    out["is_holiday"] = [d in holidays for d in days]
    out["day_before_holiday"] = [d + timedelta(1) in holidays for d in days]
    out["day_after_holiday"] = [d - timedelta(1) in holidays for d in days]

    out["demand_mwh"] = demand
    out.insert(0, "region_code", code)
    out.insert(1, "ts_utc", grid)
    return out[present]
