"""What the jobs share: arguments, seeds, reading gold tables and recording runs in ops."""

import argparse
import csv
from datetime import date

import pandas as pd
from pyspark.sql import SparkSession


def arguments(description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--root", required=True, help="folder holding src/ and seeds/")
    parser.add_argument("--catalog", required=True)
    parser.add_argument("--schema-prefix", default="")
    return parser


def session() -> SparkSession:
    spark = SparkSession.builder.getOrCreate()
    spark.conf.set("spark.sql.session.timeZone", "UTC")
    return spark


def seed(root: str, name: str) -> list[dict]:
    with open(f"{root}/seeds/{name}.csv", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def calendar(root: str) -> tuple[dict[str, str], set[date]]:
    zones = {row["region_code"]: row["timezone"] for row in seed(root, "regions")}
    holidays = {date.fromisoformat(row["local_date"]) for row in seed(root, "holidays")}
    return zones, holidays


def read(spark: SparkSession, table: str, columns: list[str], since: str) -> pd.DataFrame:
    frame = spark.read.table(table).select(*columns).where(f"ts_utc >= '{since}'").toPandas()
    frame["ts_utc"] = pd.to_datetime(frame["ts_utc"], utc=True)
    return frame


# The operational tables in the architecture document: name -> (columns, comment).
OPS_TABLES = {
    "pipeline_run": (
        "run_id STRING, step STRING, status STRING, started_at TIMESTAMP, finished_at TIMESTAMP, "
        "rows_in BIGINT, rows_out BIGINT, git_sha STRING",
        "One row per step of a daily run",
    ),
    "dq_result": (
        "run_id STRING, rule_name STRING, table_name STRING, rows_checked BIGINT, rows_failed BIGINT, "
        "action_taken STRING",
        "One row per data quality rule per gate run",
    ),
}


def append(spark: SparkSession, schema: str, table: str, rows: list[dict]) -> None:
    """Add `rows` to an ops table, creating it the first time."""
    columns, comment = OPS_TABLES[table]
    name = f"{schema}.{table}"
    spark.sql(f"CREATE TABLE IF NOT EXISTS {name} ({columns}) COMMENT '{comment}'")
    names = [column.split()[0] for column in columns.split(", ")]
    spark.createDataFrame([tuple(row[n] for n in names) for row in rows], columns).writeTo(name).append()
