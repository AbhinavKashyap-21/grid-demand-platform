"""The outside check: did today's run finish, is tomorrow's forecast out, is the public snapshot fresh and is
the model still as good as its backtest?

It runs in GitHub Actions, not in the workspace, because a stopped workspace cannot report its own failure.
Every rule is a plain function of what it is shown, so each one is tested without a network.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

EXTRACT_JOB = "extract-and-run"
PUBLISH_JOB = "publish"
EXTRACT_DEADLINE = time(14, 15)  # UTC: the extract has to have finished
FORECAST_DEADLINE = time(15, 0)  # UTC: tomorrow's forecast has to be out
SNAPSHOT_MAX_AGE = timedelta(hours=26)  # a daily snapshot, an hour or two late
QUARANTINE_LIMIT_PCT = 1.0
ERROR_FACTOR = 1.5  # the last 14 days against the backtest
ERROR_DAYS, ERROR_MIN_DAYS = 14, 7
COVERAGE_DAYS, COVERAGE_MIN_DAYS = 30, 14
COVERAGE_RANGE = (70.0, 90.0)  # per cent of hours inside P10 to P90, for a range meant to hold 80
REFERENCE = Path(__file__).with_name("backtest_reference.json")


@dataclass(frozen=True)
class Finding:
    """Something the check found. `key` and `title` stay the same from one day to the next, so a problem that
    goes on is one issue with a comment each day, not one issue a day."""

    key: str
    title: str
    detail: str
    runbook: str = ""  # the file in docs/runbooks/ that says what to do
    alert: bool = True  # False: worth saying in the log, not worth an issue


@dataclass(frozen=True)
class Job:
    conclusion: str | None  # success, failure, cancelled, skipped; None while it has not finished
    finished: datetime | None = None


@dataclass(frozen=True)
class Run:
    """The newest run of the daily workflow that started today (UTC)."""

    url: str
    jobs: dict[str, Job] = field(default_factory=dict)


def clock(value: time) -> str:
    return f"{value:%H:%M} UTC"


# ---- the daily run ----


def check_daily_run(run: Run | None, now: datetime) -> list[Finding]:
    deadline = datetime.combine(now.date(), EXTRACT_DEADLINE, UTC)
    early = now < deadline  # asked before the deadline, so "not yet" is not a failure
    if run is None:
        return [
            Finding(
                "daily-run",
                "The daily run did not start",
                "No run of the daily workflow started today (UTC). GitHub sometimes skips a scheduled run. "
                "Start it by hand from the Actions tab.",
                "daily-run-failed.md",
                alert=not early,
            )
        ]
    found: list[Finding] = []
    extract = run.jobs.get(EXTRACT_JOB)
    if extract is None or extract.conclusion is None:
        found.append(
            Finding(
                "daily-run",
                "The daily run has not finished",
                f"The extract and pipeline job had not finished by {clock(EXTRACT_DEADLINE)}. {run.url}",
                "daily-run-failed.md",
                alert=not early,
            )
        )
    elif extract.conclusion != "success":
        found.append(
            Finding(
                "daily-run",
                "The daily run failed",
                f"The extract and pipeline job ended as '{extract.conclusion}'. {run.url}",
                "daily-run-failed.md",
            )
        )
    elif extract.finished and extract.finished > deadline:
        found.append(
            Finding(
                "daily-run",
                "The daily run finished late",
                f"The extract and pipeline job finished at {extract.finished:%H:%M} UTC, after the "
                f"{clock(EXTRACT_DEADLINE)} deadline. {run.url}",
                "daily-run-failed.md",
            )
        )
    publish = run.jobs.get(PUBLISH_JOB)
    if publish and publish.conclusion in ("failure", "cancelled", "timed_out"):
        found.append(
            Finding(
                "snapshot-publish",
                "Publishing the snapshot failed",
                f"The publish job ended as '{publish.conclusion}', so the public demo keeps yesterday's "
                f"data. {run.url}",
                "snapshot-stale.md",
            )
        )
    return found


# ---- the public snapshot ----


def check_snapshot(manifest: dict | None, now: datetime, error: str = "") -> list[Finding]:
    if manifest is None:
        return [
            Finding(
                "snapshot-unreadable",
                "The public snapshot cannot be read",
                f"Nothing could be downloaded from the snapshot release, or what came did not match its "
                f"manifest. {error}".strip(),
                "snapshot-stale.md",
            )
        ]
    built = datetime.strptime(manifest["built_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    age = now - built
    if age > SNAPSHOT_MAX_AGE:
        hours = int(age.total_seconds() // 3600)
        return [
            Finding(
                "snapshot-stale",
                "The public snapshot is stale",
                f"It was built {built:%Y-%m-%d %H:%M} UTC, {hours} hours ago, and the public demo shows "
                f"data that old. The limit is {int(SNAPSHOT_MAX_AGE.total_seconds() // 3600)} hours.",
                "snapshot-stale.md",
            )
        ]
    return []


# ---- tomorrow's forecast ----


def tomorrow(now: datetime, zone: str) -> date:
    return now.astimezone(ZoneInfo(zone)).date() + timedelta(days=1)


def local_hours(day: date, zone: str) -> int:
    """23, 24 or 25: the length of a local day, which a clock change moves."""
    tz = ZoneInfo(zone)
    start = datetime.combine(day, time(), tz).astimezone(UTC)
    end = datetime.combine(day + timedelta(days=1), time(), tz).astimezone(UTC)
    return round((end - start).total_seconds() / 3600)


def check_forecast(forecast: pd.DataFrame, zones: dict[str, str], now: datetime) -> list[Finding]:
    missing, fallback = [], []
    early = now.time() < FORECAST_DEADLINE
    for region, zone in zones.items():
        day = tomorrow(now, zone)
        days = pd.to_datetime(forecast["local_date"]).dt.date
        rows = forecast[(forecast["region_code"] == region) & (days == day)]
        want = local_hours(day, zone)
        if len(rows) != want:
            missing.append(f"{region}: {len(rows)} of {want} hours for {day}")
        elif (rows["method"] != "model").any():
            fallback.append(f"{region}: {', '.join(sorted(set(rows['method'])))} for {day}")
    found = []
    if missing:
        found.append(
            Finding(
                "forecast-missing",
                "Tomorrow's forecast is not out",
                "The published snapshot has no complete forecast for tomorrow's local day in: "
                + "; ".join(missing)
                + f". It is due by {clock(FORECAST_DEADLINE)}.",
                "forecast-missing.md",
                alert=not early,
            )
        )
    if fallback:
        found.append(
            Finding(
                "fallback-used",
                "A fallback forecast was published",
                "The model did not score these regions, so the naive fallback is shown: "
                + "; ".join(fallback)
                + ". The failed gate check is in the run of the daily job (ops.dq_result).",
                "fallback-used.md",
            )
        )
    return found


# ---- data quality and model error ----


def check_quarantine(quarantine: pd.DataFrame, demand_daily: pd.DataFrame) -> list[Finding]:
    """Rows set aside against rows kept, as the published tables show them, with demand hours as the base.
    Nothing is blocked at this limit: the gate's blocking rules have their own alert (a fallback forecast)."""
    set_aside, kept = int(quarantine["rows"].sum()), int(demand_daily["hours"].sum())
    total = set_aside + kept
    share = 100 * set_aside / total if total else 0.0
    if share <= QUARANTINE_LIMIT_PCT:
        return []
    reasons = quarantine.groupby("reason")["rows"].sum().nlargest(3)
    top = "; ".join(f"{reason}: {int(rows):,}" for reason, rows in reasons.items())
    return [
        Finding(
            "quarantine-high",
            "Too many rows were set aside",
            f"{set_aside:,} rows are in quarantine, {share:.2f}% of demand rows, over the "
            f"{QUARANTINE_LIMIT_PCT:g}% limit. Most common: {top}.",
            "quality-gate-blocked.md",
        )
    ]


def load_reference(path: Path = REFERENCE) -> dict[str, float]:
    wape = json.loads(path.read_text(encoding="utf-8"))["wape_pct"]
    return {region: float(value) for region, value in wape.items()}


def check_accuracy(accuracy: pd.DataFrame, reference: dict[str, float], now: datetime) -> list[Finding]:
    """The two model triggers of the document: 14-day error against the backtest and 30-day coverage of
    P10 to P90. A region with too few scored days is left out and said so: a few days prove nothing."""
    model = accuracy[accuracy["source"] == "model"]
    today = pd.Timestamp(now.date())
    worse, off, waiting = [], [], []
    for region, base in sorted(reference.items()):
        mine = model[model["region_code"] == region]
        recent = mine[mine["local_date"] > today - pd.Timedelta(days=ERROR_DAYS)]
        if recent["local_date"].nunique() < ERROR_MIN_DAYS:
            waiting.append(region)
        else:
            wape = 100 * recent["abs_error_mwh"].sum() / recent["actual_mwh"].sum()
            if wape > ERROR_FACTOR * base:
                worse.append(f"{region}: {wape:.1f}% against {base:.1f}% in the backtest")
        month = mine[mine["local_date"] > today - pd.Timedelta(days=COVERAGE_DAYS)]
        if month["local_date"].nunique() >= COVERAGE_MIN_DAYS and month["hours"].sum() > 0:
            inside = round(100 * month["hours_in_range"].sum() / month["hours"].sum(), 1)  # not 90.000000001
            if not COVERAGE_RANGE[0] <= inside <= COVERAGE_RANGE[1]:
                off.append(f"{region}: {inside:.0f}% of hours inside the range")
    found = []
    if worse:
        found.append(
            Finding(
                "model-error",
                "The model's error is above its backtest",
                f"The last {ERROR_DAYS} days ran above {ERROR_FACTOR:g} times the backtest error: "
                + "; ".join(worse)
                + ".",
                "model-error.md",
            )
        )
    if off:
        found.append(
            Finding(
                "model-coverage",
                "The forecast range no longer holds 80%",
                f"Over {COVERAGE_DAYS} days the share of hours inside P10 to P90 is outside "
                f"{COVERAGE_RANGE[0]:g}% to {COVERAGE_RANGE[1]:g}%: " + "; ".join(off) + ".",
                "model-error.md",
            )
        )
    if waiting:
        found.append(
            Finding(
                "model-waiting",
                "Not enough scored days to judge the model yet",
                f"Fewer than {ERROR_MIN_DAYS} scored days in the last {ERROR_DAYS}: {', '.join(waiting)}.",
                alert=False,
            )
        )
    return found


# ---- the public app ----


def healthy(code: int, body: str) -> bool:
    """Streamlit answers "ok". Streamlit Community Cloud's proxy answers the health path with its own page
    instead, so a page counts too: the address is open and answering, though nothing can be seen inside the
    app from here."""
    text = body.strip()
    page = text[:15].lower().startswith(("<!doctype html", "<html"))
    return code == 200 and (text == "ok" or page)


def check_app(url: str, get: Callable[[str], tuple[int, str]]) -> list[Finding]:
    """Does the public address answer, with no login, and say it is healthy?"""
    base = url.rstrip("/")
    problems = []
    for path, test in (
        ("/_stcore/health", healthy),
        ("/", lambda code, body: code == 200),
    ):
        try:
            code, body = get(base + path)
        except Exception as error:  # a refused connection, a timeout, a bad certificate
            problems.append(f"{path}: {type(error).__name__}")
            continue
        if not test(code, body):
            problems.append(f"{path}: answered {code}")
    if not problems:
        return []
    return [
        Finding(
            "app-down",
            "The public app does not answer",
            f"{base} was asked with no login and failed: {'; '.join(problems)}. It may be asleep or down.",
            "public-app-down.md",
        )
    ]
