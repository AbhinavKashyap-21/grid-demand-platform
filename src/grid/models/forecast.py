"""The saved model and the next-day forecast, without Spark or MLflow so both can be tested."""

from dataclasses import dataclass
from datetime import date

import pandas as pd

from grid.features.build import WEATHER, build_features, cutoff, target_hours
from grid.models.backtest import FIRST_TRAIN_HOUR, GAP, QUANTILES, backtest, fit, predict, widened, widening

# Everything the model reads. `scale_mwh` turns its relative prediction back into MWh.
INPUTS = (
    "region_code", "scale_mwh", "demand_lag_48h", "demand_lag_168h", "demand_lag_336h", "demand_mean_24h",
    "demand_mean_168h", *WEATHER, "heating_degrees", "cooling_degrees", "temperature_mean_24h",
    "local_hour", "weekday", "month", "is_holiday", "day_before_holiday", "day_after_holiday",
)
FRESHNESS = pd.Timedelta(hours=6)
HISTORY_DAYS = 60  # enough to fill the longest lag and the 28-day average


@dataclass
class Bundle:
    regions: list[str]
    models: list
    widen: dict[str, float]

    def predict(self, rows: pd.DataFrame) -> pd.DataFrame:
        rows = rows[list(INPUTS)]
        raw = predict(self.regions, self.models, rows)
        return widened(rows.join(raw), self.widen)[list(QUANTILES)]


def train(features: pd.DataFrame, as_of: pd.Timestamp, max_iter: int = 500, blocks: int = 3):
    """A model fitted on everything known, and how it did on the last `blocks` months it had not seen.

    The range correction comes from those unseen months. Returns the bundle and the unseen predictions.
    """
    end = as_of.floor("D") - GAP
    edges = [end - pd.Timedelta(days=30 * n) for n in range(blocks, -1, -1)]
    unseen = backtest(features, list(zip(edges[:-1], edges[1:], strict=True)), max_iter)
    known = features[(features["ts_utc"] >= FIRST_TRAIN_HOUR) & (features["ts_utc"] < as_of)]
    regions, models = fit(known[["ts_utc", "demand_mwh", *INPUTS]], max_iter)
    return Bundle(regions, models, widening(unseen).to_dict()), unseen


def beats_naive(table: pd.DataFrame) -> bool:
    """The first-release rule: every region beats the better of the two naive forecasts."""
    return bool((table["model"] < table[["naive_48h", "naive_168h"]].min(axis=1)).all())


def problems(history: pd.DataFrame, weather: pd.DataFrame, day: date, timezone: str,
             points: int) -> list[str]:
    """Why one region's forecast for `day` cannot be trusted. Empty when it can."""
    found = []
    demand = history.loc[history["demand_mwh"].notna() & (history["quality_flag"] != "suspect"), "ts_utc"]
    if demand.empty or demand.max() + pd.Timedelta(hours=1) < cutoff(day) - FRESHNESS:
        found.append("demand is more than 6 hours old at the cutoff")
    wanted = target_hours(day, timezone)
    complete = weather[(weather["points"] >= points)].dropna(subset=list(WEATHER))
    if not wanted.isin(complete["ts_utc"]).all():
        found.append("weather is missing for some target hours")
    return found


def forecast_day(bundle: Bundle, history: pd.DataFrame, weather: pd.DataFrame, day: date,
                 timezones: dict[str, str], holidays: set[date], points: dict[str, int]):
    """Forecast every region for local `day`. A region that fails a check gets the naive forecast.

    `history` holds demand and `weather` the weighted forecasts, both hourly in UTC. Returns the rows
    and the failed checks by region.
    """
    frames, failed = [], {}
    for code, zone in timezones.items():
        wanted = target_hours(day, zone)
        past = history[(history["region_code"] == code) & (history["ts_utc"] < wanted[0])
                       & (history["ts_utc"] >= wanted[0] - pd.Timedelta(days=HISTORY_DAYS))]
        sky = weather[weather["region_code"] == code]
        if reasons := problems(past, sky, day, zone, points[code]):
            failed[code] = reasons
        hours = pd.date_range(wanted[0] - pd.Timedelta(days=HISTORY_DAYS), wanted[-1], freq="h")
        frame = pd.DataFrame({"ts_utc": hours, "region_code": code})
        frame = frame.merge(past[["ts_utc", "demand_mwh", "quality_flag"]], on="ts_utc", how="left")
        frame = frame.merge(sky[["ts_utc", *WEATHER]], on="ts_utc", how="left")
        frames.append(frame)
    features = build_features(pd.concat(frames, ignore_index=True), timezones, holidays)

    out = []
    for code, zone in timezones.items():
        rows = features[(features["region_code"] == code)
                        & features["ts_utc"].isin(target_hours(day, zone))]
        result = rows[["region_code", "ts_utc", "local_date", "local_hour"]].copy()
        if code in failed or not (rows["scale_mwh"] > 0).all():
            failed.setdefault(code, ["not enough recent demand"])
            result["p10_mwh"] = float("nan")
            result["p50_mwh"] = rows["demand_lag_48h"].fillna(rows["demand_lag_168h"])
            result["p90_mwh"] = float("nan")
            result["method"] = "naive fallback"
        else:
            predicted = bundle.predict(rows)
            for name in QUANTILES:
                result[f"{name}_mwh"] = predicted[name]
            result["method"] = "model"
        result["issued_at"] = cutoff(day)
        out.append(result)
    return pd.concat(out, ignore_index=True), failed
