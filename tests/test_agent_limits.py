"""What keeps a public assistant affordable and private: a cap that survives restarts, logs that expire,
recorded answers for when the live one cannot answer."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from test_agent_planner import Script, assistant, call

from grid.agent import logs, recorded
from grid.agent.planner import Assistant, RateLimit, Reply, TraceLog
from grid.llm.chat import ModelReply

NOW = datetime(2026, 12, 22, 15, 0, tzinfo=UTC)
PEAK = {"metrics": ["demand_peak_mwh"], "regions": ["ERCO"], "start": "2026-12-10", "end": "2026-12-10"}


# ---- the daily cap, kept across restarts ----


def test_the_days_total_is_still_there_after_a_restart(tmp_path):
    state, now = tmp_path / "limits.json", [1000.0]
    before = RateLimit(per_minute=100, per_day=100, all_per_day=3, clock=lambda: now[0], state=state)
    assert [before.check(f"v{n}") for n in range(2)] == [None, None]
    after = RateLimit(per_minute=100, per_day=100, all_per_day=3, clock=lambda: now[0], state=state)
    assert after.everyone == 2  # a new process, the same day
    assert [after.check("w"), after.check("x")] == [None, "all"]
    assert json.loads(state.read_text(encoding="utf-8")) == {"day": 0, "everyone": 3}


def test_a_new_day_starts_the_count_again_even_after_a_restart(tmp_path):
    state, now = tmp_path / "limits.json", [1000.0]
    RateLimit(all_per_day=1, clock=lambda: now[0], state=state).check("v")
    now[0] += 86400
    again = RateLimit(all_per_day=1, clock=lambda: now[0], state=state)
    assert again.everyone == 0 and again.check("v") is None
    assert json.loads(state.read_text(encoding="utf-8"))["day"] == 1


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        '{"day": 0}',
        '{"day": 0, "everyone": -5}',
        '{"day": 0, "everyone": "7"}',
        '{"day": 9, "everyone": 7}',
    ],
)
def test_a_state_file_that_cannot_be_trusted_is_ignored(tmp_path, text):
    state = tmp_path / "limits.json"
    state.write_text(text, encoding="utf-8")
    assert RateLimit(clock=lambda: 1000.0, state=state).everyone == 0


def test_a_state_file_that_cannot_be_written_never_stops_a_question(tmp_path):
    blocked = tmp_path / "limits.json"
    blocked.mkdir()  # a folder where the file should be
    limit = RateLimit(clock=lambda: 1000.0, state=blocked)
    assert limit.check("v") is None and limit.everyone == 1


# ---- what a reply says about why there is no answer ----


def test_a_question_stopped_by_a_limit_says_which_one():
    for limit, which in (
        (RateLimit(all_per_day=0), "all"),
        (RateLimit(per_day=0), "day"),
        (RateLimit(per_minute=0), "minute"),
    ):
        reply = assistant(Script(), limit=limit).ask("What was peak demand in Texas on 10 December?")
        assert reply.refused and reply.limit == which and not reply.failed


def test_a_model_that_fails_leaves_a_reply_that_says_so():
    class Down:
        name = "down"

        def complete(self, messages, tools, timeout=None):
            raise RuntimeError("endpoint unreachable")

    define = {"term": "demand_peak_mwh"}
    endless = [ModelReply(tool_calls=[call("get_definition", define, f"c{n}")]) for n in range(20)]
    for model in (Down(), Script(*endless)):
        reply = assistant(model).ask("What was peak demand in Texas on 10 December?")
        assert reply.failed and reply.limit is None


def test_an_answer_that_works_is_neither_failed_nor_limited():
    reply = assistant(Script(ModelReply(text="Done."))).ask("Hello?")
    assert not reply.failed and reply.limit is None
    assert not Reply("x").failed and Reply("x").limit is None


# ---- logs that expire ----


def line(days_ago: float, **more) -> str:
    return json.dumps({"at": (NOW - timedelta(days=days_ago)).isoformat(), "question": "q", **more})


def test_lines_older_than_ninety_days_are_removed_and_the_rest_kept_as_they_were(tmp_path):
    path = tmp_path / "assistant.jsonl"
    young, edge = line(1), line(89.9, user="u1")
    path.write_text("\n".join([line(91), young, line(400), edge]) + "\n", encoding="utf-8")
    assert logs.prune(path, now=NOW) == 2
    assert path.read_text(encoding="utf-8").splitlines() == [young, edge]
    assert logs.prune(path, now=NOW) == 0  # nothing more to do


def test_a_line_whose_age_cannot_be_read_does_not_stay(tmp_path):
    path = tmp_path / "assistant.jsonl"
    keep = line(2)
    path.write_text(
        "\n".join(["{broken", '{"question": "no time"}', '{"at": "yesterday"}', "", keep]) + "\n",
        encoding="utf-8",
    )
    assert logs.prune(path, now=NOW) == 3
    assert path.read_text(encoding="utf-8").splitlines() == [keep]


def test_a_missing_log_is_not_an_error(tmp_path):
    assert logs.prune(tmp_path / "nothing.jsonl") == 0


def test_times_without_a_zone_are_read_as_utc(tmp_path):
    path = tmp_path / "feedback.jsonl"
    path.write_text(json.dumps({"at": "2026-12-20T10:00:00"}) + "\n", encoding="utf-8")
    assert logs.prune(path, now=NOW) == 0


def test_pruning_each_file_happens_once_a_day(tmp_path):
    path, now = tmp_path / "feedback.jsonl", [10_000_000.0]
    old = datetime.fromtimestamp(now[0], UTC) - timedelta(days=100)
    path.write_text(json.dumps({"at": old.isoformat()}) + "\n", encoding="utf-8")
    logs._done.clear()
    assert logs.prune_daily(path, clock=lambda: now[0], now=datetime.fromtimestamp(now[0], UTC)) == 1
    path.write_text(json.dumps({"at": old.isoformat()}) + "\n", encoding="utf-8")
    assert logs.prune_daily(path, clock=lambda: now[0] + 3600) == 0 and path.read_text(encoding="utf-8")
    assert logs.prune_daily(path, clock=lambda: now[0] + 86401, now=datetime.fromtimestamp(now[0], UTC)) == 1


def test_the_trace_log_cleans_up_when_opened_and_once_a_day_while_it_runs(tmp_path):
    path, now = tmp_path / "assistant.jsonl", [datetime(2026, 12, 22, 15, tzinfo=UTC).timestamp()]
    path.write_text(line(120) + "\n" + line(3) + "\n", encoding="utf-8")
    log = TraceLog(path, clock=lambda: now[0])
    assert len(path.read_text(encoding="utf-8").splitlines()) == 1  # the old one went at once
    now[0] += 91 * 86400  # the log has been running three months
    log.write({"at": datetime.fromtimestamp(now[0], UTC).isoformat(), "question": "new"})
    kept = [json.loads(x)["question"] for x in path.read_text(encoding="utf-8").splitlines()]
    assert kept == ["new"]


def test_the_trace_log_keeps_only_the_latest_events_in_memory(tmp_path):
    log = TraceLog(tmp_path / "t.jsonl")
    for n in range(2500):
        log.write({"at": NOW.isoformat(), "n": n})
    assert len(log.events) == 2000 and log.events[-1]["n"] == 2499
    assert len((tmp_path / "t.jsonl").read_text(encoding="utf-8").splitlines()) == 2500


# ---- recorded answers ----


def entry(question="What is tomorrow's peak in Texas, and how sure are you?", **change) -> dict:
    base = {
        "question": question,
        "text": "Peak is 1,023 MWh.",
        "refused": False,
        "verified": True,
        "results": [{"tool": "get_forecast", "rows": []}],
        "sources": [{"tool": "get_forecast"}],
    }
    return {**base, **change}


def write(path, answers, **top):
    document = {
        "format": 1,
        "recorded_at": "2026-12-22T16:00:00Z",
        "data_as_of": "2026-12-22T13:50:00Z",
        "model": "m",
        "answers": answers,
        **top,
    }
    path.write_text(json.dumps(document), encoding="utf-8")


def test_a_question_is_found_however_it_is_spaced_or_cased(tmp_path):
    path = tmp_path / "recorded.json"
    write(path, [entry()])
    answers = recorded.load(path)
    found = recorded.find("  what is TOMORROW'S peak in texas,  and how sure are you? ", answers)
    assert found["text"] == "Peak is 1,023 MWh." and found["recorded_at"] == "2026-12-22T16:00:00Z"
    assert found["data_as_of"] == "2026-12-22T13:50:00Z" and found["model"] == "m"
    assert recorded.find("What about Texas?", answers) is None


@pytest.mark.parametrize(
    "answer",
    [
        entry(verified=False),
        entry(refused=True),
        entry(text=7),
        entry(results="rows"),
        entry(sources=None),
        {"question": "no text"},
    ],
)
def test_an_answer_that_was_not_checked_is_never_shown_as_recorded(tmp_path, answer):
    path = tmp_path / "recorded.json"
    write(path, [answer, entry("Which region used the most electricity in 2025?")])
    assert list(recorded.load(path)) == ["which region used the most electricity in 2025?"]


@pytest.mark.parametrize("text", ["", "not json", "[]", '{"format": 2}', '{"format": 1}'])
def test_a_missing_or_damaged_file_gives_no_recorded_answers(tmp_path, text):
    path = tmp_path / "recorded.json"
    assert recorded.load(path) == {}
    path.write_text(text, encoding="utf-8")
    assert recorded.load(path) == {}


def test_only_checked_answers_with_data_behind_them_can_be_recorded(tmp_path):
    path = tmp_path / "recorded.json"
    for bad in (entry(verified=False), entry(refused=True), entry(sources=[])):
        with pytest.raises(ValueError):
            recorded.dump(path, [bad], recorded_at=NOW, data_as_of=NOW, model="m")
    assert not path.exists()
    recorded.dump(path, [entry()], recorded_at=NOW, data_as_of=NOW - timedelta(hours=1), model="m")
    saved = recorded.load(path)[recorded.key(entry()["question"])]
    assert recorded.when(saved["data_as_of"]) == NOW - timedelta(hours=1)


def test_the_recorded_answers_in_the_repository_pass_the_number_check_against_their_own_data():
    from grid.agent.verifier import verify

    answers = recorded.load()
    if not answers:
        pytest.skip("nothing recorded yet")
    assert set(answers) == {recorded.key(q) for q in recorded.EXAMPLES}
    for saved in answers.values():
        day = recorded.when(saved["recorded_at"]).date()
        assert verify(saved["text"], saved["results"], saved["question"], day).ok, saved["question"]
        assert saved["sources"] and all(s["sql"] for s in saved["sources"])
        assert "SECRET" not in json.dumps(saved) and "dapi" not in json.dumps(saved)


def test_an_assistant_still_builds_from_the_state_file_and_log_the_page_uses(tmp_path):
    state, log = tmp_path / "limits.json", tmp_path / "assistant.jsonl"
    a = assistant(Script(ModelReply(text="Done.")), limit=RateLimit(state=state), log=TraceLog(log))
    assert isinstance(a, Assistant) and a.ask("Hello?").text == "Done." and state.exists() and log.exists()


# ---- who may reach the model ----


def test_the_service_identity_needs_all_three_settings(monkeypatch):
    from grid.llm import chat

    names = ("LLM_CLIENT_ID", "LLM_CLIENT_SECRET", "DATABRICKS_HOST")
    for name in names:
        monkeypatch.delenv(name, raising=False)
    assert not chat.service_identity() and chat.default_post() is chat.cli_post
    for missing in names:
        for name in names:
            monkeypatch.setenv(name, "x")
        monkeypatch.delenv(missing)
        assert not chat.service_identity() and chat.default_post() is chat.cli_post, missing
    monkeypatch.setenv(missing, "x")
    assert chat.service_identity() and chat.default_post() is chat.http_post


def test_asking_whether_the_day_is_used_up_does_not_use_it_up():
    limit = RateLimit(all_per_day=2, clock=lambda: 1000.0)
    assert [limit.exhausted() for _ in range(5)] == [False] * 5 and limit.everyone == 0
    limit.check("a"), limit.check("b")
    assert limit.exhausted()


# ---- the weekly look at the log ----


def test_the_log_report_counts_the_last_week_and_flags_more_than_five_per_cent_unchecked():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import log_report

    def event(days_ago, **more):
        return json.dumps({"at": (NOW - timedelta(days=days_ago)).isoformat(), "seconds": 4, **more})

    lines = (
        [event(1, verified=True) for _ in range(18)]
        + [event(2, verified=False)]
        + [event(3, refused=True, verified=True)]
        + [event(40, verified=False)]  # too old
        + ["{broken", json.dumps({"verified": False})]  # no time: left out
    )
    report = log_report.summarise(lines, NOW, 7)
    assert report["questions"] == 20 and report["refused"] == 1 and report["answered"] == 19
    assert report["unverified"] == 1 and round(report["unverified_pct"], 1) == 5.3
    assert report["median_seconds"] == 4
    assert log_report.summarise([], NOW, 7)["unverified_pct"] == 0.0
