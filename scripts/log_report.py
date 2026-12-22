"""Summarise the assistant's log: how many questions, how many were refused or failed the number check.

    python scripts/log_report.py [data/logs/assistant.jsonl] [--days 7]

The document's trigger is "verifier mismatches exceed 5% of answers in a week". An answer whose figures
could not be matched to the data after one retry is logged as not verified and shown as a table with no
prose. The log lives on the machine that runs the app, so run this where the app runs. Exit 1 if the
trigger is met.
"""

import argparse
import json
import statistics
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIMIT_PCT = 5.0


def summarise(lines: list[str], now: datetime, days: int) -> dict:
    """Counts over the last `days`. Lines that are not JSON, or have no readable time, are left out."""
    since = now - timedelta(days=days)
    events = []
    for line in lines:
        try:
            event = json.loads(line)
            if datetime.fromisoformat(event["at"]) >= since:
                events.append(event)
        except (ValueError, KeyError, TypeError):
            continue
    answered = [e for e in events if not e.get("refused")]
    unverified = [e for e in answered if e.get("verified") is False]
    seconds = [e["seconds"] for e in events if isinstance(e.get("seconds"), int | float)]
    return {
        "questions": len(events),
        "refused": len(events) - len(answered),
        "answered": len(answered),
        "unverified": len(unverified),
        "unverified_pct": 100 * len(unverified) / len(answered) if answered else 0.0,
        "median_seconds": statistics.median(seconds) if seconds else 0.0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("log", nargs="?", type=Path, default=ROOT / "data" / "logs" / "assistant.jsonl")
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args()
    if not args.log.exists():
        print(
            f"no log at {args.log}: nothing has been asked here, or this is not where the app runs",
            file=sys.stderr,
        )
        return 2
    report = summarise(args.log.read_text(encoding="utf-8").splitlines(), datetime.now(UTC), args.days)
    print(
        f"last {args.days} days: {report['questions']} questions, {report['refused']} refused or limited, "
        f"{report['answered']} answered, median {report['median_seconds']:.1f} s"
    )
    share = f"{report['unverified_pct']:.1f}% of answers; limit {LIMIT_PCT:g}%"
    print(f"not verified: {report['unverified']} ({share})")
    return 1 if report["unverified_pct"] > LIMIT_PCT else 0


if __name__ == "__main__":
    sys.exit(main())
