"""Silver: typed values, UTC hour-beginning, latest revision per key, bad rows set aside."""

from pyspark import pipelines as dp
from pyspark.sql import Window
from pyspark.sql import functions as F

CATALOG = spark.conf.get("grid.catalog")
PREFIX = spark.conf.get("grid.schema_prefix", "")
BRONZE = f"{CATALOG}.{PREFIX}bronze"
SILVER = f"{CATALOG}.{PREFIX}silver"

# EIA labels an hour by its end, so shift back once, here and nowhere else.
EIA_TS = F.expr("try_to_timestamp(period, \"yyyy-MM-dd'T'HH\") - INTERVAL 1 HOUR")


def latest(frame, keys):
    """Keep the row from the newest extraction run for each key."""
    newest = Window.partitionBy(*keys).orderBy(F.col("_run_id").desc(), F.col("_ingested_at").desc())
    return frame.withColumn("_n", F.row_number().over(newest)).where("_n = 1").drop("_n")


def region_typed():
    typed = spark.read.table(f"{BRONZE}.eia_region_raw").select(
        F.col("respondent").alias("region_code"), EIA_TS.alias("ts_utc"), F.col("type").alias("metric"),
        F.expr("try_cast(value AS DOUBLE)").alias("value_mwh"), "_run_id", "_ingested_at",
    )
    reason = (
        F.when(F.expr("region_code IS NULL OR ts_utc IS NULL OR metric IS NULL"), "missing key")
        .when(F.col("value_mwh").isNull(), "value is not a number")
        .when(F.expr("metric = 'D' AND value_mwh <= 0"), "demand is not above zero")
    )
    # Deduplicate first, so a later correction of a bad value wins over the bad value.
    return latest(typed, ["region_code", "ts_utc", "metric"]).withColumn("reason", reason)


@dp.materialized_view(name=f"{SILVER}.region_metric_hourly")
def region_metric_hourly():
    return region_typed().where("reason IS NULL").drop("reason")


@dp.materialized_view(name=f"{SILVER}.quarantine")
def quarantine():
    return region_typed().where("reason IS NOT NULL")


@dp.materialized_view(name=f"{SILVER}.generation_hourly")
def generation_hourly():
    typed = spark.read.table(f"{BRONZE}.eia_fuel_raw").select(
        F.col("respondent").alias("region_code"), EIA_TS.alias("ts_utc"),
        F.col("fueltype").alias("fuel_code"),
        F.expr("try_cast(value AS DOUBLE)").alias("generation_mwh"), "_run_id", "_ingested_at",
    )
    valid = typed.where("region_code IS NOT NULL AND ts_utc IS NOT NULL AND fuel_code IS NOT NULL")
    return latest(valid, ["region_code", "ts_utc", "fuel_code"]).where("generation_mwh IS NOT NULL")


@dp.materialized_view(name=f"{SILVER}.weather_point_hourly")
def weather_point_hourly():
    def number(name):
        return F.expr(f"try_cast({name}_previous_day2 AS DOUBLE)")

    typed = spark.read.table(f"{BRONZE}.weather_raw").select(
        "point_id", F.col("region").alias("region_code"),
        # Same hour-beginning label as demand; radiation is already a mean over the preceding hour.
        F.expr("try_to_timestamp(time, \"yyyy-MM-dd'T'HH:mm\") - INTERVAL 1 HOUR").alias("ts_utc"),
        number("temperature_2m").alias("temperature_c"),
        number("relative_humidity_2m").alias("relative_humidity_pct"),
        number("wind_speed_10m").alias("wind_speed_kmh"),
        number("shortwave_radiation").alias("solar_radiation_wm2"),
        "_run_id", "_ingested_at",
    )
    return latest(typed.where("ts_utc IS NOT NULL"), ["point_id", "ts_utc"])
