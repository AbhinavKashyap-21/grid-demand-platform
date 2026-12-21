"""What the training and forecast jobs share: arguments, seeds and reading gold tables."""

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
