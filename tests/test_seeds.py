import csv
from pathlib import Path
from zoneinfo import available_timezones

from grid.extract.eia import REGIONS

SEEDS = Path(__file__).resolve().parents[1] / "seeds"


def rows(name):
    with (SEEDS / f"{name}.csv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_every_region_has_a_row_and_weather_points():
    assert {r["region_code"] for r in rows("regions")} == set(REGIONS)
    assert {p["region"] for p in rows("weather_points")} == set(REGIONS)
    assert all(float(p["weight"]) > 0 for p in rows("weather_points"))


def test_timezones_exist():
    zones = available_timezones()
    assert not zones or all(r["timezone"] in zones for r in rows("regions"))


def test_holiday_file_matches_known_dates():
    names = {r["local_date"]: r["holiday_name"] for r in rows("holidays")}
    assert names["2026-11-26"] == "Thanksgiving Day"
    assert names["2026-05-25"] == "Memorial Day"
    assert names["2026-07-03"] == "Independence Day (observed)"
    assert names["2021-12-31"] == "New Year's Day (observed)"
    assert "2020-06-19" not in names
