"""Weather forecasts as issued two days ahead, one point and at most two weeks per request."""

import csv
import time
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path

from grid.extract.http import get_json

URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
VARIABLES = ("temperature_2m", "relative_humidity_2m", "wind_speed_10m", "shortwave_radiation")


def read_points(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def blocks(start: date, end: date, days: int = 14) -> Iterator[tuple[date, date]]:
    while start <= end:
        stop = min(start + timedelta(days=days - 1), end)
        yield start, stop
        start = stop + timedelta(days=1)


def pages(points: list[dict], start: str, end: str, *, fetch=get_json, pause=1.0) -> Iterator[dict]:
    hourly = ",".join(f"{name}_previous_day2" for name in VARIABLES)
    for point in points:
        for first, last in blocks(date.fromisoformat(start), date.fromisoformat(end)):
            reply = fetch(URL, [
                ("latitude", point["latitude"]), ("longitude", point["longitude"]), ("timezone", "UTC"),
                ("hourly", hourly), ("start_date", first.isoformat()), ("end_date", last.isoformat()),
            ])
            yield {"point_id": point["point_id"], "region": point["region"], **reply}
            time.sleep(pause)
