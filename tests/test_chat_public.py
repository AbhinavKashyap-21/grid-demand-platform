"""The Ask page when the live assistant cannot answer: recorded examples stand in, labelled as recordings."""

import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from test_agent_planner import Script
from test_agent_tools import frames
from test_chat_page import everything, start

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "app")]

import ui  # noqa: E402
from views import chat  # noqa: E402

from grid.agent import recorded  # noqa: E402
from grid.agent.backend import SnapshotBackend  # noqa: E402
from grid.agent.planner import Assistant, RateLimit, TraceLog  # noqa: E402
from grid.agent.tools import Toolbox  # noqa: E402
from grid.llm.chat import ModelReply  # noqa: E402

SERVICE = {
    "LLM_CLIENT_ID": "id",
    "LLM_CLIENT_SECRET": "not-a-real-secret",
    "DATABRICKS_HOST": "https://h.example",
}
OTHER = "What will demand be in Ohio next July?"


@pytest.fixture(autouse=True)
def recordings(monkeypatch):
    """The page reads the repository's own recorded answers, and no model credential is set."""
    monkeypatch.setattr(chat, "_recorded", recorded.load)
    for name in SERVICE:
        monkeypatch.delenv(name, raising=False)


def no_model(monkeypatch) -> None:
    def never():
        raise AssertionError("a question reached the model")

    monkeypatch.setattr(chat, "make_assistant", never)


def public_without_a_model(monkeypatch) -> None:
    monkeypatch.setattr(ui, "public", lambda: True)
    no_model(monkeypatch)


def day_used_up(monkeypatch) -> None:
    monkeypatch.setattr(chat, "_shared", lambda: (RateLimit(all_per_day=0), TraceLog()))
    no_model(monkeypatch)


def click(at, key: str):
    at.button(key=key).click().run()
    assert not at.exception
    return at


def answer_of(at, index: int = 1) -> str:
    return at.chat_message[index].markdown[0].value


def note_of(at, index: int = 1) -> str:
    """The words of the note that says an answer is a recording."""
    notes = [h.proto.body for h in at.chat_message[index].get("html") if "recorded-note" in h.proto.body]
    assert len(notes) == 1
    return re.sub(r"<[^>]+>", "", notes[0])


def test_the_repositorys_recordings_cover_exactly_the_examples_the_page_offers():
    assert chat.EXAMPLES is recorded.EXAMPLES
    assert set(recorded.load()) == {recorded.key(q) for q in chat.EXAMPLES}


# ---- when the model is not there or the day is over ----


@pytest.mark.parametrize(
    ("setup", "reason"), [(public_without_a_model, "switched off on this demo"), (day_used_up, "used up")]
)
def test_with_no_live_assistant_an_example_is_answered_from_a_recording(monkeypatch, tmp_path, setup, reason):
    setup(monkeypatch)
    at = start(monkeypatch, tmp_path)
    assert at.chat_input[0].proto.disabled and "Pick an example" in at.chat_input[0].proto.placeholder
    assert len(at.button) == 5
    click(at, "example-0")
    note = note_of(at)
    assert note.startswith("A recorded answer, made on 22 Dec 2026 from data as of 22 Dec")
    assert reason in note and "Newer data may give a different answer." in note
    assert "MWh" in answer_of(at)
    assert len(at.get("plotly_chart")) == 1  # the recorded forecast still draws its range
    assert "src-chip" in everything(at) and "query q_" in everything(at)
    assert not at.get("button_group")  # nobody rates a recording
    assert [b.key for b in at.button] == [f"again-{n}" for n in range(5)]  # the next one is one click away


def test_a_question_that_is_not_an_example_gets_a_plain_message_not_an_error(monkeypatch, tmp_path):
    public_without_a_model(monkeypatch)
    at = start(monkeypatch, tmp_path)
    at.session_state["asked"] = OTHER
    at.run()
    assert not at.exception
    assert answer_of(at) == chat.OFF_TEXT
    assert not at.get("plotly_chart") and "A recorded answer" not in everything(at)
    assert len(at.button) == 5


def test_a_used_up_day_says_so_for_a_question_that_is_not_an_example(monkeypatch, tmp_path):
    day_used_up(monkeypatch)
    at = start(monkeypatch, tmp_path)
    at.session_state["asked"] = OTHER
    at.run()
    assert "reached its limit for today" in answer_of(at)


# ---- when the live assistant fails or meets the cap on this very question ----


class Down:
    name = "down"

    def complete(self, messages, tools, timeout=None):
        raise RuntimeError("endpoint unreachable https://example.internal token dapi-SECRET")


def test_a_live_assistant_that_fails_on_an_example_falls_back_to_its_recording(monkeypatch, tmp_path):
    at = start(monkeypatch, tmp_path, Down())
    assert not at.chat_input[0].proto.disabled
    click(at, "example-1")
    note = note_of(at)
    assert "A recorded answer" in note and "did not answer just now" in note
    assert "SECRET" not in everything(at) and "example.internal" not in everything(at)


def test_a_live_assistant_that_fails_on_any_other_question_says_so_plainly(monkeypatch, tmp_path):
    at = start(monkeypatch, tmp_path, Down())
    at.chat_input[0].set_value(OTHER).run()
    assert answer_of(at) == "Something went wrong while answering. Please try again."
    assert "A recorded answer" not in everything(at) and "SECRET" not in everything(at)


def test_the_cap_reached_on_this_very_question_falls_back_for_an_example_only(monkeypatch, tmp_path):
    box = Toolbox(SnapshotBackend(frames(), datetime(2026, 12, 22, 14, tzinfo=UTC)), date(2026, 12, 22))
    last = Assistant(Script(), box, TraceLog(), RateLimit(all_per_day=0))  # the page had not noticed yet
    monkeypatch.setattr(chat, "make_assistant", lambda: last)
    at = click(start(monkeypatch, tmp_path), "example-2")
    assert "used up" in note_of(at)
    at.chat_input[0].set_value(OTHER).run()
    assert "reached its limit for today" in answer_of(at, 3)


# ---- a live answer is a live answer ----


def test_a_working_live_answer_is_never_labelled_as_a_recording(monkeypatch, tmp_path):
    at = start(monkeypatch, tmp_path, Script(ModelReply(text="Demand is demand.")))
    at.chat_input[0].set_value("Hello?").run()
    assert not at.exception and "recorded" not in everything(at).lower()


def test_the_page_says_that_questions_are_logged_and_for_how_long(monkeypatch, tmp_path):
    text = everything(start(monkeypatch, tmp_path))
    assert "Questions are logged, without names or email addresses, and deleted after 90 days." in text


# ---- when the page can reach a model at all ----


@pytest.mark.parametrize(
    ("is_public", "credential", "used_up", "expected"),
    [
        (False, False, False, None),  # your own machine: your own Databricks login
        (True, False, False, "off"),  # a public host with no model credential never falls back to a login
        (True, True, False, None),
        (True, True, True, "cap"),
        (False, False, True, "cap"),
    ],
)
def test_the_page_knows_why_it_cannot_ask_the_model(monkeypatch, is_public, credential, used_up, expected):
    monkeypatch.setattr(ui, "public", lambda: is_public)
    if credential:
        for name, value in SERVICE.items():
            monkeypatch.setenv(name, value)
    limit = RateLimit(all_per_day=0 if used_up else 100)
    monkeypatch.setattr(chat, "_shared", lambda: (limit, TraceLog()))
    assert chat.idle() == expected
