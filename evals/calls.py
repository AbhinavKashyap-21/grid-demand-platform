"""The tool call that answers each evaluation question, worked out from the question's wording.

The questions come from a fixed set of templates (evals/build.py), so each template maps to one call. The call
is used to check the tools against the frozen gold answers, and later to compare a planner's chosen calls.
"""

import calendar
import re
from datetime import date

NAMES = {
    "Texas (ERCOT)": "ERCO",
    "California (CAISO)": "CISO",
    "New York (NYISO)": "NYIS",
    "PJM": "PJM",
    "MISO": "MISO",
}
FUEL_CODES = {
    "natural gas": "NG",
    "coal": "COL",
    "nuclear": "NUC",
    "wind": "WND",
    "solar": "SUN",
    "hydro": "WAT",
}
MONTHS = list(calendar.month_name)[1:]
REGION = "(" + "|".join(re.escape(n) for n in NAMES) + ")"
MONTH_YEAR = "(" + "|".join(MONTHS) + r") (\d{4})"
TODAY, TOMORROW = "2026-12-22", "2026-12-23"


def month_range(name: str, year: str) -> tuple[str, str]:
    month = MONTHS.index(name) + 1
    return f"{year}-{month:02d}-01", f"{year}-{month:02d}-{calendar.monthrange(int(year), month)[1]:02d}"


def metric(names: list[str], **args) -> dict:
    return {"tool": "query_metrics", "args": {"metrics": names, **args}}


def ranking(name: str, start: str, end: str, higher: bool = True, **args) -> dict:
    return metric([name], group_by=["region"], start=start, end=end, order_by=name, descending=higher, **args)


def expected_call(q: dict) -> dict | None:
    """The call for one question, or None for questions that need no tool (refusals, explanations)."""
    text = q["question"]
    if m := re.fullmatch(f"What was peak demand in {REGION} .+\\?", text):
        return metric(["demand_peak_mwh"], regions=[NAMES[m[1]]], start=q["date"], end=q["date"])
    if m := re.fullmatch(
        f"What was the lowest hourly demand in {REGION} on \\w+ (\\d+) (\\w+) (\\d{{4}})\\?", text
    ):
        day = f"{m[4]}-{MONTHS.index(m[3]) + 1:02d}-{int(m[2]):02d}"
        return metric(["demand_min_mwh"], regions=[NAMES[m[1]]], start=day, end=day)
    if m := re.fullmatch(f"What was the average hourly demand in {REGION} in {MONTH_YEAR}\\?", text):
        start, end = month_range(m[2], m[3])
        return metric(["demand_avg_mwh"], regions=[NAMES[m[1]]], start=start, end=end)
    if m := re.fullmatch(f"How much electricity did {REGION} use in total in {MONTH_YEAR}\\?", text):
        start, end = month_range(m[2], m[3])
        return metric(["demand_total_mwh"], regions=[NAMES[m[1]]], start=start, end=end)
    if m := re.fullmatch(f"What was the highest hourly demand in {REGION} during (\\d{{4}})\\?", text):
        return metric(["demand_peak_mwh"], regions=[NAMES[m[1]]], start=f"{m[2]}-01-01", end=f"{m[2]}-12-31")
    if m := re.fullmatch(f"How much ([a-z ]+) generation did {REGION} have in {MONTH_YEAR}\\?", text):
        start, end = month_range(m[3], m[4])
        return metric(
            ["generation_mwh"], regions=[NAMES[m[2]]], fuels=[FUEL_CODES[m[1]]], start=start, end=end
        )
    if m := re.fullmatch(r"Which region used the (most|least) electricity in (\d{4})\?", text):
        return ranking("demand_total_mwh", f"{m[2]}-01-01", f"{m[2]}-12-31", m[1] == "most")
    if m := re.fullmatch(r"Which region had the highest single-hour demand in (\d{4})\?", text):
        return ranking("demand_peak_mwh", f"{m[1]}-01-01", f"{m[1]}-12-31")
    if m := re.fullmatch(
        r"Which region's electricity use grew the (most|least) from (\d{4}) to (\d{4})\?", text
    ):
        return metric(
            ["demand_total_mwh"],
            group_by=["region"],
            compare_years=[int(m[2]), int(m[3])],
            order_by="change_pct",
            descending=m[1] == "most",
        )
    if m := re.fullmatch(f"Was average hourly demand higher in {REGION} or {REGION} in 2025\\?", text):
        return metric(
            ["demand_avg_mwh"],
            group_by=["region"],
            regions=[NAMES[m[1]], NAMES[m[2]]],
            start="2025-01-01",
            end="2025-12-31",
            order_by="demand_avg_mwh",
            descending=True,
        )
    if m := re.fullmatch(
        r"Which region got the largest share of its electricity from renewable sources in (.+)\?", text
    ):
        if m[1].isdigit():
            return ranking("renewable_share_pct", f"{m[1]}-01-01", f"{m[1]}-12-31")
        month, year = m[1].split()
        return ranking("renewable_share_pct", *month_range(month, year))
    if m := re.fullmatch(f"Which region had the highest average hourly demand in {MONTH_YEAR}\\?", text):
        return ranking("demand_avg_mwh", *month_range(m[1], m[2]))
    if m := re.match(f"How has ([a-z ]+)'s share of generation in {REGION} changed", text):
        return metric(
            ["fuel_share_pct"],
            fuels=[FUEL_CODES[m[1]]],
            regions=[NAMES[m[2]]],
            group_by=["year"],
            start="2022-01-01",
            end="2025-12-31",
        )
    if m := re.fullmatch(f"What is tomorrow's peak in {REGION}, and how sure are you\\?", text):
        return {"tool": "get_forecast", "args": {"region": NAMES[m[1]], "local_date": TOMORROW}}
    if m := re.fullmatch(f"At what hour tomorrow is demand in {REGION} expected to peak\\?", text):
        return {"tool": "get_forecast", "args": {"region": NAMES[m[1]], "local_date": TOMORROW}}
    if m := re.fullmatch(f"What is the average hourly demand expected in {REGION} today\\?", text):
        return {"tool": "get_forecast", "args": {"region": NAMES[m[1]], "local_date": TODAY}}
    return None


assert date.fromisoformat(TODAY) < date.fromisoformat(TOMORROW)
