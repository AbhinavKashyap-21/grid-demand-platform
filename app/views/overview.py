from datetime import UTC, datetime

import streamlit as st
import theme
import ui

from grid.dashboard import (
    RISK_LABELS,
    biggest_gap,
    daily_summary,
    day_curves,
    overview,
    peak_risk,
)


def risk_text(risk: dict) -> dict:
    """The badge for one region: its level, what it says and the figures behind it."""
    if risk["level"] == "unknown":
        return {"level": "unknown", "label": "", "detail": ""}
    detail = (f"Highest daily peak in the past 12 months {ui.amount(risk['year_high'])}; "
              f"in all loaded history {ui.amount(risk['all_time'])}")
    label = RISK_LABELS.get(risk["level"]) or f"{risk['below_pct']:.0f}% below the 12-month high"
    return {"level": risk["level"], "label": label, "detail": detail}


def largest_disagreement(forecast, recent, table) -> dict | None:
    """Across regions, the forecast hour where this model and the grid operator differ most."""
    found = None
    for row in table.itertuples():
        ours = forecast[(forecast["region_code"] == row.region_code) & (forecast["local_date"] == row.day)]
        theirs = recent.loc[recent["region_code"] == row.region_code, ["ts_utc", "operator_forecast_mwh"]]
        both = ours.merge(theirs, on="ts_utc").dropna(subset=["p50_mwh", "operator_forecast_mwh"])
        gap = biggest_gap(list(both["p50_mwh"]), list(both["operator_forecast_mwh"]))
        if gap and (found is None or abs(gap[1]) > abs(found["pct"])):
            hour = both["ts_utc"].iloc[gap[0]].tz_convert(ui.zones()[row.region_code])
            found = {"name": theme.SHORT[row.region_code], "time": f"{hour:%H:%M}", "pct": gap[1]}
    return found


def page() -> None:
    forecast, recent = ui.load("forecast"), ui.load("demand_recent")
    table = overview(forecast, ui.load("demand_daily"), ui.zones())
    if table.empty:
        ui.title("Tomorrow on the grid", "How much power will each region need?")
        ui.empty("No forecast has been stored yet", "Run the forecast job, then take a new snapshot.")
        return
    day = table["day"].max()
    today = datetime.now(UTC).date()
    if table["day"].min().date() <= today:
        st.warning("There is no forecast for tomorrow yet. The newest stored forecast is shown.")
    if (table["method"] != "model").any():
        st.warning("Fallback in use: some regions show a simple copy of earlier demand, not the model.")
    curves = day_curves(table, forecast, ui.load("weather"), ui.zones())
    risks = peak_risk(table, ui.load("demand_daily"))
    accents = theme.ACCENTS[ui.mode()]
    for curve in curves:
        code = curve["code"]
        curve.update(name=theme.FULL[code], short=theme.SHORT[code], accent=accents[code],
                     risk=risk_text(risks[code]))
    codes = [c["code"] for c in curves]
    changes = [abs(c["change"]) if c["change"] is not None else -1 for c in curves]
    kept = st.session_state.get("kept_region")
    start = codes.index(kept) if kept in codes else changes.index(max(changes))
    said = daily_summary([{"name": c["short"], "change": c["change"], "risk": c["risk"]["level"]}
                          for c in curves], largest_disagreement(forecast, recent, table))
    title = f"{day:%A} {day.day} {day:%B} on the grid"
    if (day.date() - today).days == 1:
        title = f"Tomorrow on the grid, {day:%a}\u00a0{day.day}\u00a0{day:%b}"  # the date wraps as one
    ui.component("overview", {"title": title, "summary": " ".join(said), "start": start, "regions": curves,
                              "glossary": ui.GLOSSARY, "animate": fresh()}, 1100)


def fresh() -> bool:
    """Whether to play the entrance: not when only the region in the address changed."""
    seen = (ui.mode(), ui.unit(), ui.utc())
    first = st.session_state.get("overview_seen") != seen or st.session_state.get("last_page") != "overview"
    st.session_state["overview_seen"] = seen
    return first
