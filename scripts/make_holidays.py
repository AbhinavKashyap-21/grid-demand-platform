"""Write seeds/holidays.csv: US federal holidays, on the calendar date and the weekday observed.

    python scripts/make_holidays.py
"""

import csv
from datetime import date, timedelta
from pathlib import Path

FIRST, LAST = 2019, 2028
MON, THU, SAT, SUN = 0, 3, 5, 6


def nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def last_weekday(year: int, month: int, weekday: int) -> date:
    last = date(year, month + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def holidays_of(year: int) -> dict[date, str]:
    fixed = {date(year, 1, 1): "New Year's Day", date(year, 7, 4): "Independence Day",
             date(year, 11, 11): "Veterans Day", date(year, 12, 25): "Christmas Day"}
    if year >= 2021:
        fixed[date(year, 6, 19)] = "Juneteenth"
    found = {
        nth_weekday(year, 1, MON, 3): "Martin Luther King Jr. Day",
        nth_weekday(year, 2, MON, 3): "Presidents' Day",
        last_weekday(year, 5, MON): "Memorial Day",
        nth_weekday(year, 9, MON, 1): "Labor Day",
        nth_weekday(year, 10, MON, 2): "Columbus Day",
        nth_weekday(year, 11, THU, 4): "Thanksgiving Day",
    }
    for day, name in fixed.items():
        found[day] = name
        shift = {SAT: -1, SUN: 1}.get(day.weekday())
        if shift:
            found[day + timedelta(days=shift)] = f"{name} (observed)"
    return found


def all_holidays(first: int = FIRST, last: int = LAST) -> list[tuple[date, str]]:
    # One year past the end: a New Year's Day can be observed on 31 December.
    found = {day: name for year in range(first, last + 2) for day, name in holidays_of(year).items()}
    return sorted((day, name) for day, name in found.items() if first <= day.year <= last)


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[1] / "seeds" / "holidays.csv"
    with out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["local_date", "holiday_name"])
        writer.writerows((day.isoformat(), name) for day, name in all_holidays())
