"""Run the 12-month backtest on the gold table and print the scores.

    python scripts/backtest.py --last-month 2026-11 [--refresh]

Needs the Databricks CLI, logged in. The downloaded data is kept in data/history.pkl.
"""

import argparse
import csv
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from grid.features.build import WEATHER, build_features  # noqa: E402
from grid.models.backtest import backtest, calibrate, month_folds, scores  # noqa: E402

COLUMNS = ["region_code", "ts_utc", "demand_mwh", "quality_flag", "operator_forecast_mwh", *WEATHER]


def api(method: str, path: str, body: dict | None = None) -> dict:
    args = ["databricks", "api", method, path] + (["--json", json.dumps(body)] if body else [])
    return json.loads(subprocess.run(args, capture_output=True, check=True, encoding="utf-8").stdout)


def download(catalog: str) -> pd.DataFrame:
    warehouse = api("get", "/api/2.0/sql/warehouses")["warehouses"][0]["id"]
    sql = (f"SELECT {', '.join(COLUMNS)} FROM {catalog}.gold.fact_demand_hourly "
           "WHERE ts_utc >= '2023-11-01'")  # two months before training, to fill the lags
    reply = api("post", "/api/2.0/sql/statements",
                {"warehouse_id": warehouse, "statement": sql, "wait_timeout": "50s"})
    chunk, rows = reply["result"], []
    while True:
        rows += chunk.get("data_array", [])
        if not (link := chunk.get("next_chunk_internal_link")):
            break
        chunk = api("get", link)
    if len(rows) != reply["manifest"]["total_row_count"]:
        raise RuntimeError("download is incomplete")
    frame = pd.DataFrame(rows, columns=COLUMNS)
    frame["ts_utc"] = pd.to_datetime(frame["ts_utc"], utc=True)
    numbers = ["demand_mwh", "operator_forecast_mwh", *WEATHER]
    frame[numbers] = frame[numbers].apply(pd.to_numeric)
    return frame


def read_seed(name: str) -> list[dict]:
    with (ROOT / "seeds" / f"{name}.csv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--last-month", required=True, help="YYYY-MM, the last complete month")
    parser.add_argument("--catalog", default="grid_dev")
    parser.add_argument("--refresh", action="store_true", help="download the data again")
    args = parser.parse_args()

    cache = ROOT / "data" / "history.pkl"
    if args.refresh or not cache.exists():
        cache.parent.mkdir(exist_ok=True)
        download(args.catalog).to_pickle(cache)
    history = pd.read_pickle(cache)
    zones = {row["region_code"]: row["timezone"] for row in read_seed("regions")}
    holidays = {date.fromisoformat(row["local_date"]) for row in read_seed("holidays")}
    features = build_features(history, zones, holidays).merge(
        history[["region_code", "ts_utc", "operator_forecast_mwh"]], on=["region_code", "ts_utc"]
    )
    # Three extra months in front, so the first scored month has errors to calibrate its range on.
    folds = month_folds(args.last_month, 15)
    predicted = backtest(features, folds, report=lambda line: print(line, flush=True))
    predicted = calibrate(predicted, folds[3:])
    predicted.to_pickle(ROOT / "data" / "backtest.pkl")
    print("\nWAPE % by region (lower is better), P10-P90 coverage %, hours scored")
    print(scores(predicted).round(2).to_string())


if __name__ == "__main__":
    main()
