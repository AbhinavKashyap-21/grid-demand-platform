"""Databricks job: forecast the next local day with the champion model and store it in gold."""

import sys

if __name__ == "__main__":
    sys.path.insert(0, f"{sys.argv[sys.argv.index('--root') + 1]}/src")

from datetime import UTC, date, datetime, timedelta

import mlflow
import pandas as pd

from grid.features.build import WEATHER
from grid.jobs.common import append, arguments, calendar, read, seed, session
from grid.models.forecast import HISTORY_DAYS, forecast_day

TABLE = """CREATE TABLE IF NOT EXISTS {table} (
  region_code STRING NOT NULL COMMENT 'Grid region, see dim_region',
  ts_utc TIMESTAMP NOT NULL COMMENT 'Start of the forecast hour, UTC',
  issued_at TIMESTAMP NOT NULL COMMENT 'The data cutoff the forecast used, not the time the job ran',
  local_date DATE COMMENT 'Calendar date in the region time zone',
  local_hour INT COMMENT 'Hour of day 0-23 in the region time zone',
  p10_mwh DOUBLE COMMENT 'Low end of the 80 percent range, MWh; empty for a fallback',
  p50_mwh DOUBLE COMMENT 'Forecast demand, MWh',
  p90_mwh DOUBLE COMMENT 'High end of the 80 percent range, MWh; empty for a fallback',
  method STRING COMMENT 'model, or naive fallback when a data check failed',
  model_version STRING COMMENT 'Version of the registered model; empty for a fallback',
  created_at TIMESTAMP COMMENT 'When the row was written',
  is_latest BOOLEAN COMMENT 'True for the newest forecast of each hour; filter on this by default'
) COMMENT 'Next-day demand forecasts. All past forecasts are kept'
CLUSTER BY (region_code, ts_utc)"""


def main() -> None:
    parser = arguments(__doc__)
    parser.add_argument("--day", help="local day to forecast, YYYY-MM-DD; default is tomorrow")
    parser.add_argument("--run-id", default="", help="record the run in ops.pipeline_run under this id")
    parser.add_argument("--git-sha", default="")
    args = parser.parse_args()
    spark = session()
    started = datetime.now(UTC)
    day = date.fromisoformat(args.day) if args.day else datetime.now(UTC).date() + timedelta(days=1)
    gold = f"{args.catalog}.{args.schema_prefix}gold"
    name = f"{args.catalog}.{args.schema_prefix}ml.demand_forecast"

    mlflow.set_registry_uri("databricks-uc")
    version = mlflow.MlflowClient().get_model_version_by_alias(name, "champion").version
    bundle = mlflow.pyfunc.load_model(f"models:/{name}/{version}").unwrap_python_model().bundle

    since = f"{day - timedelta(days=HISTORY_DAYS + 3)}"
    history = read(spark, f"{gold}.fact_demand_hourly",
                   ["region_code", "ts_utc", "demand_mwh", "quality_flag"], since)
    weather = read(spark, f"{gold}.fact_weather_hourly",
                   ["region_code", "ts_utc", "points", *WEATHER], since)
    zones, holidays = calendar(args.root)
    points: dict[str, int] = {}
    for row in seed(args.root, "weather_points"):
        points[row["region"]] = points.get(row["region"], 0) + 1

    rows, failed = forecast_day(bundle, history, weather, day, zones, holidays, points)
    for region, reasons in failed.items():
        print(f"WARNING {region}: fallback used because {'; '.join(reasons)}")

    rows["model_version"] = [str(version) if m == "model" else None for m in rows["method"]]
    rows["created_at"] = pd.Timestamp.now(tz="UTC")
    spark.createDataFrame(rows).createOrReplaceTempView("new_forecast")

    table = f"{gold}.fact_forecast_hourly"
    spark.sql(TABLE.format(table=table))
    numbers = ", ".join(f"nanvl({c}, NULL) AS {c}" for c in ("p10_mwh", "p50_mwh", "p90_mwh"))
    spark.sql(f"""
        MERGE INTO {table} t
        USING (SELECT region_code, ts_utc, issued_at, local_date, CAST(local_hour AS INT) AS local_hour,
                      {numbers}, method, model_version, created_at, true AS is_latest FROM new_forecast) n
        ON t.region_code = n.region_code AND t.ts_utc = n.ts_utc AND t.issued_at = n.issued_at
        WHEN MATCHED AND n.created_at < t.ts_utc THEN UPDATE SET *
        WHEN NOT MATCHED THEN INSERT *""")
    spark.sql(f"""
        MERGE INTO {table} t
        USING (SELECT region_code, ts_utc, max(issued_at) AS newest FROM {table} GROUP BY ALL) n
        ON t.region_code = n.region_code AND t.ts_utc = n.ts_utc
        WHEN MATCHED THEN UPDATE SET is_latest = t.issued_at = n.newest""")
    if args.run_id:
        append(spark, f"{args.catalog}.{args.schema_prefix}ops", "pipeline_run", [{
            "run_id": args.run_id, "step": "forecast", "status": "fallback" if failed else "published",
            "started_at": started, "finished_at": datetime.now(UTC), "rows_in": len(history),
            "rows_out": len(rows), "git_sha": args.git_sha,
        }])
    print(f"wrote {len(rows)} hours for {day} with model version {version}")


if __name__ == "__main__":
    main()
