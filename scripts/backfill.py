"""Load the history into the landing volume one year at a time.

    python scripts/backfill.py /Volumes/grid_dev/bronze/landing

Finished chunks are recorded in data/backfill_done.txt and skipped on the next run.
"""

import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIRST_YEAR = {"region_data": 2019, "fuel_type_data": 2019, "weather": 2024}


def main(volume: str) -> None:
    done_file = ROOT / "data" / "backfill_done.txt"
    done_file.parent.mkdir(exist_ok=True)
    done = set(done_file.read_text().split()) if done_file.exists() else set()
    today = datetime.now(UTC).date()
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    failed = []
    for dataset, first in FIRST_YEAR.items():
        for year in range(first, today.year + 1):
            chunk = f"{dataset}:{year}"
            if chunk in done:
                continue
            end = min(f"{year}-12-31", today.isoformat())
            print(f"--- {chunk}", flush=True)
            result = subprocess.run(
                [sys.executable, "-u", "-m", "grid.extract", "--start", f"{year}-01-01", "--end", end,
                 "--datasets", dataset, "--upload", volume], env=env, cwd=ROOT)
            if result.returncode:
                failed.append(chunk)
            else:
                with done_file.open("a") as handle:
                    handle.write(chunk + "\n")
    print("failed chunks:", failed or "none")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main(sys.argv[1])
