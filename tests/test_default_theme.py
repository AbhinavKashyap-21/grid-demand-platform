"""The page opens dark. `?dark=0` in the address asks for light, and the Dark switch writes it there."""

import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "app")]

import ui  # noqa: E402


def settings_page():
    import ui

    ui.start()
    ui.controls()
    ui.sync_url("overview")


def mode_page():
    import streamlit as st
    import ui

    st.write(ui.mode())


@pytest.fixture(autouse=True)
def no_snapshot_needed(monkeypatch):
    monkeypatch.setattr(ui, "stamp", lambda: 1.0)


def opened(**query: str) -> AppTest:
    at = AppTest.from_function(settings_page, default_timeout=30)
    for name, value in query.items():
        at.query_params[name] = value
    return at.run()


def in_address(at: AppTest, name: str):
    value = at.query_params.get(name)
    return value[0] if isinstance(value, list) else value


def test_a_first_visit_with_nothing_in_the_address_is_dark():
    at = opened()
    assert not at.exception
    assert at.session_state["dark"] is True and at.toggle(key="dark").value is True
    assert in_address(at, "dark") is None  # an address without "dark" already means dark


def test_dark_0_in_the_address_opens_light_and_keeps_it_there():
    at = opened(dark="0")
    assert not at.exception
    assert at.session_state["dark"] is False and at.toggle(key="dark").value is False
    assert in_address(at, "dark") == "0"


def test_a_link_made_when_dark_was_the_one_that_needed_asking_for_still_opens_dark():
    at = opened(dark="1")
    assert not at.exception
    assert at.session_state["dark"] is True
    assert in_address(at, "dark") is None  # and the address no longer carries a setting that says nothing


def test_the_switch_writes_light_into_the_address_and_going_back_to_dark_takes_it_out():
    at = opened()
    at.toggle(key="dark").set_value(False).run()
    assert not at.exception and in_address(at, "dark") == "0"
    at.toggle(key="dark").set_value(True).run()
    assert not at.exception and in_address(at, "dark") is None


def test_the_other_settings_keep_their_own_places_in_the_address():
    at = opened(unit="gw", tz="utc", dark="0")
    assert [in_address(at, name) for name in ("unit", "tz", "dark")] == ["gw", "utc", "0"]


def test_the_mode_is_dark_until_someone_chooses_light_even_before_the_page_has_set_anything():
    at = AppTest.from_function(mode_page, default_timeout=30).run()
    assert [m.value for m in at.markdown] == ["dark"]
    at.session_state["dark"] = False
    assert [m.value for m in at.run().markdown] == ["light"]
