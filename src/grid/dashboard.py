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
