"""Pure helpers for the phase 0 data source checks."""

from datetime import UTC, datetime


def newest_hour_by_region(rows: list[dict]) -> dict[str, str]:
    """Latest EIA period label that has a value, per respondent."""
    newest: dict[str, str] = {}
    for row in rows:
        if row.get("value") is None:
            continue
        region, period = row["respondent"], row["period"]
        if period > newest.get(region, ""):
            newest[region] = period
    return newest


def hours_behind(period: str, now: datetime) -> float:
    """Hours between an EIA UTC period label such as 2026-12-21T05 and now."""
    label = datetime.strptime(period, "%Y-%m-%dT%H").replace(tzinfo=UTC)
    return (now - label).total_seconds() / 3600


def missing_hours(times: list[str], values: list, wanted_day: str) -> int:
    """How many of the 24 UTC hours of wanted_day have no value."""
    filled = {t for t, v in zip(times, values, strict=True) if v is not None and t.startswith(wanted_day)}
    return 24 - len(filled)
