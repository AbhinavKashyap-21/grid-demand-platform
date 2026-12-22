"""What the pages share: data, settings, headings, charts, tables and the hand-built parts."""

import csv
import html
import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components
import theme

from grid import publish

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "data" / "snapshot"
WEB = ROOT / "app" / "web"
TABLES = publish.TABLES
GLOSSARY = {
    "WAPE": "Weighted absolute percentage error: all the misses added up, divided by all the demand.",
    "80% range": "Actual demand should land inside this band about 8 hours in 10.",
    "ISO/RTO": "The organisation that runs a regional power grid and balances supply with demand.",
    "Peak hour": "The hour of the day when demand is highest.",
}
COMPARE = {"yesterday": "Yesterday", "week": "Same weekday last week", "year": "Same date last year"}
# Settings kept in the address, so a link shows the same view: the values allowed for each.
CHOICES = {"region": tuple(theme.REGIONS), "years": (1, 2, 4, 8), "window": (30, 90, 365)}
PAGES: dict = {}  # filled by the app, so that one page can open another


def complete() -> bool:
    return all((SNAPSHOT / publish.file_name(name)).exists() for name in TABLES)


def public() -> bool:
    """A public host: no warehouse behind it, and the data is whatever was last published."""
    return publish.is_public(SNAPSHOT)


def sync_snapshot() -> publish.Outcome | None:
    """On a public host, or when there is no snapshot on disk yet, bring it up to date from the published one.
    None when the snapshot on disk is the one to use."""
    if complete() and not public():
        return None
    return publish.fetch(publish.snapshot_url(), SNAPSHOT)


def stamp() -> float:
    """When the snapshot on disk was last written."""
    return max((SNAPSHOT / f"{name}.parquet").stat().st_mtime for name in TABLES)


@st.cache_data(max_entries=40)
def _read(name: str, written: float) -> pd.DataFrame:
    return pd.read_parquet(SNAPSHOT / f"{name}.parquet")


def load(name: str) -> pd.DataFrame:
    return _read(name, st.session_state["stamp"])


@st.cache_data
def regions() -> dict[str, dict]:
    with (ROOT / "seeds" / "regions.csv").open(encoding="utf-8", newline="") as handle:
        rows = {row["region_code"]: row for row in csv.DictReader(handle)}
    return {code: rows[code] for code in theme.REGIONS}


def mode() -> str:
    """Dark unless the visitor chose light: the page opens dark, and `?dark=0` in the address says light."""
    return "dark" if st.session_state.get("dark", True) else "light"


def unit() -> str:
    return st.session_state.get("unit", "MWh")


def utc() -> bool:
    return st.session_state.get("time") == "UTC"


def zones() -> dict[str, str]:
    return {code: "UTC" if utc() else row["timezone"] for code, row in regions().items()}


def scaled(values):
    """Hourly demand in the chosen unit. A MWh in one hour is a megawatt, so GW is a thousandth."""
    return values / 1000 if unit() == "GW" else values


def amount(value: float) -> str:
    return f"{value / 1000:,.1f} GW" if unit() == "GW" else f"{value:,.0f} MWh"


# ---- Settings and the address ----

def start() -> None:
    """Once per visit, take the settings from the address."""
    if "stamp" in st.session_state:
        return
    query = st.query_params
    for name, allowed in CHOICES.items():
        for option in allowed:
            if query.get(name) == str(option):
                st.session_state[f"kept_{name}"] = option
    st.session_state["dark"] = query.get("dark") != "0"  # dark is the default; only "0" asks for light
    st.session_state["unit"] = "GW" if query.get("unit") == "gw" else "MWh"
    st.session_state["time"] = "UTC" if query.get("tz") == "utc" else "Local"
    st.session_state["kept_cmp"] = [k for k in query.get("cmp", "").split(",") if k in COMPARE]
    st.session_state["stamp"] = stamp()


def sync_url(page: str) -> None:
    """Writes what this page is showing into the address."""
    wanted = {}
    if mode() == "light":  # dark is what an address without "dark" means, so only light is written
        wanted["dark"] = "0"
    if unit() == "GW":
        wanted["unit"] = "gw"
    if utc():
        wanted["tz"] = "utc"
    shown = {"overview": ("region",), "forecast": ("region",), "history": ("region", "years"),
             "accuracy": ("region", "window")}.get(page, ())
    for name in shown:
        if f"kept_{name}" in st.session_state:
            wanted[name] = str(st.session_state[f"kept_{name}"])
    if page == "forecast" and st.session_state.get("kept_cmp"):
        wanted["cmp"] = ",".join(st.session_state["kept_cmp"])
    for name in ("dark", "unit", "tz", "region", "years", "window", "cmp"):
        if name in wanted:
            st.query_params[name] = wanted[name]
        else:
            st.query_params.pop(name, None)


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
    return choice("Region", list(theme.REGIONS), "region", format_func=theme.SHORT.get)


# ---- Page furniture ----

def stylesheet() -> None:
    css = theme.css_variables(mode()) + "".join(
        (WEB / name).read_text(encoding="utf-8") for name in ("bits.css", "app.css", "chat.css"))
    st.html(f"<style>{css}</style>")


def info(term: str, extra: str = "") -> str:
    tip = html.escape(GLOSSARY[term])
    return (f"<span class='info {extra}' tabindex='0' role='note' aria-label='{term}: {tip}' "
            f"data-tip='{tip}'>i</span>")


def title(text: str, question: str) -> None:
    st.html(f"<div class='page-head'><h1>{text}</h1><p>{question}</p></div>")


def section(text: str, note: str = "") -> None:
    st.html(f"<div class='section'><h2>{text}</h2><p>{note}</p></div>")


def empty(heading: str, detail: str) -> None:
    st.html(f"<div class='empty-state'><b>{html.escape(heading)}</b>{html.escape(detail)}</div>")


def component(page: str, data: dict, height: int, key: str | None = None) -> None:
    """One of the parts in app/web/, with the tokens, shared script and its data written into it."""
    def part(name: str) -> str:
        return (WEB / name).read_text(encoding="utf-8")

    text = part(f"{page}.html")
    styles = theme.FONTS + theme.css_variables(mode()) + part("bits.css") + part("stage.css")
    text = text.replace("/*CSS*/", styles + ":root{--ease:cubic-bezier(0.22,1,0.36,1)}")
    text = text.replace("/*COMMON*/", part("common.js"))
    if (WEB / f"{page}.js").exists():
        text = text.replace("/*PAGE*/", part(f"{page}.js"))
    data = {**data, "dark": mode() == "dark", "unit": unit()}
    # "<" is escaped so that no value can close the script tag.
    text = text.replace("__DATA__", json.dumps(data, allow_nan=False, default=str).replace("<", "\\u003c"))
    with st.container(key=key or page):
        components.html(text, height=height)


def chart(figure: go.Figure, *, key: str, heading: str, note: str, frame: pd.DataFrame, name: str,
          story: str, height: int = 420, lead: str = "") -> None:
    """A Plotly chart with its heading, an export menu and a summary for screen readers."""
    # Streamlit fills in its own font and backgrounds over a template's, so they are set on the figure too.
    template = theme.plotly_template(mode())
    figure.update_layout(template=template, height=height, font=template.layout.font,
                         plot_bgcolor=template.layout.plot_bgcolor,
                         paper_bgcolor=template.layout.paper_bgcolor)
    target = f"{key}-{mode()}-{unit()}"
    with st.container(key=f"head-{key}", horizontal=True, horizontal_alignment="distribute",
                      vertical_alignment="bottom"):
        with st.container(width="stretch"):
            section(heading, note)
        with st.popover("Export"):
            component("tools", {"kind": "png", "target": target, "name": name,
                                "title": heading, "fit": False}, 36, key=f"png-{key}")
            st.download_button("CSV data", frame.to_csv(index=False).encode("utf-8-sig"), f"{name}.csv",
                               "text/csv", key=f"csv-{key}", on_click="ignore", use_container_width=True)
    if lead:
        st.html(f"<p class='lead'>{html.escape(lead)}</p>")
    st.html(f"<p class='sr-only'>{html.escape(story)}</p>")
    # A new key for each selection makes a new element, so the chart draws itself again.
    with st.container(key=target):
        st.plotly_chart(figure, config={"displayModeBar": False}, theme=None)


def _cell(value, month: bool) -> str:
    if pd.isna(value):
        return ""
    if isinstance(value, pd.Timestamp):
        return f"{value:%b %Y}" if month else f"{value:%a %d %b %Y}"
    if isinstance(value, str):
        return value
    number = float(value)
    return f"{number:,.0f}" if number.is_integer() else f"{number:,.2f}"


def _raw(value):
    """A value the table can sort by and write to CSV."""
    if pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return f"{value:%Y-%m-%d}"
    return value.item() if hasattr(value, "item") else value


def data_table(frame: pd.DataFrame, name: str, *, key: str, bar: str | None = None,
               month: bool = False) -> None:
    """A sortable table with a fixed header and a CSV download, the same in both modes."""
    rows = list(frame.itertuples(index=False))
    component("table", {
        "columns": [str(c) for c in frame.columns], "name": name, "fit": False,
        "rows": [[_cell(v, month) for v in row] for row in rows],
        "raw": [[_raw(v) for v in row] for row in rows],
        "bar": None if bar is None else list(frame.columns).index(bar),
    }, min(80 + 37 * len(rows), 460), key=key)


def status_line(newest: pd.Series, day: pd.Timestamp | None, stale: list[str]) -> None:
    parts = []
    if not newest.empty:
        parts.append(f"Data as of {newest.min():%d %b %H:%M} UTC")
    if day is not None:
        parts.append(f"Forecast for {day:%a} {day.day} {day:%b}")
    if stale:
        names = ", ".join(theme.SHORT[code] for code in stale)
        parts.append(f"<b>More than 24 hours old: {names}</b>")
    else:
        parts.append("All regions current")
    st.html(f"<div class='status {'stale' if stale else ''}' role='status'><i></i>"
            + "<span class='sep'>·</span>".join(f"<span>{p}</span>" for p in parts) + "</div>")


def controls() -> None:
    """Settings and the Dark switch, in the top corner."""
    with st.container(key="mode", horizontal=True, vertical_alignment="center"):
        with st.popover("Settings", icon=":material/tune:"):
            st.radio("Demand units", ["MWh", "GW"], key="unit", horizontal=True)
            st.radio("Times", ["Local", "UTC"], key="time", horizontal=True,
                     format_func={"Local": "Each region's own", "UTC": "UTC"}.get)
            component("tools", {"kind": "link", "fit": False}, 36, key="copy-link")
            st.caption("Press ? for keyboard shortcuts.")
        st.toggle("Dark", key="dark")


def shortcuts(page: str) -> None:
    with st.container(key="hidden"):
        components.html((WEB / "keys.html").read_text(encoding="utf-8").replace("__PAGE__", page), height=0)


def intro() -> None:
    """The opening of a first visit: web/intro.js draws it over the Overview, then removes it."""
    colours = theme.COLORS[mode()]
    tokens = {name: colours[name] for name in ("stage", "stage-ink", "stage-muted", "sun", "model")}
    component("intro", {"accents": theme.ACCENTS["dark"], "tokens": tokens, "fit": False}, 0)


def ask_intro(example: dict) -> None:
    """The opening of a first visit to Ask: web/askintro.js draws it over the page, then removes it."""
    colours = theme.COLORS[mode()]
    names = ("stage", "stage-ink", "stage-muted", "stage-rule", "stage-chip", "sun")
    tokens = {name: colours[name] for name in names}
    tokens["good"] = theme.COLORS["dark"]["good"]  # on the dark stage in both modes
    accent = theme.ACCENTS["dark"][example["region"]]
    component("askintro", {"example": example, "accent": accent, "tokens": tokens, "fit": False}, 0)


@st.fragment(run_every=900)
def watch() -> None:
    """Every 15 minutes, say so if a newer snapshot has arrived. Nothing changes until asked."""
    if stamp() == st.session_state["stamp"]:
        return
    issued = pd.read_parquet(SNAPSHOT / "forecast.parquet", columns=["issued_at"])["issued_at"].max()
    what = "New forecast available" if issued != load("forecast")["issued_at"].max() else "New data available"
    with st.container(key="toast"):
        st.write(f"{what} — refresh")
        if st.button("Refresh", key="refresh"):
            st.session_state["stamp"] = stamp()
            st.rerun()


def footer() -> None:
    st.divider()
    st.caption("Demand and generation: U.S. Energy Information Administration (EIA). "
               "Weather: Open-Meteo.com (CC BY 4.0).")
    if public():
        name = publish.REPO_URL.split("//")[1]
        st.caption(f"A public demo: it reads a snapshot that is refreshed once a day, so the data can be up "
                   f"to a day old. Code and design: [{name}]({publish.REPO_URL}).")


def snapshot_time() -> datetime:
    """When the data was taken: the build time in its manifest, else when its files were written."""
    manifest = publish.read_manifest(SNAPSHOT)
    if manifest:
        return publish.built_at(manifest)
    return datetime.fromtimestamp((SNAPSHOT / "quarantine.parquet").stat().st_mtime, UTC)
