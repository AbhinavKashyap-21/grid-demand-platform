"""Dashboard over a snapshot of the gold tables.

    python scripts/snapshot.py
    streamlit run app/streamlit_app.py
"""

import csv
import html
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from grid.dashboard import (  # noqa: E402
    SOURCE_NAMES,
    accuracy_summary,
    day_curves,
    forecast_window,
    generation_mix,
    newest_demand,
    overview,
    stale_regions,
)

SNAPSHOT = ROOT / "data" / "snapshot"
WEB = ROOT / "app" / "web"
# Chart colours for each mode. The series order is fixed, so a fuel or source keeps its colour.
LIGHT = {"template": "plotly_white", "text": "#101b34", "rule": "#d5dbe6", "zero": "#8994ab",
         "gap": "#f3f5f8",
         "series": ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#9c9c9c"]}
DARK = {"template": "plotly_dark", "text": "#f2f2f2", "rule": "#262626", "zero": "#555555",
        "gap": "#000000",
        "series": ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#7c7c7c"]}
FUELS = ("Natural gas", "Coal", "Nuclear", "Wind", "Solar", "Hydro", "Battery storage", "Other")
SHORT_NAMES = {"ERCO": "Texas", "CISO": "California", "PJM": "PJM", "MISO": "Midcontinent",
               "NYIS": "New York"}
TABLES = ("demand_daily", "demand_recent", "forecast", "weather", "generation_monthly", "accuracy",
          "quarantine")


@st.cache_data(ttl=600)
def load(name: str) -> pd.DataFrame:
    return pd.read_parquet(SNAPSHOT / f"{name}.parquet")


@st.cache_data
def regions() -> dict[str, dict]:
    with (ROOT / "seeds" / "regions.csv").open(encoding="utf-8", newline="") as handle:
        return {row["region_code"]: row for row in csv.DictReader(handle)}


def look() -> dict:
    return DARK if st.session_state.get("dark") else LIGHT


def mode_switch() -> None:
    """The Dark switch in the top corner. The address keeps the choice, so a reload keeps it too."""
    if "dark" not in st.session_state:
        st.session_state["dark"] = st.query_params.get("dark") == "1"
    with st.container(key="mode"):
        dark = st.toggle("Dark", key="dark")
    if dark:
        st.query_params["dark"] = "1"
        st.html(WEB / "dark.css")
    else:
        st.query_params.pop("dark", None)


def cell(value) -> str:
    if pd.isna(value):
        return ""
    if isinstance(value, pd.Timestamp):
        return f"{value:%b %Y}"
    if isinstance(value, float) and not value.is_integer():
        return f"{value:,.2f}"
    return f"{value:,.0f}" if isinstance(value, int | float) else str(value)


def table(frame: pd.DataFrame) -> None:
    """A data table. Streamlit's own grid cannot be repainted, so the dark mode draws plain HTML."""
    if not st.session_state.get("dark"):
        st.dataframe(frame, hide_index=True)
        return
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in frame.columns)
    body = "".join("<tr>" + "".join(f"<td>{html.escape(cell(v))}</td>" for v in row) + "</tr>"
                   for row in frame.itertuples(index=False))
    st.html(f"<div class='scroll'><table class='plain'><tr>{head}</tr>{body}</table></div>")


def component(page: str, data: dict, height: int) -> None:
    """One of the pages in app/web/, with the shared style, script and its data written into it."""
    text = (WEB / f"{page}.html").read_text(encoding="utf-8")
    text = text.replace("/*CSS*/", (WEB / "stage.css").read_text(encoding="utf-8"))
    text = text.replace("/*COMMON*/", (WEB / "common.js").read_text(encoding="utf-8"))
    data = {**data, "dark": bool(st.session_state.get("dark"))}
    # "<" is escaped so that no value can close the script tag.
    text = text.replace("__DATA__", json.dumps(data, allow_nan=False).replace("<", "\\u003c"))
    components.html(text, height=height)


def choice(label: str, options: list, key: str, default=None, format_func=str):
    """A row of buttons that always has one selected, and keeps it when you change page."""
    fallback = options[0] if default is None else default
    kept = st.session_state.get(f"kept_{key}", fallback)
    picked = st.segmented_control(label, options, default=kept if kept in options else fallback,
                                  format_func=format_func, key=key, label_visibility="collapsed")
    picked = kept if picked is None else picked
    st.session_state[f"kept_{key}"] = picked
    return picked


def pick_region() -> str:
    return choice("Region", list(regions()), "region", format_func=SHORT_NAMES.get)


def show(figure: go.Figure, title: str, y_title: str, key: str) -> None:
    theme = look()
    figure.update_layout(title=title, yaxis_title=y_title, hovermode="x unified", template=theme["template"],
                         font={"family": "Barlow, sans-serif", "size": 13, "color": theme["text"]},
                         title_font={"family": "Barlow Semi Condensed, sans-serif", "size": 18},
                         paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                         legend={"orientation": "h", "y": -0.2}, margin={"t": 60, "l": 10, "r": 10})
    figure.update_xaxes(gridcolor=theme["rule"])
    figure.update_yaxes(gridcolor=theme["rule"], zerolinecolor=theme["zero"])
    # A new key for each selection makes a new element, so the chart draws itself again.
    with st.container(key=f"{key}-{theme['template']}"):
        st.plotly_chart(figure, config={"displayModeBar": False}, theme=None)


def overview_page() -> None:
    zones = {code: row["timezone"] for code, row in regions().items()}
    forecast = load("forecast")
    table = overview(forecast, load("demand_daily"), zones)
    if table.empty:
        st.warning("No forecast has been stored yet.")
        return
    day = table["day"].max()
    ahead = (day.date() - datetime.now(UTC).date()).days
    if table["day"].min().date() <= datetime.now(UTC).date():
        st.warning("There is no forecast for tomorrow yet. The newest stored forecast is shown.")
    if (table["method"] != "model").any():
        st.warning("Fallback in use: some regions show a simple copy of earlier demand, not the model.")
    curves = day_curves(table, forecast, load("weather"), zones)
    for curve in curves:
        curve["name"] = regions()[curve["code"]]["region_name"]
        curve["short"] = SHORT_NAMES[curve["code"]]
    changes = [abs(c["change"]) if c["change"] is not None else -1 for c in curves]
    start = changes.index(max(changes))
    title = f"{day:%A} {day.day} {day:%B} on the grid"
    summary = "Select a region to see its day."
    if changes[start] >= 0:
        notable = curves[start]
        side = "above" if notable["change"] >= 0 else "below"
        summary = (f"{notable['name']} is furthest from normal, with a peak {changes[start]:.1f}% {side} "
                   f"its 28-day average. {summary}")
    if ahead == 1:
        title = f"Tomorrow on the grid, {day:%a} {day.day} {day:%b}"
    component("overview", {"title": title, "summary": summary, "start": start, "regions": curves}, 1000)


def forecast_page() -> None:
    st.title("Hourly forecast")
    code = pick_region()
    zone = regions()[code]["timezone"]
    forecast = load("forecast")
    ours = forecast[forecast["region_code"] == code]
    if ours.empty:
        st.warning("No forecast has been stored for this region.")
        return
    days = sorted(ours["local_date"].unique(), reverse=True)
    day = days[0] if len(days) == 1 else st.selectbox(
        "Forecast day", days, format_func=lambda d: f"{pd.Timestamp(d):%d %b %Y}")
    rows = ours[ours["local_date"] == day].sort_values("ts_utc")
    if (rows["method"] != "model").any():
        st.warning("A data check failed, so this day shows a simple copy of earlier demand, not the model.")
    window = forecast_window(forecast, load("demand_recent"), code, day, zone)
    window.update(
        title=f"{regions()[code]['region_name']}, {pd.Timestamp(day):%A} {pd.Timestamp(day).day} "
              f"{pd.Timestamp(day):%B}",
        zone=zone,
        note=f"Forecast uses data up to {rows['issued_at'].max():%d %b %H:%M} UTC. "
             "What drove the forecast is not available yet.",
    )
    component("forecast", window, 560)
    with st.expander("Table"):
        local = rows["ts_utc"].dt.tz_convert(zone).dt.strftime("%H:%M")
        hours = rows.assign(local_time=local)[["local_time", "p10_mwh", "p50_mwh", "p90_mwh"]]
        table(hours.round().rename(columns={"local_time": "Local time", "p10_mwh": "Low (P10)",
                                            "p50_mwh": "Forecast (P50)", "p90_mwh": "High (P90)"}))


def history_page() -> None:
    st.title("History")
    code = pick_region()
    years = choice("Years back", [1, 2, 4, 8], "years", default=2,
                   format_func=lambda n: f"{n} year{'s' if n > 1 else ''}")
    since = (pd.Timestamp.now().normalize() - pd.DateOffset(years=years)).replace(day=1)
    daily = load("demand_daily")
    daily = daily[(daily["region_code"] == code) & (daily["local_date"] >= since)
                  & (daily["hours"] >= 23)].sort_values("local_date")
    figure = go.Figure(go.Scatter(x=daily["local_date"], y=daily["peak_mwh"],
                                  line={"color": look()["series"][0], "width": 1.2},
                                  name="Daily peak", hovertemplate="%{y:,.0f}"))
    figure.update_yaxes(range=[daily["peak_mwh"].min() * 0.9, daily["peak_mwh"].max() * 1.05])
    show(figure, "Daily peak demand", "MWh in the peak hour", f"trend-peak-{code}-{years}")
    mix = generation_mix(load("generation_monthly"), code, since)
    figure = go.Figure()
    for fuel, colour in zip(FUELS, look()["series"], strict=True):
        part = mix[mix["fuel"] == fuel]
        if not part.empty:
            figure.add_bar(x=part["month"], y=part["mwh"] / 1000, name=fuel, marker_color=colour,
                           marker_line={"width": 0.5, "color": look()["gap"]}, hovertemplate="%{y:,.0f}")
    figure.update_layout(barmode="relative")
    show(figure, "Generation by fuel, per month (the current month is partial)", "GWh",
         f"trend-mix-{code}-{years}")
    with st.expander("Table"):
        wide = mix.pivot(index="month", columns="fuel", values="mwh").round().reset_index()
        table(wide.rename(columns={"month": "Month"}))


def accuracy_page() -> None:
    st.title("Forecast accuracy")
    days = choice("Window", [30, 90, 365], "window", default=90, format_func=lambda n: f"Last {n} days")
    since = pd.Timestamp.now().normalize() - pd.Timedelta(days=days)
    summary = accuracy_summary(load("accuracy"), since)
    st.write("Error is the sum of absolute errors divided by actual demand (WAPE). Lower is better.")
    if "model" not in set(summary["source"]):
        st.info("This model has no scored days yet. A forecast is scored once actual demand arrives.")
    figure = go.Figure()
    for source, colour in zip(SOURCE_NAMES, look()["series"], strict=False):
        part = summary[summary["source"] == source]
        if not part.empty:
            names = part["region_code"].map(SHORT_NAMES)
            figure.add_bar(x=names, y=part["wape_pct"], name=SOURCE_NAMES[source],
                           marker_color=colour, text=part["wape_pct"].map("{:.1f}".format),
                           textposition="outside", hovertemplate="%{y:.2f}%")
    figure.update_layout(barmode="group", bargroupgap=0.08)
    show(figure, f"Error over the last {days} days", "WAPE %", f"bars-{days}")
    st.caption("The model is scored only on days it forecast ahead, so its days can differ from the others.")
    with st.expander("Table"):
        named = summary.assign(region_code=summary["region_code"].map(SHORT_NAMES),
                               source=summary["source"].map(SOURCE_NAMES))
        table(named[["region_code", "source", "wape_pct", "days"]].rename(columns={
            "region_code": "Region", "source": "Source", "wape_pct": "Error %", "days": "Days"}))


def health_page() -> None:
    st.title("Data health")
    newest = newest_demand(load("demand_recent"))
    old = set(stale_regions(load("demand_recent"), list(regions()), pd.Timestamp.now(tz="UTC")))
    forecast = load("forecast")
    rows = []
    for code, region in regions().items():
        ours = forecast[forecast["region_code"] == code]
        last = ours.loc[ours["ts_utc"].idxmax()] if not ours.empty else None
        state = "old" if code in old else "current"
        cells = [
            region["region_name"],
            f"{newest[code]:%d %b %H:%M}" if code in newest else "none",
            f"{last['local_date']:%d %b}" if last is not None else "none",
            last["method"] if last is not None else "",
            (last["model_version"] or "") if last is not None else "",
        ]
        first, *rest = [html.escape(str(c)) for c in cells]
        badge = f"<td class='state {state}'>{state.title()}</td>"
        rows.append(f"<tr><td>{first}</td>{badge}" + "".join(f"<td>{c}</td>" for c in rest) + "</tr>")
    head = ["Region", "Data", "Demand up to (UTC)", "Newest forecast day", "Method", "Model version"]
    st.html("<table class='plain'><tr>" + "".join(f"<th>{h}</th>" for h in head) + "</tr>"
            + "".join(rows) + "</table>")
    st.subheader("Rows set aside as bad data")
    bad = load("quarantine")
    table(bad.assign(region_code=bad["region_code"].map(SHORT_NAMES)).rename(
        columns={"region_code": "Region", "reason": "Reason", "rows": "Rows"}))
    st.caption("Pipeline run history and check results are not recorded in tables yet.")


def main() -> None:
    st.set_page_config(page_title="Grid Demand", layout="wide")
    st.html(WEB / "app.css")
    if not all((SNAPSHOT / f"{name}.parquet").exists() for name in TABLES):
        st.error("No data yet. Run: python scripts/snapshot.py")
        st.stop()
    page = st.navigation([
        st.Page(overview_page, title="Overview", url_path="overview", default=True),
        st.Page(forecast_page, title="Forecast", url_path="forecast"),
        st.Page(history_page, title="History", url_path="history"),
        st.Page(accuracy_page, title="Accuracy", url_path="accuracy"),
        st.Page(health_page, title="Data health", url_path="health"),
    ], position="top")
    mode_switch()
    stale = stale_regions(load("demand_recent"), list(regions()), pd.Timestamp.now(tz="UTC"))
    if stale:
        st.error(f"Data is more than 24 hours old for: {', '.join(stale)}.")
    page.run()
    taken = datetime.fromtimestamp((SNAPSHOT / "quarantine.parquet").stat().st_mtime, UTC)
    st.divider()
    st.caption(f"Snapshot taken {taken:%d %b %Y %H:%M} UTC. Demand and generation: U.S. Energy Information "
               "Administration (EIA). Weather: Open-Meteo.com (CC BY 4.0).")


main()
