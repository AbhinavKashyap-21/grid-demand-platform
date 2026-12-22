"""Gold: the star schema read by people, dashboards and the assistant."""

import csv
import sys

from pyspark import pipelines as dp
from pyspark.sql import Window
from pyspark.sql import functions as F
from pyspark.sql.utils import AnalysisException

sys.path.append(spark.conf.get("grid.source_path"))

from grid.quality import DAY_LENGTH_SQL, far_from_usual, single_hour_glitch  # noqa: E402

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
        F.count("temperature_c").alias("points"),
        weighted("temperature_c"), weighted("relative_humidity_pct"),
        weighted("wind_speed_kmh"), weighted("solar_radiation_wm2"),
    )


@dp.materialized_view(
    name=f"{GOLD}.fact_weather_hourly",
    comment="Hourly population-weighted weather forecast per region, including hours not yet reached",
    cluster_by=["region_code", "ts_utc"],
)
def fact_weather_hourly():
    return weather_by_region().select(
        said("region_code", "region_code", "Grid region, see dim_region"),
        said("ts_utc", "ts_utc", "Start of the hour, UTC"),
        said("points", "points", "Cities with a temperature for this hour"),
        said("temperature_c", "temperature_c", "Population-weighted temperature forecast, Celsius"),
        said("relative_humidity_pct", "relative_humidity_pct", "Weighted humidity forecast, percent"),
        said("wind_speed_kmh", "wind_speed_kmh", "Weighted wind speed forecast, km/h"),
        said("solar_radiation_wm2", "solar_radiation_wm2", "Weighted solar radiation forecast, W/m2"),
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
    weather = weather_by_region().drop("points")
    rows = with_local_time(metrics).join(weather, ["region_code", "ts_utc"], "left")
    past_28_days = (
        Window.partitionBy("region_code", "local_hour")
        .orderBy(F.unix_timestamp("ts_utc"))
        .rangeBetween(-28 * 86400, -1)
    )
    rows = rows.withColumn("usual", F.percentile_approx("D", 0.5).over(past_28_days))
    rows = rows.withColumn("gap", F.abs(F.col("D") / F.col("usual") - 1))

    def neighbour(column, seconds):
        """The value exactly that many seconds away, or null when that hour is missing."""
        hour = Window.partitionBy("region_code").orderBy(F.unix_timestamp("ts_utc"))
        return F.max(column).over(hour.rangeBetween(seconds, seconds))

    glitch = single_hour_glitch(
        F.col("D"), neighbour("D", -3600), neighbour("D", 3600),
        F.col("gap"), neighbour("gap", -3600), neighbour("gap", 3600),
    )
    flag = F.when(far_from_usual(F.col("D"), F.col("usual")) | glitch, "suspect").otherwise("ok")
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
        said("flag", "quality_flag",
             "suspect when far from that hour's 28-day median, or a one-hour jump from both neighbours"),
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


def model_forecast():
    """Our latest forecast for each hour, only where it was written before the hour began.

    The forecast job owns that table, so it may not exist yet in a new environment.
    """
    name = f"{GOLD}.fact_forecast_hourly"
    try:
        forecasts = spark.read.table(name)
        forecasts.schema  # noqa: B018 - asking for the schema is what fails when the table is missing
    except AnalysisException:
        columns = "region_code STRING, ts_utc TIMESTAMP, model DOUBLE, low DOUBLE, high DOUBLE"
        return spark.createDataFrame([], columns)
    ahead = "is_latest AND method = 'model' AND created_at < ts_utc"
    return forecasts.where(ahead).selectExpr(
        "region_code", "ts_utc", "p50_mwh AS model", "p10_mwh AS low", "p90_mwh AS high"
    )


@dp.materialized_view(
    name=f"{GOLD}.fact_accuracy_daily",
    comment="Daily accuracy per region and source, for days with all their hours. Model rows need a forecast "
            "made ahead",
)
def fact_accuracy_daily():
    demand = spark.read.table(f"{GOLD}.fact_demand_hourly")
    # A day with hours missing (today included) is not scored.
    complete = (
        demand.where("demand_mwh IS NOT NULL")
        .groupBy("region_code", "local_date")
        .agg(F.count("*").alias("present"))
        .join(seed("regions").select("region_code", "timezone"), "region_code")
        .where(f"present = {DAY_LENGTH_SQL}")
        .select("region_code", "local_date")
    )
    rows = demand.where("quality_flag = 'ok' AND demand_mwh IS NOT NULL")
    rows = rows.join(complete, ["region_code", "local_date"], "left_semi")
    # Both lags are already published when the forecast is made at 13:00 UTC the day before.
    for name, hours in [("naive_48h", 48), ("naive_168h", 168)]:
        past = demand.where("quality_flag = 'ok'").select(
            "region_code",
            (F.col("ts_utc") + F.expr(f"INTERVAL {hours} HOURS")).alias("ts_utc"),
            F.col("demand_mwh").alias(name),
        )
        rows = rows.join(past, ["region_code", "ts_utc"])
    rows = rows.where("operator_forecast_mwh > 0 AND naive_48h IS NOT NULL AND naive_168h IS NOT NULL")
    rows = rows.join(model_forecast(), ["region_code", "ts_utc"], "left")
    none = "CAST(NULL AS DOUBLE)"
    long = rows.select(
        "region_code", "local_date", "demand_mwh",
        F.expr(
            f"stack(4, 'operator', operator_forecast_mwh, {none}, {none},"
            f" 'naive_48h', naive_48h, {none}, {none}, 'naive_168h', naive_168h, {none}, {none},"
            " 'model', model, low, high) AS (source, forecast_mwh, low, high)"
        ),
    ).where("forecast_mwh IS NOT NULL")
    error = F.abs(F.col("forecast_mwh") - F.col("demand_mwh"))
    daily = long.groupBy("region_code", "local_date", "source").agg(
        F.count("*").alias("hours"),
        F.sum(error).alias("abs_error_mwh"),
        F.sum("demand_mwh").alias("actual_mwh"),
        F.avg(error / F.col("demand_mwh")).alias("mape"),
        F.sum(F.expr("CAST(demand_mwh BETWEEN low AND high AS INT)")).alias("hours_in_range"),
    )
    return daily.select(
        said("region_code", "region_code", "Grid region, see dim_region"),
        said("local_date", "local_date", "Calendar date in the region's time zone"),
        said("source", "source", "model, operator, naive_48h or naive_168h"),
        said("hours", "hours", "Hours scored that day"),
        said("abs_error_mwh", "abs_error_mwh", "Sum of absolute errors, MWh"),
        said("actual_mwh", "actual_mwh", "Sum of actual demand over the scored hours, MWh"),
        said(F.col("abs_error_mwh") / F.col("actual_mwh"), "wape", "abs_error_mwh divided by actual_mwh"),
        said("mape", "mape", "Mean absolute percentage error"),
        said(F.col("abs_error_mwh") / F.col("hours"), "mae_mwh", "Mean absolute error, MWh"),
        said("hours_in_range", "hours_in_range", "Hours inside the 80 percent range; model only"),
    )
