"""Copy what the dashboard shows from the gold tables into data/snapshot/, with a manifest beside the files.

    python scripts/snapshot.py [--catalog grid_dev] [--out data/snapshot]

scripts/publish_snapshot.py puts the folder on the `snapshot` release, where the public demo reads it.
"""

import argparse
import sys
from pathlib import Path

import pandas as pd
from warehouse import query

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from grid import publish  # noqa: E402

QUERIES = {
    "demand_daily": """
        SELECT region_code, local_date, count(demand_mwh) AS hours, sum(demand_mwh) AS total_mwh,
               max(demand_mwh) AS peak_mwh, min(demand_mwh) AS min_mwh
        FROM {c}.gold.fact_demand_hourly WHERE quality_flag = 'ok' AND demand_mwh IS NOT NULL
        GROUP BY ALL""",
    "demand_recent": """
        SELECT region_code, ts_utc, demand_mwh, operator_forecast_mwh, quality_flag
        FROM {c}.gold.fact_demand_hourly WHERE ts_utc >= current_timestamp() - INTERVAL 30 DAYS""",
    "forecast": """
        SELECT region_code, ts_utc, issued_at, local_date, p10_mwh, p50_mwh, p90_mwh, method, model_version
        FROM {c}.gold.fact_forecast_hourly
        WHERE is_latest AND ts_utc >= current_timestamp() - INTERVAL 60 DAYS""",
    "weather": """
        SELECT region_code, ts_utc, temperature_c, solar_radiation_wm2
        FROM {c}.gold.fact_weather_hourly WHERE ts_utc >= current_timestamp() - INTERVAL 60 DAYS""",
    "generation_monthly": """
        SELECT region_code, trunc(local_date, 'MM') AS month, fuel_code, sum(generation_mwh) AS mwh
        FROM {c}.gold.fact_generation_hourly GROUP BY ALL""",
    "accuracy": """
        SELECT region_code, local_date, source, hours, abs_error_mwh, actual_mwh, hours_in_range
        FROM {c}.gold.fact_accuracy_daily""",
    "quarantine": "SELECT region_code, reason, count(*) AS rows FROM {c}.silver.quarantine GROUP BY ALL",
}
DATES = ("local_date", "month")
TIMES = ("ts_utc", "issued_at")
TEXT = ("region_code", "quality_flag", "method", "model_version", "fuel_code", "source", "reason")


def typed(frame: pd.DataFrame) -> pd.DataFrame:
    for name in frame.columns:
        if name in TIMES:
            frame[name] = pd.to_datetime(frame[name], utc=True)
        elif name in DATES:
            frame[name] = pd.to_datetime(frame[name])
        elif name not in TEXT:
            frame[name] = pd.to_numeric(frame[name])
    return frame


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--catalog", default="grid_dev")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "snapshot")
    args = parser.parse_args()
    folder = args.out
    folder.mkdir(parents=True, exist_ok=True)
    rows = {}
    for name, sql in QUERIES.items():
        frame = typed(query(sql.format(c=args.catalog)))
        frame.to_parquet(folder / publish.file_name(name), index=False)
        rows[name] = len(frame)
        print(f"{name}: {len(frame)} rows")
    publish.write_manifest(folder, publish.build_manifest(folder, catalog=args.catalog, rows=rows))
    print(f"manifest: built {publish.read_manifest(folder)['built_at']}")


if __name__ == "__main__":
    main()
