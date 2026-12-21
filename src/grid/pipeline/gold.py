"""Gold: the star schema read by people, dashboards and the assistant."""

import csv

from pyspark import pipelines as dp
from pyspark.sql import Window
from pyspark.sql import functions as F

CATALOG = spark.conf.get("grid.catalog")
PREFIX = spark.conf.get("grid.schema_prefix", "")
SILVER = f"{CATALOG}.{PREFIX}silver"
GOLD = f"{CATALOG}.{PREFIX}gold"
SEEDS = spark.conf.get("grid.seed_path")


def seed(name):
    with open(f"{SEEDS}/{name}.csv", encoding="utf-8", newline="") as handle:
        return spark.createDataFrame(list(csv.DictReader(handle)))


def said(column, name, comment):
    column = F.col(column) if isinstance(column, str) else column
    return column.alias(name, metadata={"comment": comment})


def with_local_time(frame):
    local = F.from_utc_timestamp("ts_utc", F.col("timezone"))
    return (
        frame.join(seed("regions").select(F.col("region_code"), "timezone"), "region_code")
        .withColumn("local_date", F.to_date(local))
        .withColumn("local_hour", F.hour(local))
    )


def weather_by_region():
    weights = seed("weather_points").select("point_id", F.col("weight").cast("double").alias("weight"))
    rows = spark.read.table(f"{SILVER}.weather_point_hourly").join(weights, "point_id")

    def weighted(name):
        present = F.when(F.col(name).isNotNull(), F.col("weight"))
        return (F.sum(F.col(name) * F.col("weight")) / F.sum(present)).alias(name)

    return rows.groupBy("region_code", "ts_utc").agg(
        weighted("temperature_c"), weighted("relative_humidity_pct"),
        weighted("wind_speed_kmh"), weighted("solar_radiation_wm2"),
    )


@dp.materialized_view(name=f"{GOLD}.dim_region", comment="One row per grid region")
def dim_region():
    return seed("regions")


@dp.materialized_view(name=f"{GOLD}.dim_fuel", comment="One row per generation fuel")
def dim_fuel():
    return seed("fuels").withColumn("is_renewable", F.col("is_renewable") == "true")


@dp.materialized_view(
    name=f"{GOLD}.fact_demand_hourly",
    comment="Hourly electricity demand per region, with the grid operator's forecast and weather forecast",
    cluster_by=["region_code", "ts_utc"],
)
@dp.expect_or_fail("one_key", "region_code IS NOT NULL AND ts_utc IS NOT NULL")
def fact_demand_hourly():
    metrics = (
        spark.read.table(f"{SILVER}.region_metric_hourly")
        .groupBy("region_code", "ts_utc")
        .pivot("metric", ["D", "DF", "NG", "TI"])
        .agg(F.first("value_mwh"))
    )
    rows = with_local_time(metrics).join(weather_by_region(), ["region_code", "ts_utc"], "left")
    past_28_days = (
        Window.partitionBy("region_code", "local_hour")
        .orderBy(F.unix_timestamp("ts_utc"))
        .rangeBetween(-28 * 86400, -1)
    )
    median = F.percentile_approx("D", 0.5).over(past_28_days)
    flag = F.when((F.col("D") < 0.5 * median) | (F.col("D") > 1.6 * median), "suspect").otherwise("ok")
    return rows.withColumn("flag", flag).select(
        said("region_code", "region_code", "Grid region, see dim_region"),
        said("ts_utc", "ts_utc", "Start of the hour, UTC"),
        said("local_date", "local_date", "Calendar date in the region's time zone"),
        said("local_hour", "local_hour", "Hour of day 0-23 in the region's time zone"),
        said("D", "demand_mwh", "Actual demand in the hour, MWh"),
        said("DF", "operator_forecast_mwh", "Grid operator's day-ahead demand forecast, MWh"),
        said("NG", "net_generation_mwh", "Net generation, MWh"),
        said("TI", "interchange_mwh", "Total interchange, MWh; positive means net export"),
        said("temperature_c", "temperature_c", "Population-weighted temperature forecast, Celsius"),
        said("relative_humidity_pct", "relative_humidity_pct", "Weighted humidity forecast, percent"),
        said("wind_speed_kmh", "wind_speed_kmh", "Weighted wind speed forecast, km/h"),
        said("solar_radiation_wm2", "solar_radiation_wm2", "Weighted solar radiation forecast, W/m2"),
        said("flag", "quality_flag", "suspect when demand is far from its 28-day median for that hour"),
    )


@dp.materialized_view(
    name=f"{GOLD}.fact_generation_hourly",
    comment="Hourly electricity generation per region and fuel",
    cluster_by=["region_code", "ts_utc"],
)
def fact_generation_hourly():
    rows = with_local_time(spark.read.table(f"{SILVER}.generation_hourly"))
    return rows.select(
        said("region_code", "region_code", "Grid region, see dim_region"),
        said("ts_utc", "ts_utc", "Start of the hour, UTC"),
        said("fuel_code", "fuel_code", "Fuel, see dim_fuel"),
        said("local_date", "local_date", "Calendar date in the region's time zone"),
        said("generation_mwh", "generation_mwh", "Energy generated in the hour, MWh; can be negative"),
    )


@dp.materialized_view(name=f"{GOLD}.dim_date", comment="One row per local calendar date, 2018-12-31 to 2028")
def dim_date():
    days = spark.sql("SELECT explode(sequence(DATE'2018-12-31', DATE'2028-12-31')) AS local_date")
    holidays = seed("holidays").select(F.to_date("local_date").alias("local_date"), "holiday_name")
    return days.join(holidays, "local_date", "left").select(
        said("local_date", "local_date", "Calendar date"),
        said(F.weekday("local_date") + 1, "day_of_week", "1 is Monday, 7 is Sunday"),
        said(F.month("local_date"), "month", "Month 1-12"),
        said(F.weekday("local_date") >= 5, "is_weekend", "Saturday or Sunday"),
        said(F.col("holiday_name").isNotNull(), "is_holiday", "US federal holiday, actual or observed"),
        said("holiday_name", "holiday_name", "Name of the holiday, if any"),
    )
