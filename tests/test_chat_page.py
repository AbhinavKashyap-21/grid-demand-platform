"""The Ask page, run by Streamlit's own test runner with a scripted model and the synthetic frames."""

import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest
from test_agent_planner import Script, call
from test_agent_tools import frames

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "app")]

from views import chat  # noqa: E402

from grid.agent.backend import SnapshotBackend  # noqa: E402
from grid.agent.planner import Assistant, RateLimit, TraceLog  # noqa: E402
from grid.agent.tools import Toolbox  # noqa: E402
from grid.llm.chat import ModelReply  # noqa: E402

FORECAST = {"region": "ERCO", "local_date": "2026-12-23"}
BY_REGION = {
    "metrics": ["demand_total_mwh"],
    "group_by": ["region"],
    "start": "2026-01-01",
    "end": "2026-12-21",
}
BY_YEAR = {"metrics": ["demand_total_mwh"], "regions": ["ERCO"], "group_by": ["year"]}


def page():
    from views import chat

    chat.page()


def start(monkeypatch, tmp_path, model=None, dark=False) -> AppTest:
    """The page with the model replaced by a script; no waiting between words."""
    if model is not None:
        box = Toolbox(SnapshotBackend(frames(), datetime(2026, 12, 22, 14, tzinfo=UTC)), date(2026, 12, 22))
        assistant = Assistant(model, box, TraceLog(tmp_path / "assistant.jsonl"), RateLimit())
        monkeypatch.setattr(chat, "make_assistant", lambda: assistant)
    monkeypatch.setattr(chat, "words", lambda text: iter([text]))
    monkeypatch.setattr(chat, "LOGS", tmp_path)
    at = AppTest.from_function(page, default_timeout=30)
    at.session_state["dark"] = dark
    return at.run()


def ask(at: AppTest, question: str) -> AppTest:
    return at.chat_input[0].set_value(question).run()


def everything(at: AppTest) -> str:
    """All the text the page shows, so a leak anywhere is found."""
    parts = [e.value for e in (*at.markdown, *at.caption, *at.text, *at.code, *at.error, *at.exception)]
    for message in at.chat_message:
        parts += [e.value for e in (*message.markdown, *message.caption, *message.text, *message.code)]
    parts += [h.proto.body for h in at.get("html")]
    return "\n".join(str(p) for p in parts)


def reply_after(at: AppTest):
    return at.chat_message[-1]


def test_the_page_opens_with_a_few_example_questions_and_a_limited_box(monkeypatch, tmp_path):
    at = start(monkeypatch, tmp_path)
    assert not at.exception
    assert 4 <= len(at.button) <= 6 and [b.label for b in at.button] == chat.EXAMPLES[: len(at.button)]
    assert at.chat_input[0].max_chars == 500
    assert "Forecasts are estimates" in everything(at)


def test_an_example_asks_its_question_and_the_answer_comes_with_a_chart_and_sources(monkeypatch, tmp_path):
    model = Script(
        ModelReply(tool_calls=[call("get_forecast", FORECAST)]),
        ModelReply(text="Tomorrow's peak in Texas is expected at 1,023 MWh."),
    )
    at = start(monkeypatch, tmp_path, model)
    at.button(key="example-0").click().run()
    assert not at.exception
    assert [m.name for m in at.chat_message] == ["user", "assistant"]
    assert at.chat_message[0].text[0].value == chat.EXAMPLES[0]
    assert "1,023 MWh" in at.chat_message[1].markdown[0].value
    assert len(at.get("plotly_chart")) == 1
    text = everything(at)
    assert "src-chip" in text and "Forecasts" in text  # the sources chip
    assert "query q_" in text and "data as of 22 Dec 2026 14:00 UTC" in text  # the query behind the answer
    assert not at.button  # the examples go once a conversation starts


def test_what_a_person_types_is_shown_as_plain_text_never_as_markup(monkeypatch, tmp_path):
    model = Script(ModelReply(tool_calls=[call("decline", {"reason": "out_of_scope", "message": "Sorry."})]))
    at = start(monkeypatch, tmp_path, model)
    typed = "<script>alert(1)</script> **bold** $x$"
    ask(at, typed)
    assert at.chat_message[0].text[0].value == typed
    assert not at.exception


def test_a_refusal_is_polite_and_has_no_chart_sources_or_rating(monkeypatch, tmp_path):
    polite = "I can't predict blackouts. I can show demand forecasts for Texas instead."
    model = Script(ModelReply(tool_calls=[call("decline", {"reason": "out_of_scope", "message": polite})]))
    at = start(monkeypatch, tmp_path, model)
    ask(at, "Will there be a blackout in Texas next week?")
    assert reply_after(at).markdown[0].value == polite
    assert not at.get("plotly_chart")
    assert "src-chip" not in everything(at) and not at.get("button_group")


def test_an_unavailable_assistant_never_shows_an_error_or_a_secret(monkeypatch, tmp_path):
    at = start(monkeypatch, tmp_path)

    def broken():
        raise RuntimeError("Traceback: token dapi-SECRET-123 at https://example.internal/api")

    monkeypatch.setattr(chat, "make_assistant", broken)
    ask(at, "What was peak demand in PJM yesterday?")
    text = everything(at)
    assert not at.exception and not at.error
    assert "not available right now" in text
    assert "SECRET" not in text and "Traceback" not in text and "example.internal" not in text


def test_an_answer_that_fails_the_check_is_shown_as_a_table_with_a_note(monkeypatch, tmp_path):
    wrong = ModelReply(text="Peak demand was 9,999 MWh.")
    model = Script(ModelReply(tool_calls=[call("query_metrics", BY_REGION)]), wrong, wrong)
    at = start(monkeypatch, tmp_path, model)
    ask(at, "Which region used the most electricity this year?")
    message = reply_after(at)
    assert "could not check a written answer" in message.caption[0].value
    table = message.markdown[0].value
    assert "|" in table and "9,999" not in table and "ERCO" in table and "PJM" in table


@pytest.mark.parametrize("dark", [False, True])
@pytest.mark.parametrize(
    ("tool", "args", "kind"),
    [
        ("get_forecast", FORECAST, "band"),
        ("query_metrics", BY_REGION, "bar"),
        ("query_metrics", BY_YEAR, "line"),
    ],
)
def test_every_kind_of_chart_draws_in_both_themes(monkeypatch, tmp_path, dark, tool, args, kind):
    model = Script(ModelReply(tool_calls=[call(tool, args)]), ModelReply(text="Here is the picture."))
    at = start(monkeypatch, tmp_path, model, dark=dark)
    ask(at, "Show me the numbers")
    assert not at.exception
    drawn = at.get("plotly_chart")
    assert len(drawn) == 1
    figure = json.loads(drawn[0].proto.spec)
    assert figure["layout"]["paper_bgcolor"] == "rgba(0,0,0,0)"
    assert len(figure["data"]) == {"band": 3, "bar": 1, "line": 1}[kind]


def test_the_numbers_beside_a_chart_are_described_for_screen_readers(monkeypatch, tmp_path):
    model = Script(ModelReply(tool_calls=[call("query_metrics", BY_REGION)]), ModelReply(text="Done."))
    at = start(monkeypatch, tmp_path, model)
    ask(at, "Compare the regions")
    assert "class='sr-only'>Bar chart of Total demand by region." in everything(at)


def test_dollar_signs_are_escaped_so_they_do_not_start_a_formula():
    assert chat.escape("Costs $5 and $6") == "Costs \\$5 and \\$6"


def test_a_rating_is_logged_with_the_question_and_the_query_ids(monkeypatch, tmp_path):
    message = {"question": "Peak in Texas?", "sources": [{"query_id": "q_abc"}, {"query_id": "q_def"}]}
    line = chat.feedback_line(message, 1, "u1")
    assert (line["rating"], line["question"], line["queries"], line["user"]) == (
        "up",
        "Peak in Texas?",
        ["q_abc", "q_def"],
        "u1",
    )
    assert chat.feedback_line(message, 0, None)["rating"] == "down"
    assert chat.feedback_line(message, None, None)["rating"] is None
