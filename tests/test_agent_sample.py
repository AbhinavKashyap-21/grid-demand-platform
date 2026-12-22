"""The worked example the Ask page opens with: real forecast, plain sentence, numbers checked."""

import json
from datetime import UTC, date, datetime

import pytest
from test_agent_tools import TODAY, frames

from grid.agent import sample
from grid.agent.backend import SnapshotBackend
from grid.agent.sample import clock, sample_answer
from grid.agent.tools import Toolbox
from grid.agent.verifier import Verdict

QUESTION = "What is tomorrow's peak in Texas, and how sure are you?"


def example(data=None, today=TODAY, region="ERCO"):
    box = Toolbox(SnapshotBackend(data or frames(), datetime(2026, 12, 22, 14, tzinfo=UTC)), today)
    return sample_answer(box, today, region, "Texas", QUESTION)


@pytest.mark.parametrize(
    ("hour", "said"), [(0, "12 AM"), (9, "9 AM"), (12, "12 PM"), (13, "1 PM"), (20, "8 PM"), (23, "11 PM")]
)
def test_hours_are_said_the_way_people_say_them(hour, said):
    assert clock(hour) == said


def test_the_example_is_tomorrows_forecast_in_plain_words():
    e = example()
    assert e["question"] == QUESTION and e["name"] == "Texas" and e["region"] == "ERCO"
    assert e["day"] == "2026-12-23" and e["day_label"] == "Wed 23 Dec"
    assert (e["peak"], e["low"], e["high"], e["peak_label"]) == (1023, 900, 1200, "11 PM")
    assert e["hours"] == list(range(24))
    assert len(e["p10"]) == len(e["p50"]) == len(e["p90"]) == 24
    assert e["peak_index"] == 23 and e["p50"][23] == 1023.0
    assert e["answer"] == (
        "Tomorrow's peak in Texas is expected at 11 PM local time, at about 1,023 MWh. "
        "The likely range is 900 to 1,200 MWh."
    )
    assert e["sources"] == ["gold.fact_forecast_hourly (snapshot)"]


def test_the_sentence_is_checked_by_the_assistants_own_checker():
    assert example()["checked"] is True


def test_a_sentence_the_checker_rejects_is_not_called_checked(monkeypatch):
    monkeypatch.setattr(sample, "verify", lambda *args, **kwargs: Verdict(False, ["1,023"]))
    e = example()
    assert e is not None and e["checked"] is False


def test_the_example_is_made_of_plain_values_the_page_can_send_as_json():
    data = frames()
    data["forecast"].loc[5, "p10_mwh"] = float("nan")  # a gap stays a gap, it is not turned into a number
    e = example(data)
    assert e["p10"][5] is None
    json.dumps(e, allow_nan=False)


@pytest.mark.parametrize(
    ("today", "region"),
    [
        (date(2026, 12, 30), "ERCO"),  # nothing stored for that day
        (TODAY, "PJM"),  # no forecast for the region
        (TODAY, "TEXAS"),  # not a region
    ],
)
def test_without_a_forecast_to_read_there_is_no_example(today, region):
    assert example(today=today, region=region) is None


def test_a_fallback_forecast_is_not_shown_as_the_models():
    data = frames()
    data["forecast"] = data["forecast"].assign(method="naive_48h")
    assert example(data) is None


def test_too_few_hours_to_draw_a_curve_means_no_example():
    data = frames()
    data["forecast"] = data["forecast"].iloc[:6]
    assert example(data) is None
