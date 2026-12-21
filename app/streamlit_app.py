"""Dashboard over a snapshot of the gold tables.

    python scripts/snapshot.py
    streamlit run app/streamlit_app.py
"""

import csv
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from grid.dashboard import (  # noqa: E402
    SOURCE_NAMES,
    accuracy_summary,
    generation_mix,
    newest_demand,
    overview,
    stale_regions,
)

SNAPSHOT = ROOT / "data" / "snapshot"
BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
MAGENTA, GREEN, VIOLET, GREY, INK = "#ee7fac", "#008a17", "#6a4ce2", "#9c9c9c", "#1f1f1f"
FUEL_COLOURS = {"Natural gas": BLUE, "Coal": ORANGE, "Nuclear": AQUA, "Wind": YELLOW, "Solar": MAGENTA,
                "Hydro": GREEN, "Battery storage": VIOLET, "Other": GREY}
SOURCE_COLOURS = {"model": BLUE, "operator": ORANGE, "naive_48h": AQUA, "naive_168h": YELLOW}


@st.cache_data(ttl=600)
def load(name: str) -> pd.DataFrame:
    return pd.read_parquet(SNAPSHOT / f"{name}.parquet")


@st.cache_data
def regions() -> dict[str, dict]:
    with (ROOT / "seeds" / "regions.csv").open(encoding="utf-8", newline="") as handle:
        return {row["region_code"]: row for row in csv.DictReader(handle)}


def pick_region() -> str:
    return st.sidebar.selectbox("Region", list(regions()), format_func=lambda c: regions()[c]["region_name"])


def show(figure: go.Figure, title: str, y_title: str) -> None:
    figure.update_layout(title=title, yaxis_title=y_title, hovermode="x unified", template="plotly_white",
                         legend={"orientation": "h", "y": -0.2}, margin={"t": 60, "l": 10, "r": 10})
    st.plotly_chart(figure, config={"displayModeBar": False})


def overview_page() -> None:
    st.title("Tomorrow's peak demand")
    zones = {code: row["timezone"] for code, row in regions().items()}
    table = overview(load("forecast"), load("demand_daily"), zones)
    if table.empty:
        st.warning("No forecast has been stored yet.")
        return
    today = datetime.now(UTC).date()
    if table["day"].min().date() <= today:
        st.warning("There is no forecast for tomorrow yet. The newest stored forecast is shown.")
    if (table["method"] != "model").any():
        st.warning("Fallback in use: some regions show a simple copy of earlier demand, not the model.")
    for row in table.itertuples():
        st.subheader(regions()[row.region_code]["region_name"])
        left, middle, right = st.columns(3)
        left.metric(f"Peak on {row.day:%a %d %b}", f"{row.peak_mwh:,.0f} MWh",
                    f"{row.change_pct:+.1f}% vs 28-day average peak", delta_color="off")
        middle.metric("Peak hour starts (local)", f"{row.peak_time:%H:%M %Z}")
        spread = "not available" if pd.isna(row.low_mwh) else f"{row.low_mwh:,.0f} – {row.high_mwh:,.0f}"
        right.metric("80% range (MWh)", spread)
        st.caption(f"Forecast uses data up to {row.issued_at:%d %b %H:%M} UTC.")


def forecast_page() -> None:
    code = pick_region()
    zone = regions()[code]["timezone"]
    st.title("Hourly forecast")
    forecast = load("forecast")
    forecast = forecast[forecast["region_code"] == code].sort_values("ts_utc")
    if forecast.empty:
        st.warning("No forecast has been stored for this region.")
        return
    day = st.sidebar.selectbox("Forecast day", sorted(forecast["local_date"].unique(), reverse=True),
                               format_func=lambda d: f"{pd.Timestamp(d):%d %b %Y}")
    rows = forecast[forecast["local_date"] == day]
    if (rows["method"] != "model").any():
        st.warning("A data check failed, so this day shows a simple copy of earlier demand, not the model.")
    recent = load("demand_recent")
    recent = recent[(recent["region_code"] == code)
                    & (recent["ts_utc"] >= rows["ts_utc"].min() - pd.Timedelta(days=5))
                    & (recent["ts_utc"] <= rows["ts_utc"].max())].sort_values("ts_utc")

    def local(frame):
        return frame["ts_utc"].dt.tz_convert(zone).dt.tz_localize(None)

    figure = go.Figure()
    figure.add_scatter(x=local(rows), y=rows["p90_mwh"], line={"width": 0}, showlegend=False,
                       hovertemplate="%{y:,.0f}", name="High (P90)")
    figure.add_scatter(x=local(rows), y=rows["p10_mwh"], line={"width": 0}, fill="tonexty",
                       fillcolor="rgba(37,125,224,0.18)", name="80% range", hovertemplate="%{y:,.0f}")
    figure.add_scatter(x=local(rows), y=rows["p50_mwh"], line={"color": BLUE, "width": 2},
                       name="This model", hovertemplate="%{y:,.0f}")
    figure.add_scatter(x=local(recent), y=recent["demand_mwh"], line={"color": INK, "width": 2},
                       name="Actual demand", hovertemplate="%{y:,.0f}")
    figure.add_scatter(x=local(recent), y=recent["operator_forecast_mwh"],
                       line={"color": ORANGE, "width": 2, "dash": "dot"},
                       name="Grid operator's forecast (not ours)", hovertemplate="%{y:,.0f}")
    show(figure, f"{regions()[code]['region_name']}, local time ({zone})", "MWh per hour")
    st.caption(f"Forecast uses data up to {rows['issued_at'].max():%d %b %H:%M} UTC. "
               "What drove the forecast is not available yet.")
    with st.expander("Table"):
        st.dataframe(rows.assign(local_time=local(rows))[["local_time", "p10_mwh", "p50_mwh", "p90_mwh"]],
                     hide_index=True)


def history_page() -> None:
    code = pick_region()
    years = st.sidebar.slider("Years back", 1, 8, 2)
    since = (pd.Timestamp.now().normalize() - pd.DateOffset(years=years)).replace(day=1)
    st.title("History")
    daily = load("demand_daily")
    daily = daily[(daily["region_code"] == code) & (daily["local_date"] >= since)
                  & (daily["hours"] >= 23)].sort_values("local_date")
    figure = go.Figure(go.Scatter(x=daily["local_date"], y=daily["peak_mwh"],
                                  line={"color": BLUE, "width": 1},
                                  name="Daily peak", hovertemplate="%{y:,.0f}"))
    show(figure, "Daily peak demand", "MWh in the peak hour")
    mix = generation_mix(load("generation_monthly"), code, since)
    figure = go.Figure()
    for fuel, colour in FUEL_COLOURS.items():
        part = mix[mix["fuel"] == fuel]
        if not part.empty:
            figure.add_bar(x=part["month"], y=part["mwh"] / 1000, name=fuel, marker_color=colour,
                           marker_line={"width": 0.5, "color": "white"}, hovertemplate="%{y:,.0f}")
    figure.update_layout(barmode="relative")
    show(figure, "Generation by fuel, per month (the current month is partial)", "GWh")
    with st.expander("Table"):
        st.dataframe(mix.pivot(index="month", columns="fuel", values="mwh"))


def accuracy_page() -> None:
    days = st.sidebar.select_slider("Window (days)", [30, 90, 365], 90)
    st.title("Forecast accuracy")
    since = pd.Timestamp.now().normalize() - pd.Timedelta(days=days)
    table = accuracy_summary(load("accuracy"), since)
    st.write("Error is the sum of absolute errors divided by actual demand (WAPE). Lower is better.")
    if "model" not in set(table["source"]):
        st.info("This model has no scored days yet. A forecast is scored once actual demand arrives.")
    figure = go.Figure()
    for source, colour in SOURCE_COLOURS.items():
        part = table[table["source"] == source]
        if not part.empty:
            figure.add_bar(x=part["region_code"], y=part["wape_pct"], name=SOURCE_NAMES[source],
                           marker_color=colour, text=part["wape_pct"].map("{:.1f}".format),
                           textposition="outside", hovertemplate="%{y:.2f}%")
    figure.update_layout(barmode="group", bargroupgap=0.08)
    show(figure, f"Error over the last {days} days", "WAPE %")
    st.caption("The model is scored only on days it forecast ahead, so its days can differ from the others.")
    with st.expander("Table"):
        st.dataframe(table.assign(source=table["source"].map(SOURCE_NAMES))[
            ["region_code", "source", "wape_pct", "days"]], hide_index=True)


def health_page() -> None:
    st.title("Data health")
    newest = newest_demand(load("demand_recent"))
    forecast = load("forecast")
    rows = []
    for code in regions():
        ours = forecast[forecast["region_code"] == code]
        last = ours.loc[ours["ts_utc"].idxmax()] if not ours.empty else None
        rows.append({
            "Region": code,
            "Demand up to (UTC)": f"{newest[code]:%d %b %H:%M}" if code in newest else "none",
            "Newest forecast day": f"{last['local_date']:%d %b}" if last is not None else "none",
            "Method": last["method"] if last is not None else "",
            "Model version": (last["model_version"] or "") if last is not None else "",
        })
    st.dataframe(pd.DataFrame(rows), hide_index=True)
    st.subheader("Rows set aside as bad data")
    st.dataframe(load("quarantine"), hide_index=True)
    st.caption("Pipeline run history and check results are not recorded in tables yet.")


def main() -> None:
    st.set_page_config(page_title="Grid Demand", layout="wide")
    if not (SNAPSHOT / "quarantine.parquet").exists():
        st.error("No data yet. Run: python scripts/snapshot.py")
        st.stop()
    page = st.navigation([
        st.Page(overview_page, title="Overview", url_path="overview", default=True),
        st.Page(forecast_page, title="Forecast", url_path="forecast"),
        st.Page(history_page, title="History", url_path="history"),
        st.Page(accuracy_page, title="Accuracy", url_path="accuracy"),
        st.Page(health_page, title="Data health", url_path="health"),
    ])
    stale = stale_regions(load("demand_recent"), list(regions()), pd.Timestamp.now(tz="UTC"))
    if stale:
        st.error(f"Data is more than 24 hours old for: {', '.join(stale)}.")
    page.run()
    taken = datetime.fromtimestamp((SNAPSHOT / "quarantine.parquet").stat().st_mtime, UTC)
    st.divider()
    st.caption(f"Snapshot taken {taken:%d %b %Y %H:%M} UTC. Demand and generation: U.S. Energy Information "
               "Administration (EIA). Weather: Open-Meteo.com (CC BY 4.0).")


main()
