"""Databricks job: check the quality rules after the pipeline and record the results in ops.

The task succeeds even when a rule fails, so the forecast task still runs and publishes the naive
fallback for the regions concerned. ops.pipeline_run says whether the gate passed.
"""

import sys

if __name__ == "__main__":
    sys.path.insert(0, f"{sys.argv[sys.argv.index('--root') + 1]}/src")

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from grid.features.build import WEATHER
from grid.jobs.common import append, arguments, calendar, read, seed, session
from grid.models.forecast import problems
from grid.quality import DAY_LENGTH_SQL, count_drifted, gate_passed, result

SILVER_KEYS = {
    "region_metric_hourly": "region_code, ts_utc, metric",
    "generation_hourly": "region_code, ts_utc, fuel_code",
    "weather_point_hourly": "point_id, ts_utc",
}
DAYS_CHECKED = 30  # how far back the day-length rule looks


def silver_checks(spark, silver: str, today) -> list[dict]:
    def one(sql: str) -> int:
        return spark.sql(sql).first()[0] or 0

    reasons = {r["reason"]: r["n"] for r in
               spark.sql(f"SELECT reason, count(*) AS n FROM {silver}.quarantine GROUP BY reason").collect()}
    hourly = ("region_metric_hourly", "generation_hourly")
    kept = sum(one(f"SELECT count(*) FROM {silver}.{t}") for t in hourly)
    rows = kept + sum(reasons.values())
    bad_key = sum(n for r, n in reasons.items() if r == "missing key" or r.startswith("unknown"))
    not_number = sum(n for r, n in reasons.items() if r.endswith("not a number"))
    repeated = sum(
        one(f"SELECT count(*) FROM (SELECT 1 FROM {silver}.{t} GROUP BY {keys} HAVING count(*) > 1)")
        for t, keys in SILVER_KEYS.items()
    )

    drifted = []
    for table in SILVER_KEYS:
        counts = {r["day"]: r["n"] for r in spark.sql(
            f"SELECT CAST(ts_utc AS DATE) AS day, count(*) AS n FROM {silver}.{table} "
            f"WHERE ts_utc >= '{today - timedelta(days=8)}' AND ts_utc < '{today}' GROUP BY 1").collect()}
        yesterday, *earlier = [counts.get(today - timedelta(days=n), 0) for n in range(1, 9)]
        if count_drifted(yesterday, earlier):
            drifted.append(table)
            print(f"WARNING {table}: {yesterday} rows yesterday, {sum(earlier) / 7:.0f} on average before")

    return [
        result("key is present and valid", "silver", rows, bad_key),
        result("value is a number", "silver", rows, not_number),
        result("one row per key", "silver", kept, repeated),
        result("demand is above zero", "silver.region_metric_hourly", rows,
               reasons.get("demand is not above zero", 0)),
        result("row count is near the 7-day average", "silver", len(SILVER_KEYS), len(drifted)),
    ]


def demand_checks(spark, gold: str, zones: dict[str, str], now: datetime) -> list[dict]:
    table = f"{gold}.fact_demand_hourly"
    hours, suspect, no_operator = spark.sql(
        f"SELECT count(demand_mwh), count_if(quality_flag = 'suspect'), "
        f"count_if(demand_mwh IS NOT NULL AND operator_forecast_mwh IS NULL) FROM {table}"
    ).first()
    days = spark.sql(
        f"SELECT region_code, local_date, present, {DAY_LENGTH_SQL} AS expected FROM ("
        f" SELECT region_code, local_date, count(demand_mwh) AS present FROM {table}"
        f" WHERE local_date >= '{now.date() - timedelta(days=DAYS_CHECKED)}' GROUP BY ALL"
        f") JOIN {gold}.dim_region USING (region_code)"
    ).collect()
    # The local day still running cannot be complete yet.
    over = [d for d in days if d["local_date"] < now.astimezone(ZoneInfo(zones[d["region_code"]])).date()]
    short = [d for d in over if d["present"] != d["expected"]]
    for day in short:
        region, local_date = day["region_code"], day["local_date"]
        print(f"WARNING {region} {local_date}: {day['present']} of {day['expected']} hours")
    return [
        result("demand is near its usual level", table, hours, suspect),
        result("operator forecast is present", table, hours, no_operator),
        result("local day has all its hours", table, len(over), len(short)),
    ]


def forecast_checks(spark, gold: str, root: str, day) -> list[dict]:
    """The two rules that block the model, per region, exactly as the forecast job applies them."""
    since = f"{day - timedelta(days=10)}"
    demand_table, weather_table = f"{gold}.fact_demand_hourly", f"{gold}.fact_weather_hourly"
    history = read(spark, demand_table, ["region_code", "ts_utc", "demand_mwh", "quality_flag"], since)
    weather = read(spark, weather_table, ["region_code", "ts_utc", "points", *WEATHER], since)
    zones, _ = calendar(root)
    points = [row["region"] for row in seed(root, "weather_points")]
    found = []
    for code, zone in zones.items():
        reasons = problems(history[history["region_code"] == code], weather[weather["region_code"] == code],
                           day, zone, points.count(code))
        for reason in reasons:
            print(f"WARNING {code}: {reason}")
        found += reasons
    return [
        result("demand is recent enough", demand_table, len(zones),
               sum(reason.startswith("demand") for reason in found)),
        result("weather covers every target hour", weather_table, len(zones),
               sum(reason.startswith("weather") for reason in found)),
    ]


def main() -> None:
    parser = arguments(__doc__.splitlines()[0])
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--git-sha", default="")
    parser.add_argument("--ingest-state", default="", help="how the pipeline task ended")
    args = parser.parse_args()
    spark = session()
    now = datetime.now(UTC)
    schema = f"{args.catalog}.{args.schema_prefix}"
    zones, _ = calendar(args.root)

    results = [
        *silver_checks(spark, f"{schema}silver", now.date()),
        *demand_checks(spark, f"{schema}gold", zones, now),
        *forecast_checks(spark, f"{schema}gold", args.root, now.date() + timedelta(days=1)),
    ]
    passed = gate_passed(results)
    append(spark, f"{schema}ops", "dq_result", [{"run_id": args.run_id, **r} for r in results])

    run = {"run_id": args.run_id, "started_at": now, "finished_at": datetime.now(UTC),
           "git_sha": args.git_sha, "rows_in": None, "rows_out": None}
    steps = [{**run, "step": "gate", "status": "passed" if passed else "failed"}]
    if args.ingest_state:
        steps.insert(0, {**run, "step": "ingest", "status": args.ingest_state, "finished_at": now,
                         "started_at": None})
    append(spark, f"{schema}ops", "pipeline_run", steps)

    for row in results:
        counts = f"{row['rows_failed']:>8} of {row['rows_checked']:>9}"
        print(f"{row['rule_name']:40s} {counts}  {row['action_taken']}")
    print("gate:", "passed" if passed else "failed")


if __name__ == "__main__":
    main()
