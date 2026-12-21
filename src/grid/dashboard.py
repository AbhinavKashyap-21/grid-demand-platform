"""The numbers the dashboard shows, kept apart from the pages so they can be tested."""

import pandas as pd

STALE_AFTER = pd.Timedelta(hours=24)
FUEL_GROUPS = {"NG": "Natural gas", "COL": "Coal", "NUC": "Nuclear", "WND": "Wind", "SUN": "Solar",
               "WAT": "Hydro", "BAT": "Battery storage"}
SOURCE_NAMES = {"model": "This model", "operator": "Grid operator",
                "naive_48h": "Same hour 2 days before", "naive_168h": "Same hour 1 week before"}


def newest_demand(recent: pd.DataFrame) -> pd.Series:
    """Per region, the end of the newest hour that has demand."""
    rows = recent.dropna(subset=["demand_mwh"])
    return rows.groupby("region_code")["ts_utc"].max() + pd.Timedelta(hours=1)


def stale_regions(recent: pd.DataFrame, regions: list[str], now: pd.Timestamp) -> list[str]:
    newest = newest_demand(recent)
    return [code for code in regions if code not in newest or now - newest[code] > STALE_AFTER]


def overview(forecast: pd.DataFrame, daily: pd.DataFrame, zones: dict[str, str]) -> pd.DataFrame:
    """Per region, the newest forecast day: its peak, when, and the change from recent daily peaks."""
    out = []
    for code, zone in zones.items():
        rows = forecast[forecast["region_code"] == code]
        if rows.empty:
            continue
        day = rows["local_date"].max()
        rows = rows[rows["local_date"] == day]
        peak = rows.loc[rows["p50_mwh"].idxmax()]
        past = daily[(daily["region_code"] == code) & (daily["hours"] >= 23) & (daily["local_date"] < day)
                     & (daily["local_date"] >= day - pd.Timedelta(days=29))]
        usual = past["peak_mwh"].mean()
        out.append({"region_code": code, "day": day, "peak_mwh": peak["p50_mwh"],
                    "low_mwh": peak["p10_mwh"], "high_mwh": peak["p90_mwh"],
                    "peak_time": peak["ts_utc"].tz_convert(zone), "usual_peak_mwh": usual,
                    "change_pct": 100 * (peak["p50_mwh"] / usual - 1), "method": peak["method"],
                    "issued_at": peak["issued_at"]})
    return pd.DataFrame(out)


def accuracy_summary(accuracy: pd.DataFrame, since: pd.Timestamp) -> pd.DataFrame:
    """WAPE % per region and source over the days from `since`, with the days counted."""
    rows = accuracy[accuracy["local_date"] >= since]
    grouped = rows.groupby(["region_code", "source"], as_index=False).agg(
        abs_error_mwh=("abs_error_mwh", "sum"), actual_mwh=("actual_mwh", "sum"),
        days=("local_date", "nunique"),
    )
    grouped["wape_pct"] = 100 * grouped["abs_error_mwh"] / grouped["actual_mwh"]
    return grouped


def generation_mix(monthly: pd.DataFrame, region: str, since: pd.Timestamp) -> pd.DataFrame:
    """Monthly MWh per fuel group for one region; rare fuels are folded into Other."""
    rows = monthly[(monthly["region_code"] == region) & (monthly["month"] >= since)]
    rows = rows.assign(fuel=rows["fuel_code"].map(FUEL_GROUPS).fillna("Other"))
    return rows.groupby(["month", "fuel"], as_index=False)["mwh"].sum()


def _whole(values: pd.Series) -> list[int | None]:
    """Rounded numbers ready for JSON, with None where there is no value."""
    return [None if pd.isna(v) else round(float(v)) for v in values]


def day_curves(table: pd.DataFrame, forecast: pd.DataFrame, weather: pd.DataFrame,
               zones: dict[str, str]) -> list[dict]:
    """For each row of `overview`, that day hour by hour with its weather, ready to draw."""
    out = []
    for row in table.itertuples():
        zone = zones[row.region_code]
        hours = forecast[(forecast["region_code"] == row.region_code) & (forecast["local_date"] == row.day)]
        sky = weather[weather["region_code"] == row.region_code]
        hours = hours.merge(sky[["ts_utc", "temperature_c", "solar_radiation_wm2"]], on="ts_utc", how="left")
        hours = hours.sort_values("ts_utc").reset_index(drop=True)
        local = hours["ts_utc"].dt.tz_convert(zone)
        temperature = hours["temperature_c"].dropna()
        out.append({
            "code": row.region_code,
            "hours": [int(h) for h in local.dt.hour],
            "tz": row.peak_time.strftime("%Z"),
            "p10": _whole(hours["p10_mwh"]), "p50": _whole(hours["p50_mwh"]), "p90": _whole(hours["p90_mwh"]),
            "sun": _whole(hours["solar_radiation_wm2"]),
            "temp_low": None if temperature.empty else round(float(temperature.min())),
            "temp_high": None if temperature.empty else round(float(temperature.max())),
            "peak_index": int(hours["p50_mwh"].idxmax()),
            "peak": round(float(row.peak_mwh)),
            "peak_time": row.peak_time.strftime("%H:%M"),
            "low": None if pd.isna(row.low_mwh) else round(float(row.low_mwh)),
            "high": None if pd.isna(row.high_mwh) else round(float(row.high_mwh)),
            "change": None if pd.isna(row.change_pct) else round(float(row.change_pct), 1),
            "method": row.method,
            "issued": row.issued_at.strftime("%d %b %H:%M UTC"),
        })
    return out


def forecast_window(forecast: pd.DataFrame, recent: pd.DataFrame, region: str, day: pd.Timestamp, zone: str,
                    days_before: int = 4) -> dict:
    """One continuous hourly axis: the days before, then the forecast day, with gaps left as None."""
    ours = forecast[(forecast["region_code"] == region) & (forecast["local_date"] == day)]
    start = ours["ts_utc"].min()
    hours = pd.date_range(start - pd.Timedelta(days=days_before), ours["ts_utc"].max(), freq="h")
    frame = pd.DataFrame({"ts_utc": hours.as_unit(ours["ts_utc"].dt.unit)})
    seen = recent.loc[recent["region_code"] == region, ["ts_utc", "demand_mwh", "operator_forecast_mwh"]]
    frame = frame.merge(seen, on="ts_utc", how="left")
    frame = frame.merge(ours[["ts_utc", "p10_mwh", "p50_mwh", "p90_mwh"]], on="ts_utc", how="left")
    local = frame["ts_utc"].dt.tz_convert(zone)
    return {
        "labels": list(local.dt.strftime("%a %d %b, %H:00")),
        "days": [[i, f"{t:%a %d}"] for i, t in enumerate(local) if t.hour == 0],
        "forecast_from": int((frame["ts_utc"] < start).sum()),
        "actual": _whole(frame["demand_mwh"]), "operator": _whole(frame["operator_forecast_mwh"]),
        "p10": _whole(frame["p10_mwh"]), "p50": _whole(frame["p50_mwh"]), "p90": _whole(frame["p90_mwh"]),
    }
