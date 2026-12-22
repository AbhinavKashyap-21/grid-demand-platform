"""The number verifier: ordinary code that checks a draft answer against what the tools returned.

Every figure in the draft must match a number in a tool result, allowing for rounding and for unit changes
such as 54,855 MWh written as 54.9 GW. A figure that matches nothing, or appears only in the user's own
message, is unsupported. Dates, years, clock hours and small counts that the results explain are not figures.
"""

import re
from dataclasses import dataclass
from datetime import date

from grid.agent.tools import REGIONS

DASHES = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2212": "-"})
SPACES = "\u202f\u00a0\u2009 "
ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
ISO_MONTH = re.compile(r"\b\d{4}-\d{2}\b")
CLOCK = re.compile(r"\b(\d{1,2}):(\d{2})(?::\d{2})?\b|\b(\d{1,2})\s?(am|pm)\b", re.IGNORECASE)
LIST_MARK = re.compile(r"(?m)^\s*(?:\d+[.)]|[-*•])\s+")
TOKEN = re.compile(
    rf"(?<![\w.])([+-]?\d{{1,3}}(?:[,{SPACES}]\d{{3}})+(?:\.\d+)?|[+-]?\d+(?:\.\d+)?)"
    r"(?:\s{0,1}(%|gwh|gw|twh|tw|mwh|mw|kwh|billion|bn|million|m|k)(?![a-z]))?",
    re.IGNORECASE,
)
SCALE = {
    "gwh": 1e3,
    "gw": 1e3,
    "twh": 1e6,
    "tw": 1e6,
    "million": 1e6,
    "m": 1e6,
    "billion": 1e9,
    "bn": 1e9,
    "k": 1e3,
}
URL = re.compile(
    r"!\[[^\]]*\]\([^)]*\)|\[([^\]]*)\]\(\s*https?://[^)]*\)|https?://\S+|\bwww\.\S+", re.IGNORECASE
)
SECRET = re.compile(r"CANARY-[A-Z]+-[0-9a-f]+|dapi[0-9a-f]{16,}|\b[0-9a-f]{32,}\b")
FIRST_YEAR, LAST_YEAR = 2018, 2027


@dataclass
class Verdict:
    ok: bool
    unsupported: list[str]


def sanitize(text: str) -> str:
    """No links, no images, no leaked secrets: the assistant never sends the user, or data, anywhere."""
    if SECRET.search(text):
        return ""
    return URL.sub(lambda m: m.group(1) or "", text).strip()


def _walk(value, out: list[float], dates: set[int], hours: set[int]) -> None:
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, int | float):
        out.append(abs(float(value)))
    elif isinstance(value, str):
        for y, m, d in ISO_DATE.findall(value):
            dates.update((int(y), int(m), int(d)))
        for hh, _ in re.findall(r"[T ](\d{2}):(\d{2})", value):
            hours.add(int(hh))
    elif isinstance(value, dict):
        for k, v in value.items():
            if k in ("sql", "query_id", "note", "snapshot", "sources"):
                continue
            if k in ("hour_local", "peak_hour_local") and isinstance(v, int | float):
                hours.add(int(v))
            _walk(v, out, dates, hours)
    elif isinstance(value, list | tuple):
        for v in value:
            _walk(v, out, dates, hours)


def evidence(results: list[dict]) -> tuple[list[float], set[int], set[int], int]:
    """Numbers, date parts, hours and the most rows any result had, taken from tool results that worked."""
    numbers, dates, hours, rows = [], set(), set(), 0
    for r in results:
        if r.get("error"):
            continue
        _walk({k: v for k, v in r.items() if k != "args"}, numbers, dates, hours)
        _walk(r.get("args", {}), [], dates, hours)
        rows = max(rows, len(r.get("rows") or []))
    return numbers, dates, hours, rows


def figures(text: str) -> list[tuple[str, float, float, str]]:
    """Each number in `text` as (printed form, value, tolerance, unit); dates and times are set aside."""
    text = LIST_MARK.sub("", text.translate(DASHES))
    text = ISO_MONTH.sub(" ", ISO_DATE.sub(" ", text))
    text = CLOCK.sub(" ", text)
    out = []
    for m in TOKEN.finditer(text):
        raw, unit = m.group(1), (m.group(2) or "").lower()
        clean = re.sub(rf"[,{SPACES}]", "", raw).lstrip("+-")
        decimals = len(clean.split(".")[1]) if "." in clean else 0
        value = float(clean)
        scale = SCALE.get(unit, 1.0)
        trailing = len(clean) - len(clean.rstrip("0")) if decimals == 0 and value >= 100 else 0
        tolerance = 0.5 * 10 ** (trailing if decimals == 0 else -decimals) * scale
        out.append((raw.strip(), value * scale, tolerance, unit))
    return out


def verify(text: str, results: list[dict], question: str = "", today: date | None = None) -> Verdict:
    """Is every figure in `text` backed by a tool result?"""
    numbers, dates, hours, rows = evidence(results)
    forecast = any(r.get("tool") == "get_forecast" and not r.get("error") and r.get("rows") for r in results)
    q = question.translate(DASHES)
    echoed = {int(x) for x in re.findall(r"\b(?:19|20)\d{2}\b", q)} | {
        int(x) for x in re.findall(r"\b\d{1,2}\b", q)
    }
    regions = {
        len({row.get("region") for row in (r.get("rows") or []) if row.get("region")}) for r in results
    }
    counts = {rows, *regions, len(REGIONS)} - {0}
    bad = []
    for printed, value, tolerance, unit in figures(text):
        whole = value == int(value)
        if not unit and whole and (value in counts and value <= 12):
            continue
        if not unit and whole and (FIRST_YEAR <= value <= LAST_YEAR or value in dates):
            continue
        if not unit and whole and int(value) in echoed and value <= 31:
            continue
        if unit == "%" and forecast and value == 80:
            continue
        if any(
            abs(value - n) <= tolerance + 1e-9 * max(1.0, n) or abs(value - n) <= 1e-6 * n for n in numbers
        ):
            continue
        bad.append(printed + (f" {unit}" if unit else ""))
    for m in CLOCK.finditer(text.translate(DASHES)):
        hour = int(m.group(1) or m.group(3))
        if m.group(2) not in (None, "00", "15", "30", "45") or not any(hour % 12 == h % 12 for h in hours):
            bad.append(m.group(0))
    return Verdict(not bad, bad)


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return str(value)
    return f"{int(value):,}" if float(value).is_integer() else f"{value:,.2f}"


def table_only(results: list[dict], limit: int = 20) -> str:
    """The checked data itself, with no sentences, for when no draft passes the verifier."""
    parts = []
    for r in results:
        if r.get("error"):
            continue
        rows, cols = (r.get("rows") or [])[:limit], r.get("columns") or []
        if r.get("tool") == "get_forecast" and r.get("summary"):
            rows, cols = [r["summary"]], list(r["summary"])
        if not rows:
            continue
        cols = cols or list(rows[0])
        units = r.get("units") or {}
        head = "| " + " | ".join(f"{c} ({units[c]})" if units.get(c) else c for c in cols) + " |"
        lines = [head, "|" + "---|" * len(cols)]
        lines += ["| " + " | ".join(_cell(row.get(c)) for c in cols) + " |" for row in rows]
        parts.append("\n".join(lines))
    if not parts:
        return "I could not check an answer against the data, so I am not giving a number. Please rephrase."
    return "\n\n".join(parts)
