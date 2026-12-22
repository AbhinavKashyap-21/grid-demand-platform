"""Compare a rebuilt environment with the one it was rebuilt from, region by region.

    python scripts/rebuild_check.py --old grid_dev --new grid_prod --before 2026-12-20

The rebuild test in the document is "delete dev and rebuild from Git and landing files". This is its last
step: did the rebuilt gold tables come out the same? For demand, generation and weather it compares, for each
region, the number of hours, their totals and the first and last hour, up to the day given by --before (so
that days which arrived after one environment was built do not count). Forecasts and accuracy are not
compared: they are history that a rebuild does not recreate. Exit 0 if every number is equal.
"""

import argparse
import sys

import pandas as pd
from warehouse import query

TABLES = {
    "gold.fact_demand_hourly": "count(*) AS hours, round(sum(demand_mwh), 3) AS demand_mwh",
    "gold.fact_generation_hourly": "count(*) AS hours, round(sum(generation_mwh), 3) AS generation_mwh",
    "gold.fact_weather_hourly": "count(*) AS hours, round(sum(temperature_c), 3) AS temperature_c",
}


def summary(catalog: str, table: str, measures: str, before: str, ask=query) -> pd.DataFrame:
    sql = (
        f"SELECT region_code, {measures}, min(ts_utc) AS first_hour, max(ts_utc) AS last_hour "
        f"FROM {catalog}.{table} WHERE ts_utc < '{before}' GROUP BY region_code ORDER BY region_code"
    )
    return ask(sql).set_index("region_code")


def differences(old: pd.DataFrame, new: pd.DataFrame) -> list[str]:
    """What is not the same between two summaries, one line each; empty when they match."""
    lines = [
        f"region {r} is missing from the {w}"
        for w, a, b in (("rebuild", old, new), ("original", new, old))
        for r in sorted(set(a.index) - set(b.index))
    ]
    for region in sorted(set(old.index) & set(new.index)):
        for column in old.columns:
            was, now = old.loc[region, column], new.loc[region, column]
            if str(was) != str(now):
                lines.append(f"{region} {column}: {was} before, {now} after")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--old", required=True, help="the catalog that was rebuilt, e.g. grid_dev")
    parser.add_argument("--new", required=True, help="the catalog it was rebuilt into")
    parser.add_argument("--before", required=True, help="compare hours before this date, YYYY-MM-DD")
    args = parser.parse_args()
    wrong = 0
    for table, measures in TABLES.items():
        found = differences(
            summary(args.old, table, measures, args.before), summary(args.new, table, measures, args.before)
        )
        print(f"{'DIFFERENT' if found else 'same     '} {table}")
        for line in found:
            print(f"    {line}")
        wrong += len(found)
    print("rebuild matches the original" if not wrong else f"{wrong} differences")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
