"""Data source checks: demand publication delay and 48-hour-old weather forecasts.

Usage: set EIA_API_KEY, then run `python scripts/phase0/source_checks.py`.
"""

import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from grid.checks import hours_behind, missing_hours, newest_hour_by_region  # noqa: E402

REGIONS = ["ERCO", "CISO", "PJM", "MISO", "NYIS"]


def get(url: str, params: list[tuple[str, str]]) -> dict:
    request = urllib.request.Request(
        f"{url}?{urllib.parse.urlencode(params)}", headers={"User-Agent": "grid-demand-platform"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def main() -> None:
    now = datetime.now(UTC)
    params = [("api_key", os.environ["EIA_API_KEY"]), ("frequency", "hourly"), ("data[0]", "value")]
    params += [("facets[type][]", "D")] + [("facets[respondent][]", r) for r in REGIONS]
    params += [("start", f"{now - timedelta(days=2):%Y-%m-%dT00}"), ("length", "500")]
    params += [("sort[0][column]", "period"), ("sort[0][direction]", "desc")]
    rows = get("https://api.eia.gov/v2/electricity/rto/region-data/data/", params)["response"]["data"]
    print(f"Checked at {now:%Y-%m-%d %H:%M} UTC")
    newest = newest_hour_by_region(rows)
    for region in REGIONS:
        period = newest.get(region)
        note = f"{period}, {hours_behind(period, now):.1f} h behind" if period else "no data in 2 days"
        print(f"  demand {region}: {note}")

    tomorrow = f"{now + timedelta(days=1):%Y-%m-%d}"
    weather = get(
        "https://previous-runs-api.open-meteo.com/v1/forecast",
        [("latitude", "32.78"), ("longitude", "-96.80"), ("timezone", "UTC"), ("forecast_days", "3"),
         ("hourly", "temperature_2m_previous_day2")],
    )["hourly"]
    missing = missing_hours(weather["time"], weather["temperature_2m_previous_day2"], tomorrow)
    print(f"  48-hour-old weather for {tomorrow}: {24 - missing} of 24 hours present")


if __name__ == "__main__":
    main()
