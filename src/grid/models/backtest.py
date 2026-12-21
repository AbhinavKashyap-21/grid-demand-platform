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


def fit_predict(train: pd.DataFrame, test: pd.DataFrame, max_iter: int = 500) -> pd.DataFrame:
    """P10, P50 and P90 in MWh for every row of `test`, sorted so they never cross."""
    regions = sorted(train["region_code"].unique())
    train = train[train["demand_mwh"].notna() & (train["scale_mwh"] > 0)]
    target = train["demand_mwh"] / train["scale_mwh"]
    predicted = []
    for quantile in QUANTILES.values():
        model = HistGradientBoostingRegressor(
            loss="quantile", quantile=quantile, learning_rate=0.05, max_iter=max_iter, max_leaf_nodes=63,
            min_samples_leaf=100, categorical_features="from_dtype", early_stopping=False, random_state=0,
        )
        model.fit(_inputs(train, regions), target)
        predicted.append(model.predict(_inputs(test, regions)))
    values = np.sort(np.column_stack(predicted), axis=1) * test["scale_mwh"].to_numpy()[:, None]
    return pd.DataFrame(values, columns=list(QUANTILES), index=test.index)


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
