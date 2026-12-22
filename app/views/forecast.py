import pandas as pd
import streamlit as st
import theme
import ui

from grid.dashboard import (
    biggest_gap,
    comparisons,
    day_error,
    forecast_window,
    overview,
    peak_risk,
    replay_days,
)
from views.overview import risk_text


def page() -> None:
    ui.title("Hourly forecast", "What will demand look like, hour by hour?")
    code = ui.pick_region()
    zone = ui.zones()[code]
    local_zone = ui.regions()[code]["timezone"]
    forecast, recent = ui.load("forecast"), ui.load("demand_recent")
    ours = forecast[forecast["region_code"] == code]
    if ours.empty:
        ui.empty("No forecast has been stored for this region",
                 "Run the forecast job, then take a new snapshot.")
        return
    days = sorted(ours["local_date"].unique(), reverse=True)
    if st.session_state.get("forecast_day") not in days:
        st.session_state.pop("forecast_day", None)
    day = days[0] if len(days) == 1 else st.selectbox(
        "Forecast day", days, format_func=lambda d: f"{pd.Timestamp(d):%a %d %b %Y}", key="forecast_day")
    day = pd.Timestamp(day)
    rows = ours[ours["local_date"] == day].sort_values("ts_utc").reset_index(drop=True)
    if (rows["method"] != "model").any():
        st.warning("A data check failed, so this day shows a simple copy of earlier demand, not the model.")

    earlier = comparisons(recent, code, local_zone, day, rows["ts_utc"])
    available = {c["key"]: c for c in earlier if c["values"] is not None}
    with st.container(key="compare", horizontal=True, vertical_alignment="bottom"):
        picked = st.pills("Compare with", list(available), selection_mode="multi", key="cmp",
                          default=[k for k in st.session_state.get("kept_cmp", []) if k in available],
                          format_func=lambda k: ui.COMPARE[k])
        missing = [c["label"] for c in earlier if c["values"] is None]
        if missing:
            st.html(f"<span class='chip empty'>{', '.join(missing)}: that day's hours are not loaded</span>")
    st.session_state["kept_cmp"] = list(picked)

    window = forecast_window(forecast, recent, code, day, zone)
    start = window["forecast_from"]
    total = len(window["labels"])
    stamps = pd.date_range(rows["ts_utc"].min() - pd.Timedelta(hours=start), periods=total, freq="h")
    weather = ui.load("weather")
    sky = weather[weather["region_code"] == code].set_index("ts_utc")["temperature_c"]
    temperature = [None] * start + [None if pd.isna(v) else round(float(v), 1)
                                    for v in sky.reindex(stamps[start:].as_unit(sky.index.unit))]
    seen = [i for i, v in enumerate(window["actual"]) if v is not None]
    shown = [{"key": k, "label": ui.COMPARE[k], "short": f"{pd.Timestamp(available[k]['day']):%d %b}",
              "values": [None] * start + available[k]["values"]} for k in picked]
    peak = start + int(rows["p50_mwh"].idxmax())
    gap = biggest_gap(window["p50"], window["operator"])

    table = overview(forecast[(forecast["region_code"] == code) & (forecast["local_date"] == day)],
                     ui.load("demand_daily"), {code: zone})
    risk = risk_text(peak_risk(table, ui.load("demand_daily"))[code])
    badges = []
    if risk["level"] in ("near", "upper"):
        badges.append({"kind": "risk", "text": f"▲ {risk['label']}", "detail": risk["detail"]})
    elif risk["level"] == "normal":
        badges.append({"kind": "", "text": f"Peak risk: normal · {risk['label']}", "detail": risk["detail"]})
    replay = day in replay_days(forecast, recent, code)
    if replay:
        error = day_error(forecast, recent, code, day)
        badges.append({"kind": "", "text": f"Replay: error {error['wape_pct']:.1f}%"})
        badges.append({"kind": "", "text": f"{error['inside']} of {error['ranged']} hours inside the range"})

    heading = f"{theme.FULL[code]}, {day:%A} {day.day} {day:%B}"
    issued = rows["issued_at"].max()
    peak_at = rows["ts_utc"].iloc[peak - start].tz_convert(zone)
    operator = forecast_end(recent, code, zone)
    window.update(
        title=heading, zone=zone, accent=theme.ACCENTS[ui.mode()][code],
        hours=[int(t.hour) for t in stamps.tz_convert(zone)],
        ahead=f"{stamps[start].tz_convert(zone):%a %d}",
        now=seen[-1] if seen else None, peak=peak, temperature=temperature, comparisons=shown,
        gap=None if gap is None else {"time": f"{stamps[gap[0]].tz_convert(zone):%H:%M}", "pct": gap[1]},
        gap_empty=("This model vs grid operator: no hour has both yet. The operator's forecast ends "
                   f"{operator}; this model starts {stamps[start].tz_convert(zone):%a %d %b, %H:%M}."),
        badges=badges, file=f"forecast-{code}-{day:%Y-%m-%d}",
        note=f"Forecast uses data up to {issued:%d %b %H:%M} UTC.",
        story=(f"{heading}. Forecast peak {ui.amount(rows['p50_mwh'].max())} in the hour starting "
               f"{peak_at:%H:%M}."),
        animate=fresh((code, day, ui.mode(), ui.unit(), ui.utc())),
    )
    ui.component("forecast", window, 720)

    with st.expander("Table"):
        local = rows["ts_utc"].dt.tz_convert(zone).dt.strftime("%H:%M")
        hours = rows.assign(local_time=local)[["local_time", "p10_mwh", "p50_mwh", "p90_mwh"]].copy()
        for column in ("p10_mwh", "p50_mwh", "p90_mwh"):
            hours[column] = hours[column].round() / 1000 if ui.unit() == "GW" else hours[column].round()
        hours.columns = ["UTC time" if ui.utc() else "Local time", f"Low (P10) {ui.unit()}",
                         f"Forecast (P50) {ui.unit()}", f"High (P90) {ui.unit()}"]
        ui.data_table(hours, f"forecast-table-{code}-{day:%Y-%m-%d}", key="forecast-table")


def forecast_end(recent: pd.DataFrame, code: str, zone: str) -> str:
    known = recent[(recent["region_code"] == code) & recent["operator_forecast_mwh"].notna()]
    if known.empty:
        return "before the loaded window"
    last = known["ts_utc"].max().tz_convert(zone)
    return f"{last:%a %d %b, %H:%M}"


def fresh(seen: tuple) -> bool:
    """Whether to play the entrance: not when only a comparison was switched on or off."""
    first = st.session_state.get("forecast_seen") != seen or st.session_state.get("last_page") != "forecast"
    st.session_state["forecast_seen"] = seen
    return first

