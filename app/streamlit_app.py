"""Dashboard over a snapshot of the gold tables.

    python scripts/snapshot.py
    streamlit run app/streamlit_app.py
"""

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "app")]

import theme  # noqa: E402
import ui  # noqa: E402
from views import accuracy, chat, forecast, health, history, overview  # noqa: E402

from grid.dashboard import newest_demand, stale_regions  # noqa: E402

LOGO = ('<svg xmlns="http://www.w3.org/2000/svg" width="28" height="28" viewBox="0 0 28 28">'
        '<rect width="28" height="28" rx="7" fill="#1b2a4d"/><path d="M5 17c3 0 3-8 6-8s3 10 6 10 3-6 6-6" '
        'fill="none" stroke="#ffc247" stroke-width="2.4" stroke-linecap="round"/></svg>')


def main() -> None:
    st.set_page_config(page_title="Grid Demand", page_icon=":material/bolt:", layout="wide")
    outcome = ui.sync_snapshot()
    if outcome and outcome.error:
        print(f"snapshot: {outcome.status}: {outcome.error}", file=sys.stderr)  # the host's log, not the page
    if not ui.complete():
        st.error("The data could not be loaded just now. Please try again in a minute.")
        st.stop()
    ui.start()
    st.logo(LOGO, size="medium")
    pages = {
        "overview": st.Page(overview.page, title="Overview", url_path="overview", default=True),
        "forecast": st.Page(forecast.page, title="Forecast", url_path="forecast"),
        "history": st.Page(history.page, title="History", url_path="history"),
        "accuracy": st.Page(accuracy.page, title="Accuracy", url_path="accuracy"),
        "health": st.Page(health.page, title="Data health", url_path="health"),
        "ask": st.Page(chat.page, title="Ask", url_path="ask"),
    }
    ui.PAGES.update(pages)
    current = st.navigation(list(pages.values()), position="top")
    name = next(key for key, page in pages.items() if page.title == current.title)
    if name == "overview":
        ui.intro()
    ui.controls()
    ui.stylesheet()
    recent = ui.load("demand_recent")
    ahead = ui.load("forecast")["local_date"].max()
    ui.status_line(newest_demand(recent), None if pd.isna(ahead) else ahead,
                   stale_regions(recent, list(theme.REGIONS), pd.Timestamp.now(tz="UTC")))
    current.run()
    ui.footer()
    ui.sync_url(name)
    st.session_state["last_page"] = name
    ui.shortcuts(name)
    ui.watch()


main()
