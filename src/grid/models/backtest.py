"""Monthly backtest of the next-day demand model: train on the past, leave a 48-hour gap, test one month.

The model predicts demand divided by the region's recent average (`scale_mwh`), so one model can learn
from regions of very different size.
"""

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

QUANTILES = {"p10": 0.1, "p50": 0.5, "p90": 0.9}
NOT_FEATURES = ("ts_utc", "local_date", "scale_mwh", "demand_mwh", "operator_forecast_mwh")
SOURCES = {"model": "p50", "naive_48h": "demand_lag_48h", "naive_168h": "demand_lag_168h",
           "operator": "operator_forecast_mwh"}
FIRST_TRAIN_HOUR = pd.Timestamp("2024-01-01", tz="UTC")  # archived weather forecasts start here
GAP = pd.Timedelta(hours=48)


def month_folds(last_month: str, count: int = 12) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """[start, end) in UTC for `count` months ending with `last_month` (YYYY-MM)."""
    first = pd.Timestamp(f"{last_month}-01", tz="UTC") - pd.DateOffset(months=count - 1)
    starts = [first + pd.DateOffset(months=n) for n in range(count + 1)]
    return list(zip(starts[:-1], starts[1:], strict=True))


def _inputs(frame: pd.DataFrame, regions: list[str]) -> pd.DataFrame:
    x = frame.drop(columns=[c for c in NOT_FEATURES if c in frame.columns])
    return x.assign(region_code=pd.Categorical(x["region_code"], categories=regions))


def fit(train: pd.DataFrame, max_iter: int = 500) -> tuple[list[str], list]:
    """The regions seen and one fitted model per quantile."""
    regions = sorted(train["region_code"].unique())
    train = train[train["demand_mwh"].notna() & (train["scale_mwh"] > 0)]
    target = train["demand_mwh"] / train["scale_mwh"]
    models = []
    for quantile in QUANTILES.values():
        model = HistGradientBoostingRegressor(
            loss="quantile", quantile=quantile, learning_rate=0.05, max_iter=max_iter, max_leaf_nodes=63,
            min_samples_leaf=100, categorical_features="from_dtype", early_stopping=False, random_state=0,
        )
        models.append(model.fit(_inputs(train, regions), target))
    return regions, models


def predict(regions: list[str], models: list, rows: pd.DataFrame) -> pd.DataFrame:
    """P10, P50 and P90 in MWh for every row, sorted so they never cross."""
    x = _inputs(rows, regions)
    predicted = [model.predict(x) for model in models]
    values = np.sort(np.column_stack(predicted), axis=1) * rows["scale_mwh"].to_numpy()[:, None]
    return pd.DataFrame(values, columns=list(QUANTILES), index=rows.index)


def fit_predict(train: pd.DataFrame, test: pd.DataFrame, max_iter: int = 500) -> pd.DataFrame:
    return predict(*fit(train, max_iter), test)


def backtest(features: pd.DataFrame, folds, max_iter: int = 500, report=None) -> pd.DataFrame:
    """Every test row with its P10, P50 and P90, each month predicted by a model that never saw it."""
    out = []
    for start, end in folds:
        train = features[(features["ts_utc"] >= FIRST_TRAIN_HOUR) & (features["ts_utc"] < start - GAP)]
        test = features[(features["ts_utc"] >= start) & (features["ts_utc"] < end)]
        test = test[test["scale_mwh"] > 0]
        out.append(test.join(fit_predict(train, test, max_iter)))
        if report:
            report(f"{start:%Y-%m}: trained on {len(train)} rows, tested on {len(test)}")
    return pd.concat(out)


def widening(past: pd.DataFrame, target: float = 0.8) -> pd.Series:
    """Per region, how much to widen P10-P90 (as a share of `scale_mwh`) to hold `target` of `past`."""
    past = past[past["demand_mwh"].notna()]
    # How far outside the range each hour fell, negative when inside, relative to the region's size.
    miss = np.maximum(past["p10"] - past["demand_mwh"], past["demand_mwh"] - past["p90"])
    return (miss / past["scale_mwh"]).groupby(past["region_code"]).quantile(target)


def widened(rows: pd.DataFrame, widen) -> pd.DataFrame:
    """`rows` with P10 and P90 moved by their region's correction, never past P50."""
    rows = rows.copy()
    extra = rows["region_code"].map(widen) * rows["scale_mwh"]
    if extra.isna().any():
        raise ValueError("no correction for some rows")
    rows["p10"] = np.minimum(rows["p10"] - extra, rows["p50"])
    rows["p90"] = np.maximum(rows["p90"] + extra, rows["p50"])
    return rows


def calibrate(predicted: pd.DataFrame, folds, target: float = 0.8, days: int = 90) -> pd.DataFrame:
    """Widen or narrow P10-P90 so that it would have held `target` of demand over the previous `days`.

    Each month's correction comes only from hours that ended 48 hours before it, one value per region
    (conformalised quantile regression). Returns the rows of `folds`.
    """
    out = []
    for start, end in folds:
        last = start - GAP
        past = predicted[(predicted["ts_utc"] >= last - pd.Timedelta(days=days))
                         & (predicted["ts_utc"] < last)]
        month = predicted[(predicted["ts_utc"] >= start) & (predicted["ts_utc"] < end)]
        try:
            out.append(widened(month, widening(past, target)))
        except ValueError as error:
            raise ValueError(f"no earlier predictions to calibrate {start:%Y-%m}") from error
    return pd.concat(out)


def scores(predicted: pd.DataFrame) -> pd.DataFrame:
    """WAPE % per region and source, and P10-P90 coverage, all on the same hours."""
    rows = predicted[predicted["operator_forecast_mwh"] > 0]
    rows = rows.dropna(subset=["demand_mwh", *SOURCES.values()])
    table = {}
    for code, part in rows.groupby("region_code"):
        actual = part["demand_mwh"]
        table[code] = {name: 100 * (part[col] - actual).abs().sum() / actual.sum()
                       for name, col in SOURCES.items()}
        table[code]["coverage_80"] = 100 * actual.between(part["p10"], part["p90"]).mean()
        table[code]["hours"] = len(part)
    return pd.DataFrame(table).T
