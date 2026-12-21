"""Download raw data, and optionally upload it.

    python -m grid.extract --start 2026-12-14 --end 2026-12-20 --upload /Volumes/grid_dev/bronze/landing

Without dates it re-reads the last 14 days. Settings come from the environment or `.env`.
"""

import argparse
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from grid.extract import eia, weather
from grid.extract.landing import write_manifest, write_pages
from grid.extract.upload import upload

ROOT = Path(__file__).resolve().parents[3]


def load_env(path: Path) -> None:
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            name, sep, value = line.partition("=")
            if sep and not name.startswith("#") and value.strip():
                os.environ.setdefault(name.strip(), value.strip())


def main() -> None:
    now = datetime.now(UTC)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--start", default=f"{now - timedelta(days=14):%Y-%m-%d}")
    parser.add_argument("--end", default=f"{now:%Y-%m-%d}")
    parser.add_argument("--weather-end", help="last day of weather; without --end, two days ahead")
    parser.add_argument("--datasets", nargs="+", default=["region_data", "fuel_type_data", "weather"],
                        choices=["region_data", "fuel_type_data", "weather"])
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "landing")
    parser.add_argument("--upload", metavar="VOLUME_PATH")
    args = parser.parse_args()
    # Tomorrow's forecast needs weather for hours that have not happened yet.
    ahead = f"{now + timedelta(days=2):%Y-%m-%d}"
    weather_end = args.weather_end or (ahead if args.end == f"{now:%Y-%m-%d}" else args.end)
    load_env(ROOT / ".env")

    run_id, ingest_date = f"{now:%Y%m%dT%H%M%SZ}", f"{now:%Y-%m-%d}"
    entries = []
    for dataset in args.datasets:
        if dataset == "weather":
            points = weather.read_points(ROOT / "seeds" / "weather_points.csv")
            found = write_pages(args.out, "openmeteo", "previous_runs", run_id, ingest_date,
                                weather.pages(points, args.start, weather_end),
                                lambda page: len(page["hourly"]["time"]))
        else:
            found = write_pages(args.out, "eia930", dataset, run_id, ingest_date,
                                eia.pages(dataset, args.start, args.end, os.environ["EIA_API_KEY"]),
                                lambda page: len(page["data"]))
        print(f"{dataset}: {len(found)} files, {sum(e['rows'] for e in found)} rows")
        entries += found

    manifest = write_manifest(args.out, run_id, entries)
    print(f"manifest: {manifest}")
    if args.upload:
        # The manifest goes last, so its presence means every file arrived.
        upload(args.out, [e["path"] for e in entries] + [manifest], args.upload,
               os.environ["DATABRICKS_HOST"], os.environ["DATABRICKS_CLIENT_ID"],
               os.environ["DATABRICKS_CLIENT_SECRET"])
        print(f"uploaded {len(entries) + 1} files to {args.upload}")


if __name__ == "__main__":
    main()
