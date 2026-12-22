import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import theme
import ui
from plotly.subplots import make_subplots

from grid.dashboard import generation_mix, renewable_share, rolling_average, season_rank


def page() -> None:
    ui.title("History", "How has demand changed, and where does the power come from?")
    with st.container(key="selectors", horizontal=True, gap="medium"):
        code = ui.pick_region()
        years = ui.choice("Years back", [1, 2, 4, 8], "years", default=2,
                          format_func=lambda n: f"{n} year{'s' if n > 1 else ''}")
    since = (pd.Timestamp.now().normalize() - pd.DateOffset(years=years)).replace(day=1)
    daily = ui.load("demand_daily")
    daily = daily[daily["region_code"] == code].sort_values("local_date")
    complete = daily[daily["hours"] >= 23]
    peaks(code, years, since, complete)
    season(code, daily)
    fuels(code, years, since, daily["local_date"].max())


def peaks(code: str, years: int, since: pd.Timestamp, complete: pd.DataFrame) -> None:
    averages = rolling_average(complete)
    shown = complete[complete["local_date"] >= since]
    if shown.empty:
        ui.empty("No complete days in this period", "Choose more years back.")
        return
    colours = theme.COLORS[ui.mode()]
    values = ui.scaled(shown["peak_mwh"])
    average = ui.scaled(averages[averages.index >= since])
    form = ",.1f" if ui.unit() == "GW" else ",.0f"
    figure = go.Figure()
    faint = 0.75 if ui.mode() == "dark" else 0.45
    figure.add_scatter(x=shown["local_date"], y=values, name="Daily peak", opacity=faint,
                       line={"color": colours["model"], "width": 1}, hovertemplate=f"%{{y:{form}}}")
    figure.add_scatter(x=average.index, y=average, name="7-day average",
                       line={"color": colours["ink"], "width": 1.8}, hovertemplate=f"%{{y:{form}}}")
    top = shown.loc[shown["peak_mwh"].idxmax()]
    said = f"Highest: {ui.amount(top['peak_mwh'])}, {top['local_date']:%d %b %Y}"
    middle = shown["local_date"].min() + (shown["local_date"].max() - shown["local_date"].min()) / 2
    figure.add_annotation(x=top["local_date"], y=values[top.name], text=said, showarrow=True, arrowhead=0,
                          arrowcolor=colours["axis"], ax=60 if top["local_date"] < middle else -60, ay=-26,
                          font={"color": colours["ink"]}, bgcolor=colours["tip"], bordercolor=colours["rule"],
                          borderpad=4)
    figure.update_yaxes(range=[values.min() * 0.9, values.max() * 1.14])
    frame = pd.DataFrame({"date": shown["local_date"].dt.date, f"daily_peak_{ui.unit()}": values.to_numpy(),
                          f"seven_day_average_{ui.unit()}": average.reindex(shown["local_date"]).to_numpy()})
    ui.chart(figure, key=f"trend-peak-{code}-{years}", heading="Daily peak demand",
             note=f"{ui.unit()} in the peak hour of each day", frame=frame, name=f"daily-peak-{code}",
             story=(f"Daily peak demand for {theme.FULL[code]} ran from {ui.amount(shown['peak_mwh'].min())} "
                    f"to {ui.amount(top['peak_mwh'])}. {said}."))


def season(code: str, daily: pd.DataFrame) -> None:
    rank = season_rank(daily)
    if rank is None:
        ui.section("This week against earlier years")
        ui.empty("Nothing to compare with yet", "This needs the same calendar week in an earlier year.")
        return
    colours = theme.COLORS[ui.mode()]
    day = rank["day"]
    place = {1: "1st", 2: "2nd", 3: "3rd"}.get(rank["rank"], f"{rank['rank']}th")
    said = (f"The latest complete day, {day:%a %d %b}, peaked at {ui.amount(rank['peak'])}. That ranks "
            f"{place} of {rank['of']} against the highest peak of the same week in earlier years.")
    labels = [str(y) for y in rank["highs"]] + [f"{rank['year']}, {day:%d %b}"]
    values = [ui.scaled(v) for v in rank["highs"].values()] + [ui.scaled(rank["peak"])]
    form = ",.1f" if ui.unit() == "GW" else ",.0f"
    figure = go.Figure(go.Bar(
        x=labels, y=values, marker_color=[colours["axis"]] * len(rank["highs"]) + [colours["model"]],
        text=[format(v, form) for v in values], textposition="outside", cliponaxis=False,
        hovertemplate=f"%{{y:{form}}}<extra></extra>"))
    figure.update_yaxes(range=[0, max(values) * 1.18])
    figure.update_xaxes(type="category")
    figure.update_layout(hovermode="closest", margin={"t": 20})
    ui.chart(figure, key=f"bars-season-{code}", heading="This week against earlier years",
             note=f"{ui.unit()} in the peak hour, calendar week {rank['week']}", lead=said, height=260,
             frame=pd.DataFrame({"year": labels, f"peak_{ui.unit()}": values}), name=f"season-{code}",
             story=said)


def fuels(code: str, years: int, since: pd.Timestamp, last: pd.Timestamp) -> None:
    mix = generation_mix(ui.load("generation_monthly"), code, since)
    if mix.empty:
        ui.empty("No generation data for this period", "Choose more years back.")
        return
    # The month of the newest day is unfinished unless that day is its last.
    partial = None if last == last + pd.offsets.MonthEnd(0) else last.replace(day=1)
    share = renewable_share(mix)
    colours = theme.COLORS[ui.mode()]
    figure = make_subplots(rows=2, shared_xaxes=True, row_heights=[0.22, 0.78], vertical_spacing=0.09)
    figure.add_scatter(x=share.index, y=share, name="Renewable share (wind, solar, hydro)", row=1, col=1,
                       line={"color": colours["good"], "width": 2}, hovertemplate="%{y:.1f}%")
    for fuel in theme.FUELS:
        part = mix[mix["fuel"] == fuel]
        if part.empty:
            continue
        unfinished = part["month"] == partial
        figure.add_bar(
            x=part["month"], y=part["mwh"] / 1000, name=fuel, row=2, col=1, hovertemplate="%{y:,.0f}",
            marker={"color": theme.FUEL_COLORS[ui.mode()][fuel],
                    "line": {"width": 0.5, "color": colours["page"]},
                    "opacity": [0.55 if u else 1 for u in unfinished],
                    "pattern": {"shape": ["/" if u else "" for u in unfinished], "fgcolor": colours["page"],
                                "size": 6, "fillmode": "overlay"}})
    finished = share[share.index != partial]
    if not finished.empty:
        best = finished.idxmax()
        figure.add_annotation(x=best, y=finished[best], row=1, col=1, showarrow=True, arrowhead=0, ay=-22,
                              ax=0, arrowcolor=colours["axis"], font={"color": colours["ink"]},
                              bgcolor=colours["tip"], bordercolor=colours["rule"],
                              text=f"Highest: {finished[best]:.0f}% in {best:%b %Y}")
    figure.update_yaxes(row=1, col=1, ticksuffix="%", range=[0, max(share.max() * 1.6, 5)], nticks=3)
    figure.update_yaxes(row=2, col=1, title_text=None)
    figure.update_layout(barmode="relative", legend={"y": 1.06})
    wide = mix.pivot(index="month", columns="fuel", values="mwh")
    wide = wide[[f for f in theme.FUELS if f in wide.columns]]
    plotted = (wide / 1000).add_suffix(" GWh")
    plotted["Renewable share %"] = share.round(2)
    note = "GWh per month, with the renewable share above"
    if partial is not None:
        note += f". {partial:%b %Y} is unfinished (hatched)"
    ui.chart(figure, key=f"trend-mix-{code}-{years}", heading="Generation by fuel", note=note,
             frame=plotted.reset_index(), name=f"generation-{code}", height=520,
             story=(f"Monthly generation by fuel for {theme.FULL[code]}. Wind, solar and hydro made "
                    f"{share.iloc[-1]:.0f}% of it in {share.index[-1]:%B %Y}."))
    with st.expander("Table (MWh)"):
        table = wide.round().reset_index().rename(columns={"month": "Month"})
        table["Renewable %"] = share.round(1).to_numpy()
        ui.data_table(table, f"generation-{code}", key="mix-table", month=True)
