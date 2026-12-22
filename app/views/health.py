import html

import pandas as pd
import streamlit as st
import theme
import ui

from grid.dashboard import age, daily_health, newest_demand, stale_regions


def page() -> None:
    ui.title("Data health", "Is the data current and complete?")
    recent, forecast = ui.load("demand_recent"), ui.load("forecast")
    cards(recent, forecast)
    bad_rows()
    last_30_days(recent)
    ui.section("Pipeline runs")
    ui.empty("Pipeline run history is not recorded yet", "Check results are not stored in tables either.")


def cards(recent: pd.DataFrame, forecast: pd.DataFrame) -> None:
    newest = newest_demand(recent)
    now = pd.Timestamp.now(tz="UTC")
    old = set(stale_regions(recent, list(theme.REGIONS), now))
    latest = {code: forecast[forecast["region_code"] == code] for code in theme.REGIONS}
    latest = {code: rows.loc[rows["ts_utc"].idxmax()] for code, rows in latest.items() if not rows.empty}
    made = {(row["method"], row["model_version"] or "") for row in latest.values()}
    out = []
    for code in theme.REGIONS:
        if code in newest:
            exact = f"Demand up to {newest[code]:%d %b %H:%M} UTC"
            updated = (f"<p><span title='{exact}' tabindex='0' aria-label='{exact}'>Updated "
                       f"<b>{age(newest[code], now)}</b></span></p>")
        else:
            updated = "<p>No demand loaded</p>"
        row = latest.get(code)
        ahead, how = "<p>No forecast stored</p>", ""
        if row is not None:
            ahead = f"<p>Newest forecast day <b>{row['local_date']:%d %b}</b></p>"
            if len(made) > 1:
                method, version = str(row["method"]), str(row["model_version"] or "none")
                how = f"<p>{html.escape(method)}, version {html.escape(version)}</p>"
        state = "old" if code in old else "current"
        accent = theme.ACCENTS[ui.mode()][code]
        heading = f"<h3><i class='accent' style='background:{accent}'></i>{theme.FULL[code]}</h3>"
        out.append(f"<div class='card'>{heading}<div class='state {state}'>{state.title()}</div>"
                   f"{updated}{ahead}{how}</div>")
    st.html(f"<div class='cards'>{''.join(out)}</div>")
    note = f"Snapshot taken {ui.snapshot_time():%d %b %Y %H:%M} UTC."
    if len(made) == 1:
        method, version = next(iter(made))
        source = "the model" if method == "model" else f"the {method}"
        note = f"Every forecast comes from {source}, version {version or 'none'}. {note}"
    st.caption(note)


def bad_rows() -> None:
    ui.section("Rows set aside as bad data", "Rows the pipeline refused, over all loaded history")
    bad = ui.load("quarantine")
    if bad.empty:
        ui.empty("No rows have been set aside", "Every row passed the checks.")
        return
    order = bad["region_code"].map(list(theme.REGIONS).index)
    bad = bad.assign(order=order).sort_values(["order", "reason"])
    table = pd.DataFrame({"Region": bad["region_code"].map(theme.FULL), "Reason": bad["reason"],
                          "Rows": bad["rows"]})
    ui.data_table(table, "rows-set-aside", key="quarantine-table", bar="Rows")


def last_30_days(recent: pd.DataFrame) -> None:
    ui.section("The last 30 days", "Hours reported, and hours flagged suspect, on each local day")
    zones = ui.regions()
    rows = []
    for code in theme.REGIONS:
        days = daily_health(recent, code, zones[code]["timezone"])
        cells, gaps = [], 0
        for day in days.itertuples():
            gap = not day.partial and day.hours < 23
            gaps += gap
            kind = "suspect" if day.suspect else "gaps" if gap else "partial" if day.partial else ""
            said = f"{day.date:%a %d %b}: {day.hours} hours reported, {day.suspect} flagged suspect"
            if day.partial:
                said += " (part of the day only)"
            cells.append(f"<i class='{kind}' title='{said}'></i>")
        summary, span = "no data", f"{theme.SHORT[code]}: no data"
        if len(days):
            summary = f"{int(days['suspect'].sum())} suspect hours, {gaps} short days"
            first, last = days["date"].iloc[0], days["date"].iloc[-1]
            span = f"{theme.SHORT[code]}, {first:%d %b} to {last:%d %b}: {summary}"
        accent = theme.ACCENTS[ui.mode()][code]
        name = f"<i class='accent' style='background:{accent}'></i>{theme.SHORT[code]}"
        rows.append(f"<span class='name'>{name}</span><div class='cells' role='img' aria-label='{span}'>"
                    f"{''.join(cells)}</div><span>{summary}</span>")
    st.html(f"<div class='strips'>{''.join(rows)}</div>")
    st.html("<div class='key-row'><span><i style='background:var(--good)'></i>Complete</span>"
            "<span><i style='background:var(--bad)'></i>Hours missing</span>"
            "<span><i style='background:var(--warn)'></i>Hours flagged suspect</span>"
            "<span><i style='background:var(--good);opacity:.4'></i>Part of a day</span></div>")
    st.caption("When each row arrived, and on which day a row was set aside, are not recorded yet.")
