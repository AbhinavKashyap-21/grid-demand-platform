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


# The calculations behind the newer features. Those above are unchanged.

NEAR_RECORD_PCT = 3.0  # a forecast peak this close to the 12-month high earns the "Near record" badge
COMPLETE_HOURS = 23  # a day needs this many hours of demand to be compared with others
RENEWABLE = ("Wind", "Solar", "Hydro")
RISK_LABELS = {"near": "Near record", "upper": "Upper range above last year's high"}


def signed_pct(value: float) -> str:
    """A percentage with its sign, using a true minus."""
    return f"{'+' if value >= 0 else '−'}{abs(value):.1f}%"


def age(then: pd.Timestamp, now: pd.Timestamp) -> str:
    minutes = max(int((now - then).total_seconds() // 60), 0)
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 48 * 60:
        return f"{minutes // 60} h ago"
    return f"{minutes // (24 * 60)} days ago"


def peak_risk(table: pd.DataFrame, daily: pd.DataFrame) -> dict[str, dict]:
    """For each row of `overview`, how its forecast peak compares with the highest peaks seen."""
    out = {}
    for row in table.itertuples():
        past = daily[(daily["region_code"] == row.region_code) & (daily["hours"] >= COMPLETE_HOURS)
                     & (daily["local_date"] < row.day)]
        year = past[past["local_date"] >= row.day - pd.Timedelta(days=365)]
        if year.empty:
            out[row.region_code] = {"level": "unknown"}
            continue
        high = float(year["peak_mwh"].max())
        if row.peak_mwh >= high * (1 - NEAR_RECORD_PCT / 100):
            level = "near"
        elif pd.notna(row.high_mwh) and row.high_mwh > high:
            level = "upper"
        else:
            level = "normal"
        out[row.region_code] = {"level": level, "year_high": high, "all_time": float(past["peak_mwh"].max()),
                                "below_pct": 100 * (1 - row.peak_mwh / high)}
    return out


def biggest_gap(model: list, operator: list) -> tuple[int, float] | None:
    """Where this model and the grid operator differ most, as (position, percent of the operator's)."""
    both = [(i, 100 * (m - o) / o) for i, (m, o) in enumerate(zip(model, operator, strict=True))
            if m is not None and o]
    return max(both, key=lambda pair: abs(pair[1])) if both else None


def comparisons(recent: pd.DataFrame, region: str, zone: str, day: pd.Timestamp,
                hours: pd.Series) -> list[dict]:
    """Earlier actual demand laid over the forecast day, matched by local clock hour.

    `hours` are the forecast day's UTC hours. A comparison whose day is not fully loaded has no values.
    """
    rows = recent[(recent["region_code"] == region) & recent["demand_mwh"].notna()]
    local = rows["ts_utc"].dt.tz_convert(zone)
    seen = pd.DataFrame({"date": local.dt.date, "hour": local.dt.hour, "demand": rows["demand_mwh"]})
    counts = seen.groupby("date").size()
    full = sorted(d for d in counts[counts >= COMPLETE_HOURS].index if d < day.date())
    wanted = hours.dt.tz_convert(zone).dt.hour
    out = []
    for key, label, ref in (
        ("yesterday", "Yesterday", full[-1] if full else None),
        ("week", "Same weekday last week", (day - pd.Timedelta(days=7)).date()),
        ("year", "Same date last year", (day - pd.DateOffset(years=1)).date()),
    ):
        values = None
        if ref in full:
            by_hour = seen[seen["date"] == ref].groupby("hour")["demand"].mean()
            values = _whole(wanted.map(by_hour))
        out.append({"key": key, "label": label, "day": ref, "values": values})
    return out


def replay_days(forecast: pd.DataFrame, recent: pd.DataFrame, region: str) -> list[pd.Timestamp]:
    """Days with a stored forecast and actual demand for every one of its hours, newest first."""
    ours = forecast[forecast["region_code"] == region]
    known = recent.loc[(recent["region_code"] == region) & recent["demand_mwh"].notna(), "ts_utc"]
    return sorted((day for day, rows in ours.groupby("local_date") if rows["ts_utc"].isin(known).all()),
                  reverse=True)


def day_error(forecast: pd.DataFrame, recent: pd.DataFrame, region: str, day: pd.Timestamp) -> dict:
    ours = forecast[(forecast["region_code"] == region) & (forecast["local_date"] == day)]
    seen = recent.loc[recent["region_code"] == region, ["ts_utc", "demand_mwh"]]
    rows = ours.merge(seen, on="ts_utc").dropna(subset=["demand_mwh", "p50_mwh"])
    ranged = rows.dropna(subset=["p10_mwh", "p90_mwh"])
    inside = ranged["demand_mwh"].between(ranged["p10_mwh"], ranged["p90_mwh"]).sum()
    return {"wape_pct": 100 * (rows["p50_mwh"] - rows["demand_mwh"]).abs().sum() / rows["demand_mwh"].sum(),
            "inside": int(inside), "ranged": len(ranged), "hours": len(rows)}


def rolling_average(daily: pd.DataFrame, days: int = 7) -> pd.Series:
    """The average daily peak over the last `days` calendar days, for one region's sorted days."""
    peaks = daily.set_index("local_date")["peak_mwh"]
    return peaks.rolling(f"{days}D", min_periods=(days + 1) // 2).mean()


def season_rank(daily: pd.DataFrame) -> dict | None:
    """Where one region's latest daily peak stands against the same calendar week of earlier years."""
    rows = daily[daily["hours"] >= COMPLETE_HOURS].sort_values("local_date")
    if rows.empty:
        return None
    iso = rows["local_date"].dt.isocalendar()
    latest = rows.iloc[-1]
    year, week = int(iso["year"].iloc[-1]), int(iso["week"].iloc[-1])
    earlier = rows[(iso["week"] == week) & (iso["year"] < year)]
    highs = earlier.groupby(iso.loc[earlier.index, "year"])["peak_mwh"].max()
    if highs.empty:
        return None
    return {"day": latest["local_date"], "peak": float(latest["peak_mwh"]), "week": week, "year": year,
            "highs": {int(y): float(v) for y, v in highs.items()},
            "rank": 1 + int((highs > latest["peak_mwh"]).sum()), "of": len(highs) + 1}


def renewable_share(mix: pd.DataFrame) -> pd.Series:
    """Wind, solar and hydro as a percentage of all positive generation, per month of `generation_mix`."""
    made = mix.assign(mwh=mix["mwh"].clip(lower=0))
    total = made.groupby("month")["mwh"].sum()
    green = made[made["fuel"].isin(RENEWABLE)].groupby("month")["mwh"].sum()
    return 100 * green.reindex(total.index, fill_value=0) / total


def takeaway(summary: pd.DataFrame, names: dict[str, str]) -> str:
    """One sentence on who beats the two simple copies of earlier demand."""
    wide = summary.pivot(index="region_code", columns="source", values="wape_pct")
    sentences = []
    for source, label in (("operator", "The grid operator"), ("model", "This model")):
        if source not in wide or not {"naive_48h", "naive_168h"} <= set(wide):
            continue
        rows = wide.dropna(subset=[source, "naive_48h", "naive_168h"])
        if rows.empty:
            continue
        wins = rows[source] < rows[["naive_48h", "naive_168h"]].min(axis=1)
        lost = [names[code] for code in names if code in wins.index and not wins[code]]
        if not lost:
            sentences.append(f"{label} beats both simple baselines in every region.")
        else:
            sentences.append(f"{label} beats both simple baselines in {int(wins.sum())} of {len(wins)} "
                             f"regions; not in {', '.join(lost)}.")
    return " ".join(sentences)


def _wape(rows: pd.DataFrame, by: list) -> pd.DataFrame:
    grouped = rows.groupby(by, as_index=False)[["abs_error_mwh", "actual_mwh"]].sum()
    grouped["wape_pct"] = 100 * grouped["abs_error_mwh"] / grouped["actual_mwh"]
    return grouped


def weekday_error(accuracy: pd.DataFrame, region: str, since: pd.Timestamp) -> pd.DataFrame:
    rows = accuracy[(accuracy["region_code"] == region) & (accuracy["local_date"] >= since)]
    return _wape(rows.assign(weekday=rows["local_date"].dt.weekday), ["source", "weekday"])


def rolling_error(accuracy: pd.DataFrame, region: str, since: pd.Timestamp, days: int = 7) -> pd.DataFrame:
    """WAPE over the `days` calendar days ending on each date, per source."""
    rows = accuracy[(accuracy["region_code"] == region)
                    & (accuracy["local_date"] >= since - pd.Timedelta(days=days - 1))]
    out = []
    for source, part in rows.groupby("source"):
        sums = (part.set_index("local_date").sort_index()[["abs_error_mwh", "actual_mwh"]]
                .rolling(f"{days}D").sum())
        sums = sums[sums.index >= since]
        out.append(pd.DataFrame({"source": source, "local_date": sums.index,
                                 "wape_pct": 100 * sums["abs_error_mwh"] / sums["actual_mwh"]}))
    columns = ["source", "local_date", "wape_pct"]
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=columns)


def worst_days(accuracy: pd.DataFrame, region: str, source: str, since: pd.Timestamp,
               count: int = 5) -> pd.DataFrame:
    rows = accuracy[(accuracy["region_code"] == region) & (accuracy["source"] == source)
                    & (accuracy["local_date"] >= since)]
    rows = rows.assign(wape_pct=100 * rows["abs_error_mwh"] / rows["actual_mwh"])
    return rows.nlargest(count, "wape_pct")


def daily_health(recent: pd.DataFrame, region: str, zone: str) -> pd.DataFrame:
    """Hours with demand and hours marked suspect, per local day of the loaded window.

    The first day is cut off by the window and the last is still running; both are marked partial.
    """
    rows = recent[(recent["region_code"] == region) & recent["demand_mwh"].notna()]
    if rows.empty:
        return pd.DataFrame(columns=["date", "hours", "suspect", "partial"])
    dates = rows["ts_utc"].dt.tz_convert(zone).dt.date
    seen = pd.DataFrame({"date": dates, "suspect": rows["quality_flag"] == "suspect"})
    days = seen.groupby("date").agg(hours=("suspect", "size"), suspect=("suspect", "sum"))
    every = [d.date() for d in pd.date_range(dates.min(), dates.max(), freq="D")]
    days = days.reindex(every, fill_value=0).rename_axis("date").reset_index()
    days["partial"] = False
    days.loc[[0, len(days) - 1], "partial"] = True
    return days


def daily_summary(regions: list[dict], gap: dict | None) -> list[str]:
    """Two or three plain sentences about tomorrow, written from the figures alone.

    Each region has `name`, `change` (percent, or None) and `risk`. `gap` is the largest difference
    between this model and a grid operator, with `name`, `time` and `pct`.
    """
    sentences = []
    known = [r for r in regions if r["change"] is not None]
    if known:
        far = max(known, key=lambda r: abs(r["change"]))
        side = "above" if far["change"] >= 0 else "below"
        sentences.append(f"{far['name']} is furthest from normal, with a peak {abs(far['change']):.1f}% "
                         f"{side} its 28-day average.")
    flagged = [r["name"] for r in regions if r["risk"] in RISK_LABELS]
    if flagged:
        verb = "is" if len(flagged) == 1 else "are"
        sentences.append(f"{', '.join(flagged)} {verb} forecast close to or above the highest peak of the "
                         "past year.")
    else:
        sentences.append("No region is forecast near its highest peak of the past year.")
    if gap:
        side = "higher" if gap["pct"] >= 0 else "lower"
        sentences.append(f"The biggest disagreement with a grid operator is {gap['name']} at {gap['time']}, "
                         f"where this model is {abs(gap['pct']):.1f}% {side}.")
    return sentences
