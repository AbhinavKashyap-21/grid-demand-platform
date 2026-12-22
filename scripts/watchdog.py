"""The daily outside check: is the run fine, is tomorrow's forecast out, is the public snapshot fresh.

    python scripts/watchdog.py [--repo owner/name] [--dry-run] [--now 2026-12-23T15:05:00Z]

.github/workflows/watchdog.yml runs it at 15:05 UTC. It reads GitHub Actions and the published snapshot, as a
stranger would, with no Databricks credential, and opens, updates or closes one GitHub issue for each problem.
With PUBLIC_APP_URL set it also asks the public app whether it is up. It exits 1 only when it could not do its
own job: an alert it could not deliver, or a check that could not run.
"""

import argparse
import csv
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from grid import publish  # noqa: E402
from grid.ops import alerts, watchdog  # noqa: E402

TABLES = ("forecast", "quarantine", "demand_daily", "accuracy")


def zones() -> dict[str, str]:
    with (ROOT / "seeds" / "regions.csv").open(encoding="utf-8", newline="") as handle:
        return {row["region_code"]: row["timezone"] for row in csv.DictReader(handle)}


def read_snapshot(folder: Path) -> tuple[dict | None, dict[str, pd.DataFrame], str]:
    """The manifest and tables of the published snapshot, as a visitor's host would get them, or why not."""
    outcome = publish.fetch(publish.snapshot_url(), folder)
    manifest = publish.read_manifest(folder)
    if manifest is None:
        return None, {}, outcome.error or "no manifest was downloaded"
    wrong = publish.problems(folder, manifest)
    if wrong:
        return None, {}, "; ".join(wrong)
    try:
        return manifest, {name: pd.read_parquet(folder / publish.file_name(name)) for name in TABLES}, ""
    except (OSError, ValueError) as error:
        return None, {}, f"a table could not be read: {error}"


# A browser keeps the cookie a host sets, so this does too.
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())


def fetch(url: str) -> tuple[int, str]:
    request = urllib.request.Request(url, headers={"User-Agent": "grid-demand-watchdog"})
    try:
        with OPENER.open(request, timeout=30) as reply:  # no login: a stranger's view
            return reply.status, reply.read(4096).decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, ""


def findings_now(now: datetime, github: alerts.GitHub, scratch: Path) -> list[watchdog.Finding]:
    found = watchdog.check_daily_run(github.daily_run(now), now)
    manifest, tables, error = read_snapshot(scratch / "snapshot")
    snapshot = watchdog.check_snapshot(manifest, now, error)
    found += snapshot
    if manifest is not None and not snapshot:  # old data would only repeat the same alert under other names
        found += watchdog.check_forecast(tables["forecast"], zones(), now)
        found += watchdog.check_quarantine(tables["quarantine"], tables["demand_daily"])
        found += watchdog.check_accuracy(tables["accuracy"], watchdog.load_reference(), now)
    if url := os.environ.get("PUBLIC_APP_URL", "").strip():
        found += watchdog.check_app(url, fetch)
    else:
        found.append(
            watchdog.Finding(
                "app-unchecked", "No public address to check", "PUBLIC_APP_URL is not set.", alert=False
            )
        )
    return found


def report(found: list[watchdog.Finding], failed: list[str]) -> str:
    lines = ["| Signal | State | Detail |", "|---|---|---|"]
    for finding in found:
        state = "ALERT" if finding.alert else "notice"
        lines.append(f"| {finding.title} | {state} | {finding.detail} |")
    if not found:
        lines.append("| Everything checked | ok | the run, the snapshot, tomorrow's forecast, the model |")
    lines += [f"| Could not deliver | FAILED | {line} |" for line in failed]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--now", help="pretend it is this time (ISO, UTC), for a rehearsal")
    parser.add_argument("--dry-run", action="store_true", help="say what it would do, change nothing")
    args = parser.parse_args()
    if not args.repo:
        repo = subprocess.run(
            ["gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        args.repo = repo.stdout.strip()
    now = datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now else datetime.now(UTC)
    github = alerts.GitHub(args.repo)
    with tempfile.TemporaryDirectory() as scratch:
        found = findings_now(now, github, Path(scratch))
    failed: list[str] = []
    if not args.dry_run:
        server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
        run_url = (
            f"{server}/{args.repo}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
            if os.environ.get("GITHUB_RUN_ID")
            else f"{server}/{args.repo}/actions"
        )
        failed = alerts.apply(found, github, run_url)
    text = report(found, failed)
    print(text)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        Path(summary).write_text(text + "\n", encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
