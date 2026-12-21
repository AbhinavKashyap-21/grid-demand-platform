"""Bronze tables: one row per source record, values as text, loaded once per file by Auto Loader."""

from pyspark import pipelines as dp
from pyspark.sql import functions as F

LANDING = spark.conf.get("grid.landing_path")

META = [
    F.col("_metadata.file_path").alias("_file"),
    F.regexp_extract(F.col("_metadata.file_path"), r"([^/]+)_\d+\.json\.gz$", 1).alias("_run_id"),
    F.current_timestamp().alias("_ingested_at"),
]


def load(folder: str, schema: str):
    return (
        spark.readStream.format("cloudFiles")
        .option("cloudFiles.format", "json")
        .option("multiLine", "true")
        .option("pathGlobFilter", "*.json.gz")
        .schema(schema)
        .load(f"{LANDING}/{folder}")
    )


def eia(folder: str, fields: list[str]):
    record = ", ".join(f"`{name}`: STRING" for name in fields)
    rows = load(folder, f"data ARRAY<STRUCT<{record}>>").select(F.explode("data").alias("r"), *META)
    return rows.select(
        *[F.col(f"r.`{name}`").alias(name.replace("-", "_")) for name in fields], "_file", "_run_id",
        "_ingested_at",
    )


@dp.table(name="eia_region_raw")
def eia_region_raw():
    return eia("eia930/region_data",
               ["period", "respondent", "respondent-name", "type", "type-name", "value", "value-units"])


@dp.table(name="eia_fuel_raw")
def eia_fuel_raw():
    return eia("eia930/fuel_type_data",
               ["period", "respondent", "respondent-name", "fueltype", "type-name", "value", "value-units"])


WEATHER = [f"{v}_previous_day2" for v in
           ("temperature_2m", "relative_humidity_2m", "wind_speed_10m", "shortwave_radiation")]


@dp.table(name="weather_raw")
def weather_raw():
    arrays = ", ".join(f"{name}: ARRAY<STRING>" for name in ["time", *WEATHER])
    schema = f"point_id STRING, region STRING, latitude STRING, longitude STRING, hourly STRUCT<{arrays}>"
    zipped = F.arrays_zip(*[F.col(f"hourly.{name}").alias(name) for name in ["time", *WEATHER]])
    rows = load("openmeteo/previous_runs", schema).select(
        "point_id", "region", "latitude", "longitude", F.explode(zipped).alias("h"), *META
    )
    keys = ["point_id", "region", "latitude", "longitude"]
    return rows.select(*keys, "h.*", "_file", "_run_id", "_ingested_at")
