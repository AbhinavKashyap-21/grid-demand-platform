import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import theme
import ui

from grid.dashboard import (
    SOURCE_NAMES,
    accuracy_summary,
    replay_days,
    rolling_error,
    takeaway,
    weekday_error,
    worst_days,
)

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def page() -> None:
    ui.title("Forecast accuracy", "How far off are the forecasts?")
    days = ui.choice("Window", [30, 90, 365], "window", default=90, format_func=lambda n: f"Last {n} days")
    since = pd.Timestamp.now().normalize() - pd.Timedelta(days=days)
    accuracy = ui.load("accuracy")
    summary = accuracy_summary(accuracy, since)
    said = takeaway(summary, theme.SHORT)
    st.html(f"<p class='takeaway'>{said}</p>" if said else "")
    st.html("<div class='section'><p>Error is WAPE, the sum of absolute errors divided by actual demand"
            f"{ui.info('WAPE')}. Lower is better.</p></div>")
    scored = "model" in set(summary["source"])
    if not scored:
        first = ui.load("forecast")["local_date"].min()
        when = "" if pd.isna(first) else (
            f" It is expected once actual demand for {first:%a %d %b} has arrived and the pipeline has run.")
        ui.empty("This model has no scored days yet", f"A forecast is scored after its day happens.{when}")
    bars(summary, days, scored)
    with st.expander("Table"):
        named = summary.assign(region=summary["region_code"].map(theme.FULL),
                               forecaster=summary["source"].map(SOURCE_NAMES),
                               order=summary["region_code"].map(list(theme.REGIONS).index))
        named = named.sort_values(["order", "forecaster"])[["region", "forecaster", "wape_pct", "days"]]
        ui.data_table(named.rename(columns={"region": "Region", "forecaster": "Source", "wape_pct": "Error %",
                                            "days": "Days"}), f"accuracy-{days}-days", key="accuracy-table")
    breakdown(accuracy, since, days)


def bars(summary: pd.DataFrame, days: int, scored: bool) -> None:
    colours = theme.SOURCES[ui.mode()]
    names = [theme.SHORT[code] for code in theme.REGIONS]
    figure = go.Figure()
    if not scored:
        figure.add_scatter(x=[None], y=[None], mode="lines", name="This model (no score yet)",
                           line={"color": colours["model"], "dash": "dash", "width": 2})
    for source, label in SOURCE_NAMES.items():
        part = summary[summary["source"] == source].set_index("region_code")["wape_pct"]
        part = part.reindex([code for code in theme.REGIONS if code in part.index])
        if not part.empty:
            figure.add_bar(x=[theme.SHORT[c] for c in part.index], y=part, name=label,
                           marker_color=colours[source], text=part.map("{:.1f}".format),
                           textposition="outside", textfont={"size": 12}, cliponaxis=False,
                           hovertemplate="%{y:.2f}%")
    figure.update_layout(barmode="group", bargap=0.22, bargroupgap=0.08)
    figure.update_xaxes(type="category", categoryorder="array", categoryarray=names)
    figure.update_yaxes(range=[0, summary["wape_pct"].max() * 1.18], ticksuffix="%")
    wide = summary.pivot(index="region_code", columns="source", values="wape_pct")
    wide = wide.reindex([c for c in theme.REGIONS if c in wide.index])
    wide.index = [theme.FULL[c] for c in wide.index]
    spoken = "; ".join(
        f"{region}: " + ", ".join(f"{SOURCE_NAMES[s]} {v:.1f}%" for s, v in row.dropna().items())
        for region, row in wide.iterrows())
    ui.chart(figure, key=f"bars-{days}", heading=f"Error over the last {days} days",
             note="WAPE %. The model is scored only on days it forecast ahead, so its days can differ.",
             frame=wide.rename(columns=SOURCE_NAMES).rename_axis("Region").reset_index(),
             name=f"error-{days}-days", story=spoken)


def breakdown(accuracy: pd.DataFrame, since: pd.Timestamp, days: int) -> None:
    st.html("<div class='section'><h2>Break it down</h2><p>One region at a time.</p></div>")
    code = ui.pick_region()
    colours = theme.SOURCES[ui.mode()]
    rolling = rolling_error(accuracy, code, since)
    weekly = weekday_error(accuracy, code, since)
    if rolling.empty:
        ui.empty("No scored days in this period", "Choose a longer window.")
    else:
        lines, week = go.Figure(), go.Figure()
        for source, label in SOURCE_NAMES.items():
            part = rolling[rolling["source"] == source]
            if part.empty:
                continue
            lines.add_scatter(x=part["local_date"], y=part["wape_pct"], name=label,
                              line={"color": colours[source], "width": 1.6}, hovertemplate="%{y:.1f}%")
            by_day = weekly[weekly["source"] == source].sort_values("weekday")
            week.add_bar(x=[WEEKDAYS[d] for d in by_day["weekday"]], y=by_day["wape_pct"], name=label,
                         marker_color=colours[source], hovertemplate="%{y:.2f}%")
        lines.update_yaxes(ticksuffix="%", rangemode="tozero")
        week.update_yaxes(ticksuffix="%")
        week.update_layout(barmode="group", bargroupgap=0.08)
        week.update_xaxes(type="category", categoryorder="array", categoryarray=list(WEEKDAYS))
        name = theme.FULL[code]
        ui.chart(lines, key=f"trend-rolling-{code}-{days}", heading="Rolling 7-day error",
                 note="WAPE % over the 7 days ending on each date", height=320,
                 frame=rolling.assign(source=rolling["source"].map(SOURCE_NAMES)),
                 name=f"rolling-error-{code}", story=f"Seven-day forecast error over time for {name}.")
        ui.chart(week, key=f"bars-weekday-{code}-{days}", heading="Error by weekday", note="WAPE %",
                 height=300,
                 frame=weekly.assign(source=weekly["source"].map(SOURCE_NAMES),
                                     weekday=weekly["weekday"].map(lambda d: WEEKDAYS[d])),
                 name=f"weekday-error-{code}", story=f"Forecast error by day of the week for {name}.")
    ui.section("Error by hour of day")
    ui.empty("Not available yet", "The dashboard loads one error figure per day. "
             "Hourly scores would have to be added to the snapshot.")
    misses(accuracy, code, since)
    replay(code)


def misses(accuracy: pd.DataFrame, code: str, since: pd.Timestamp) -> None:
    ui.section("Biggest misses", "The five days with the largest error in this period")
    here = accuracy[(accuracy["region_code"] == code) & (accuracy["local_date"] >= since)]
    sources = [s for s in SOURCE_NAMES if s in set(here["source"])]
    if not sources:
        ui.empty("No scored days in this period", "Choose a longer window.")
        return
    source = ui.choice("Forecaster", sources, "source", default="model" if "model" in sources else "operator"
                       if "operator" in sources else sources[0], format_func=SOURCE_NAMES.get)
    worst = worst_days(accuracy, code, source, since)
    unit, places = ("GWh", 1) if ui.unit() == "GW" else ("MWh", 0)
    table = pd.DataFrame({
        "Day": worst["local_date"], "Error %": worst["wape_pct"],
        f"Missed by {unit}": ui.scaled(worst["abs_error_mwh"]).round(places),
        f"Actual {unit}": ui.scaled(worst["actual_mwh"]).round(places),
    })
    ui.data_table(table, f"biggest-misses-{code}-{source}", key="misses-table")


def replay(code: str) -> None:
    ui.section("Replay a past day", "A stored forecast beside what actually happened")
    forecast = ui.load("forecast")
    days = replay_days(forecast, ui.load("demand_recent"), code)
    if not days:
        first = forecast.loc[forecast["region_code"] == code, "local_date"].min()
        when = f" The first will be {first:%a %d %b}, once that day is reported." if pd.notna(first) else ""
        ui.empty("No day can be replayed yet",
                 f"A day needs a stored forecast and actual demand for all its hours.{when}")
        return
    day = st.selectbox("Day to replay", days, format_func=lambda d: f"{d:%a %d %b %Y}", key="replay_pick")
    if st.button("Replay on the Forecast page", key="replay_go"):
        st.session_state["forecast_day"] = day
        st.session_state["kept_region"] = code
        st.switch_page(ui.PAGES["forecast"])
