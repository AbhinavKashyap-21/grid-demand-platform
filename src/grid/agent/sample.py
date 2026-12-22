"""The worked example the Ask page opens with: one real question, answered by the assistant's own forecast
tool and checked by its own number checker. The model is not called, so the opening costs no tokens and
never waits for an answer."""

from datetime import date, timedelta

from grid.agent.tools import Toolbox
from grid.agent.verifier import verify

HOURS = 12  # fewest hourly values a day needs to draw a curve worth showing


def clock(hour: int) -> str:
    """The hour that starts, as people say it: 20 is '8 PM', 0 is '12 AM'."""
    return f"{hour % 12 or 12} {'AM' if hour < 12 else 'PM'}"


def sample_answer(box: Toolbox, today: date, region: str, name: str, question: str) -> dict | None:
    """Tomorrow's forecast for one region, the sentence the assistant would say about it, and whether every
    number in that sentence is in the data. None when there is no model forecast for tomorrow: the opening
    then does not play, rather than show something that was not read from the data."""
    day = today + timedelta(days=1)
    result = box.call("get_forecast", {"region": region, "local_date": day.isoformat()})
    rows = result.get("rows") or []
    summary = result.get("summary") or {}
    if result.get("error") or len(rows) < HOURS or summary.get("fallback", True):
        return None
    p50 = [row["p50_mwh"] for row in rows]
    peak_at = next((i for i, row in enumerate(rows) if row["hour_local"] == summary["peak_hour_local"]), None)
    if peak_at is None or None in p50:
        return None
    peak, low, high = (round(summary[k]) for k in ("peak_p50_mwh", "peak_p10_mwh", "peak_p90_mwh"))
    answer = (
        f"Tomorrow's peak in {name} is expected at {clock(summary['peak_hour_local'])} local time, "
        f"at about {peak:,} MWh. The likely range is {low:,} to {high:,} MWh."
    )
    return {
        "question": question,
        "region": region,
        "name": name,
        "day": day.isoformat(),
        "day_label": f"{day:%a} {day.day} {day:%b}",
        "hours": [row["hour_local"] for row in rows],
        "p10": [row["p10_mwh"] for row in rows],
        "p50": p50,
        "p90": [row["p90_mwh"] for row in rows],
        "peak_index": peak_at,
        "peak": peak,
        "peak_label": clock(summary["peak_hour_local"]),
        "low": low,
        "high": high,
        "answer": answer,
        "checked": verify(answer, [result], question, today).ok,
        "sources": result["sources"],
    }
