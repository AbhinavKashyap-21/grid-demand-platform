"""The daily check: each rule from what it is shown, and the issues it opens, with no network."""

import json
import subprocess
from datetime import UTC, date, datetime, timedelta

import pandas as pd
import pytest

from grid.ops import alerts, watchdog
from grid.ops.watchdog import Finding, Job, Run

ZONES = {
    "ERCO": "America/Chicago",
    "CISO": "America/Los_Angeles",
    "PJM": "America/New_York",
    "MISO": "America/Chicago",
    "NYIS": "America/New_York",
}
NOW = datetime(2026, 12, 23, 15, 5, tzinfo=UTC)  # the check, five past three
TOMORROW = date(2026, 12, 24)


def keys(findings, alert=None) -> list[str]:
    return [f.key for f in findings if alert is None or f.alert == alert]


# ---- the daily run ----


def run(extract="success", finished=(14, 0), publish="success") -> Run:
    done = datetime(2026, 12, 23, *finished, tzinfo=UTC) if finished else None
    jobs = {watchdog.EXTRACT_JOB: Job(extract, done)}
    if publish is not None:
        jobs[watchdog.PUBLISH_JOB] = Job(publish, done)
    return Run("https://example.test/run/1", jobs)


def test_a_run_that_finished_in_time_is_fine():
    assert watchdog.check_daily_run(run(), NOW) == []
    assert watchdog.check_daily_run(run(finished=(14, 15)), NOW) == []  # on the deadline is on time


@pytest.mark.parametrize("conclusion", ["failure", "cancelled", "timed_out"])
def test_a_run_that_did_not_succeed_is_an_alert_with_a_link(conclusion):
    (found,) = watchdog.check_daily_run(run(extract=conclusion), NOW)
    assert found.alert and found.key == "daily-run" and conclusion in found.detail
    assert "https://example.test/run/1" in found.detail and found.runbook == "daily-run-failed.md"


def test_a_run_that_finished_after_the_deadline_is_an_alert():
    (found,) = watchdog.check_daily_run(run(finished=(14, 16)), NOW)
    assert found.alert and "14:16" in found.detail and "14:15 UTC" in found.detail


def test_a_run_that_has_not_finished_or_never_started_is_an_alert_after_the_deadline():
    for missing in (run(extract=None, finished=None), Run("https://example.test/run/2"), None):
        (found,) = watchdog.check_daily_run(missing, NOW)
        assert found.alert and found.key == "daily-run"


def test_before_the_deadline_not_yet_is_not_an_alert():
    early = datetime(2026, 12, 23, 13, 30, tzinfo=UTC)
    for missing in (run(extract=None, finished=None), None):
        (found,) = watchdog.check_daily_run(missing, early)
        assert not found.alert
    assert keys(watchdog.check_daily_run(run(extract="failure"), early), alert=True) == ["daily-run"]


def test_a_failed_publish_step_is_its_own_alert_and_a_skipped_one_is_not():
    assert keys(watchdog.check_daily_run(run(publish="failure"), NOW)) == ["snapshot-publish"]
    assert watchdog.check_daily_run(run(publish="skipped"), NOW) == []
    assert watchdog.check_daily_run(run(publish=None), NOW) == []
    both = watchdog.check_daily_run(run(extract="failure", publish="cancelled"), NOW)
    assert keys(both) == ["daily-run", "snapshot-publish"]


# ---- the snapshot ----


def manifest(hours_ago: float) -> dict:
    built = NOW - timedelta(hours=hours_ago)
    return {"built_at": built.strftime("%Y-%m-%dT%H:%M:%SZ")}


def test_a_snapshot_built_today_is_fresh_and_a_day_old_one_still_is():
    assert watchdog.check_snapshot(manifest(1), NOW) == []
    assert watchdog.check_snapshot(manifest(25.9), NOW) == []


def test_a_snapshot_older_than_the_limit_is_stale_and_says_how_old():
    (found,) = watchdog.check_snapshot(manifest(30), NOW)
    assert found.alert and found.key == "snapshot-stale" and "30 hours ago" in found.detail
    assert "2026-12-22 09:05 UTC" in found.detail and found.runbook == "snapshot-stale.md"


def test_a_snapshot_that_cannot_be_read_is_an_alert_with_the_reason():
    (found,) = watchdog.check_snapshot(None, NOW, "the manifest did not match")
    assert found.alert and found.key == "snapshot-unreadable" and "did not match" in found.detail


# ---- tomorrow's forecast ----


def table(*, region_days=None, method="model", hours=24) -> pd.DataFrame:
    """A forecast table with `hours` rows for each region's tomorrow, plus the day before it."""
    rows = []
    for region, zone in ZONES.items():
        for day in (watchdog.tomorrow(NOW, zone) - timedelta(days=1), watchdog.tomorrow(NOW, zone)):
            n = hours if day == watchdog.tomorrow(NOW, zone) else 24
            for hour in range(n):
                rows.append(
                    {"region_code": region, "local_date": pd.Timestamp(day), "method": method, "hour": hour}
                )
    frame = pd.DataFrame(rows)
    return frame if region_days is None else frame[frame["region_code"].isin(region_days)]


def test_a_complete_forecast_for_every_region_is_fine():
    assert watchdog.check_forecast(table(), ZONES, NOW) == []


def test_a_region_with_no_forecast_for_tomorrow_is_named():
    (found,) = watchdog.check_forecast(table(region_days=["ERCO", "PJM", "MISO", "NYIS"]), ZONES, NOW)
    assert found.alert and found.key == "forecast-missing"
    assert "CISO: 0 of 24 hours for 2026-12-24" in found.detail and "ERCO" not in found.detail


def test_a_half_written_forecast_counts_as_missing():
    (found,) = watchdog.check_forecast(table(hours=17), ZONES, NOW)
    assert "17 of 24 hours" in found.detail and found.key == "forecast-missing"


def test_a_forecast_that_is_only_yesterdays_is_missing_not_late():
    yesterdays = table()
    yesterdays["local_date"] = yesterdays["local_date"] - pd.Timedelta(days=1)  # nothing for tomorrow
    assert keys(watchdog.check_forecast(yesterdays, ZONES, NOW)) == ["forecast-missing"]


def test_missing_before_the_deadline_is_a_notice_not_an_alert():
    early = datetime(2026, 12, 23, 14, 30, tzinfo=UTC)
    (found,) = watchdog.check_forecast(table(region_days=["ERCO"]), ZONES, early)
    assert not found.alert


def test_a_fallback_forecast_is_an_alert_naming_the_method_and_regions():
    frame = table()
    frame.loc[(frame["region_code"] == "NYIS") & (frame["local_date"].dt.date == TOMORROW), "method"] = (
        "naive_48h"
    )
    (found,) = watchdog.check_forecast(frame, ZONES, NOW)
    assert found.alert and found.key == "fallback-used" and "NYIS: naive_48h for 2026-12-24" in found.detail
    assert "CISO" not in found.detail


def test_the_length_of_a_local_day_follows_the_clocks():
    assert watchdog.local_hours(date(2026, 12, 24), "America/Chicago") == 24
    assert watchdog.local_hours(date(2026, 3, 8), "America/Chicago") == 23  # clocks forward
    assert watchdog.local_hours(date(2026, 11, 1), "America/New_York") == 25  # clocks back
    on_the_day = datetime(2026, 3, 7, 15, 5, tzinfo=UTC)
    assert watchdog.tomorrow(on_the_day, "America/Chicago") == date(2026, 3, 8)


def test_tomorrow_is_the_regions_own_tomorrow_not_utcs():
    just_after_midnight_utc = datetime(2026, 12, 24, 1, 0, tzinfo=UTC)  # still the 23rd in Texas
    assert watchdog.tomorrow(just_after_midnight_utc, "America/Chicago") == date(2026, 12, 24)
    assert watchdog.tomorrow(just_after_midnight_utc, "UTC") == date(2026, 12, 25)


# ---- quality and model error ----


def test_a_little_quarantine_is_fine_and_a_lot_is_an_alert_with_the_reasons():
    daily = pd.DataFrame({"hours": [24] * 1000})
    small = pd.DataFrame({"reason": ["value is not a number"], "rows": [100]})
    assert watchdog.check_quarantine(small, daily) == []  # 0.4%
    big = pd.DataFrame(
        {"reason": ["value is not a number", "demand is not above zero", "x"], "rows": [300, 200, 50]}
    )
    (found,) = watchdog.check_quarantine(big, daily)
    assert found.alert and "550 rows" in found.detail and "2.2" in found.detail
    assert "value is not a number: 300" in found.detail and found.runbook == "quality-gate-blocked.md"


def test_no_quarantine_and_no_data_never_divide_by_zero():
    nothing = pd.DataFrame({"reason": [], "rows": []})
    assert watchdog.check_quarantine(nothing, pd.DataFrame({"hours": []})) == []


REFERENCE = {"ERCO": 4.0, "PJM": 4.0}


def scored(region: str, days: int, wape: float, inside: float = 0.8) -> pd.DataFrame:
    end = pd.Timestamp(NOW.date()) - pd.Timedelta(days=1)
    dates = [end - pd.Timedelta(days=n) for n in range(days)]
    return pd.DataFrame(
        {
            "region_code": region,
            "local_date": dates,
            "source": "model",
            "hours": 24,
            "actual_mwh": 1000.0,
            "abs_error_mwh": 10 * wape,
            "hours_in_range": 24 * inside,
        }
    )


def test_a_model_as_good_as_its_backtest_is_fine():
    both = pd.concat([scored("ERCO", 30, 4.5), scored("PJM", 30, 3.8)])
    assert keys(watchdog.check_accuracy(both, REFERENCE, NOW), alert=True) == []


def test_error_above_one_and_a_half_times_the_backtest_is_an_alert_for_that_region():
    both = pd.concat([scored("ERCO", 30, 6.5), scored("PJM", 30, 3.8)])
    (found,) = watchdog.check_accuracy(both, REFERENCE, NOW)
    assert found.alert and found.key == "model-error" and "ERCO: 6.5% against 4.0%" in found.detail
    assert "PJM" not in found.detail


def test_the_error_limit_is_not_crossed_by_exactly_one_and_a_half_times():
    assert (
        watchdog.check_accuracy(pd.concat([scored("ERCO", 30, 6.0), scored("PJM", 30, 4.0)]), REFERENCE, NOW)
        == []
    )


def test_coverage_outside_seventy_to_ninety_is_an_alert():
    for inside in (0.6, 0.95):
        both = pd.concat([scored("ERCO", 30, 4.0, inside), scored("PJM", 30, 4.0)])
        (found,) = watchdog.check_accuracy(both, REFERENCE, NOW)
        assert found.alert and found.key == "model-coverage" and "ERCO" in found.detail
    edge = pd.concat([scored("ERCO", 30, 4.0, 0.7), scored("PJM", 30, 4.0, 0.9)])
    assert watchdog.check_accuracy(edge, REFERENCE, NOW) == []


def test_too_few_scored_days_is_a_notice_not_an_alert():
    few = pd.concat([scored("ERCO", 5, 40.0, 0.1), scored("PJM", 3, 40.0, 0.1)])
    found = watchdog.check_accuracy(few, REFERENCE, NOW)
    assert keys(found) == ["model-waiting"] and not found[0].alert
    assert "ERCO" in found[0].detail and "PJM" in found[0].detail


def test_only_the_models_own_rows_are_judged_and_old_rows_are_left_out():
    old = scored("ERCO", 30, 4.0).assign(local_date=lambda f: f["local_date"] - pd.Timedelta(days=60))
    operator = scored("ERCO", 30, 90.0).assign(source="operator")
    assert keys(watchdog.check_accuracy(pd.concat([old, operator]), REFERENCE, NOW), alert=True) == []


def test_the_backtest_numbers_cover_every_region_in_the_seeds():
    reference = watchdog.load_reference()
    assert set(reference) == set(ZONES) and all(2 < v < 8 for v in reference.values())


# ---- the public app ----


def answer(**by_path):
    def get(url):
        path = "/" + url.split("//", 1)[1].split("/", 1)[1]
        result = by_path[path]
        if isinstance(result, Exception):
            raise result
        return result

    return get


def test_a_host_that_answers_the_health_path_with_its_own_page_still_counts_as_answering():
    page = "<!doctype html>\n<html lang=\"en\">"
    both = {"/_stcore/health": (200, page), "/": (200, page)}
    assert watchdog.check_app("https://demo.example.app", answer(**both)) == []


def test_a_healthy_public_app_is_fine():
    get = answer(**{"/_stcore/health": (200, "ok"), "/": (200, "<html>")})
    assert watchdog.check_app("https://demo.example.app/", get) == []


@pytest.mark.parametrize(
    "replies",
    [
        {"/_stcore/health": (200, "not ok"), "/": (200, "")},
        {"/_stcore/health": (503, "ok"), "/": (200, "")},
        {"/_stcore/health": (200, "ok"), "/": (302, "")},
        {"/_stcore/health": TimeoutError("slow"), "/": (200, "")},
        {"/_stcore/health": (200, "ok"), "/": ConnectionRefusedError("no")},
    ],
)
def test_a_public_app_that_does_not_answer_properly_is_an_alert(replies):
    (found,) = watchdog.check_app("https://demo.example.app", answer(**replies))
    assert found.alert and found.key == "app-down" and "https://demo.example.app" in found.detail
    assert found.runbook == "public-app-down.md"


# ---- the issues ----


def f(key: str, alert=True) -> Finding:
    return Finding(key, f"Problem {key}", f"detail of {key}", "daily-run-failed.md", alert)


def test_a_new_problem_opens_an_issue_and_one_that_goes_on_gets_a_comment():
    todo = alerts.plan([f("a"), f("b")], [{"number": 7, "title": "Watchdog: Problem b"}])
    assert [x.key for x in todo.create] == ["a"]
    assert [(n, x.key) for n, x in todo.update] == [(7, "b")] and todo.close == []


def test_a_problem_that_is_over_closes_its_issue_and_notices_do_not_open_any():
    open_issues = [
        {"number": 3, "title": "Watchdog: Problem gone"},
        {"number": 4, "title": "Watchdog: Problem a"},
    ]
    todo = alerts.plan([f("a"), f("note", alert=False)], open_issues)
    assert todo.close == [3] and todo.create == [] and [n for n, _ in todo.update] == [4]


def test_the_issue_says_what_to_do_and_where_it_came_from():
    body = alerts.issue_body(f("a"), "owner/name", "https://example.test/run/9")
    assert "detail of a" in body and "https://example.test/run/9" in body
    assert "https://github.com/owner/name/blob/main/docs/runbooks/daily-run-failed.md" in body
    assert "What to do" not in alerts.issue_body(Finding("k", "t", "d"), "o/n", "u")


class FakeGh:
    """`gh` as a list of calls and canned answers, so no command ever leaves the machine."""

    def __init__(self, issues=(), fail_on=None):
        self.calls, self.issues, self.fail_on = [], list(issues), fail_on  # fail_on: e.g. ("issue", "create")

    def __call__(self, command, **kwargs):
        self.calls.append(command)
        assert command[0] == "gh" and command[-2:] == ["--repo", "owner/name"]
        if self.fail_on and command[1:3] == list(self.fail_on):
            return subprocess.CompletedProcess(command, 1, "", "HTTP 403: Resource not accessible")
        out = json.dumps(self.issues) if command[1:3] == ["issue", "list"] else ""
        return subprocess.CompletedProcess(command, 0, out, "")


def test_applying_the_plan_creates_comments_and_closes():
    fake = FakeGh(
        [{"number": 7, "title": "Watchdog: Problem b"}, {"number": 8, "title": "Watchdog: Problem old"}]
    )
    failed = alerts.apply([f("a"), f("b")], alerts.GitHub("owner/name", fake), "https://example.test/run/9")
    assert failed == []
    verbs = [(c[1], c[2]) for c in fake.calls]
    assert verbs == [
        ("label", "create"),
        ("issue", "list"),
        ("issue", "create"),
        ("issue", "comment"),
        ("issue", "close"),
    ]
    create = fake.calls[2]
    assert create[create.index("--title") + 1] == "Watchdog: Problem a" and "--label" in create
    assert fake.calls[3][3] == "7" and fake.calls[4][3] == "8"


def test_an_alert_that_could_not_be_delivered_is_reported_not_swallowed():
    fake = FakeGh(fail_on=("issue", "create"))
    failed = alerts.apply([f("a")], alerts.GitHub("owner/name", fake), "run")
    assert len(failed) == 1 and "Problem a" in failed[0] and "403" in failed[0]
    unreadable = alerts.apply([f("a")], alerts.GitHub("owner/name", FakeGh(fail_on=("issue", "list"))), "run")
    assert len(unreadable) == 1 and "could not read the open issues" in unreadable[0]


def test_one_failed_step_does_not_stop_the_others():
    fake = FakeGh([{"number": 8, "title": "Watchdog: Problem old"}], fail_on=("issue", "create"))
    failed = alerts.apply([f("a")], alerts.GitHub("owner/name", fake), "run")
    assert len(failed) == 1 and any(c[1:3] == ["issue", "close"] for c in fake.calls)


# ---- reading GitHub Actions, and the order the script does things in ----


def actions_api(runs, jobs):
    """`gh api` answering from two canned documents, by the path it is asked for."""

    def fake(command, **kwargs):
        assert command[:2] == ["gh", "api"]
        path = command[2]
        body = {"workflow_runs": runs} if "/workflows/daily.yml/runs" in path else {"jobs": jobs}
        assert "/workflows/daily.yml/runs" in path or path.endswith("/actions/runs/22/jobs?per_page=30")
        return subprocess.CompletedProcess(command, 0, json.dumps(body), "")

    return fake


def test_the_newest_run_of_today_is_read_with_how_each_job_ended():
    runs = [
        {"id": 11, "created_at": "2026-12-22T13:10:00Z", "html_url": "https://example.test/old"},
        {"id": 21, "created_at": "2026-12-23T13:12:00Z", "html_url": "https://example.test/first"},
        {"id": 22, "created_at": "2026-12-23T14:40:00Z", "html_url": "https://example.test/rerun"},
    ]
    jobs = [
        {"name": "extract-and-run", "conclusion": "success", "completed_at": "2026-12-23T14:55:09Z"},
        {"name": "publish", "conclusion": None, "completed_at": None},
    ]
    found = alerts.GitHub("owner/name", actions_api(runs, jobs)).daily_run(NOW)
    assert found.url == "https://example.test/rerun"
    assert found.jobs["extract-and-run"] == Job("success", datetime(2026, 12, 23, 14, 55, 9, tzinfo=UTC))
    assert found.jobs["publish"] == Job(None, None)
    assert [x.key for x in watchdog.check_daily_run(found, NOW)] == ["daily-run"]  # finished after 14:15


def test_a_day_with_no_run_reads_as_none_and_a_failed_gh_call_is_an_error():
    older = [{"id": 11, "created_at": "2026-12-22T13:10:00Z", "html_url": "x"}]
    assert alerts.GitHub("owner/name", actions_api(older, [])).daily_run(NOW) is None

    def refused(command, **kwargs):
        return subprocess.CompletedProcess(command, 1, "", "HTTP 403: Resource not accessible by integration")

    with pytest.raises(RuntimeError, match="403"):
        alerts.GitHub("owner/name", refused).daily_run(NOW)


@pytest.fixture
def script(monkeypatch):
    import sys
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    sys.modules.pop("watchdog", None)  # not grid.ops.watchdog: the script of the same name
    import watchdog as module

    return module


def test_stale_data_is_reported_once_and_the_rules_that_read_it_are_left_out(monkeypatch, script, tmp_path):
    class Github:
        def daily_run(self, now):
            return run()

    stale = {"built_at": (NOW - timedelta(hours=40)).strftime("%Y-%m-%dT%H:%M:%SZ")}
    monkeypatch.setattr(script, "read_snapshot", lambda folder: (stale, {}, ""))
    monkeypatch.delenv("PUBLIC_APP_URL", raising=False)
    found = script.findings_now(NOW, Github(), tmp_path)
    assert keys(found) == ["snapshot-stale", "app-unchecked"]
    assert [x.alert for x in found] == [True, False]


def test_a_snapshot_that_cannot_be_read_is_an_alert_and_the_public_app_is_asked_when_it_has_an_address(
    monkeypatch, script, tmp_path
):
    class Github:
        def daily_run(self, now):
            return None

    asked = []
    monkeypatch.setattr(script, "read_snapshot", lambda folder: (None, {}, "no manifest was downloaded"))
    monkeypatch.setattr(script, "fetch", lambda url: asked.append(url) or (200, "ok"))
    monkeypatch.setenv("PUBLIC_APP_URL", "https://demo.example.app")
    found = script.findings_now(NOW, Github(), tmp_path)
    assert keys(found) == ["daily-run", "snapshot-unreadable"]
    assert asked == ["https://demo.example.app/_stcore/health", "https://demo.example.app/"]


def test_the_report_names_every_alert_notice_and_failure_to_deliver(script):
    text = script.report([f("a"), f("b", alert=False)], ["issue create: HTTP 403"])
    assert "| Problem a | ALERT |" in text and "| Problem b | notice |" in text
    assert "| Could not deliver | FAILED | issue create: HTTP 403 |" in text
    assert "Everything checked | ok" in script.report([], [])


# ---- the smoke check, against a little server of our own ----


@pytest.fixture
def site():
    """A server on this machine that answers like an open app, a sleeping one, or one behind a sign-in."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    mode = {"name": "open"}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if mode["name"] == "signin" and self.path == "/":
                self.send_response(302)
                self.send_header("Location", f"http://localhost:{self.server.server_port}/login")
            elif self.path == "/login":
                self.send_response(200)
            elif self.path == "/_stcore/health" and mode["name"] != "down":
                self.send_response(200)
            elif self.path == "/" and mode["name"] != "down":
                self.send_response(200)
            else:
                self.send_response(503)
            self.end_headers()
            if self.path == "/_stcore/health":
                self.wfile.write(b"ok")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield mode, f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_an_open_app_passes_the_smoke_check_and_a_down_one_fails_it(site, script):
    import smoke

    mode, url = site
    assert smoke.check(url) == []
    mode["name"] = "down"
    problems = smoke.check(url)
    assert len(problems) == 1 and "answered 503" in problems[0]


def test_an_address_that_sends_visitors_elsewhere_fails_the_smoke_check(site, script):
    import smoke

    mode, url = site
    mode["name"] = "signin"
    (problem,) = smoke.check(url)
    assert "sent the visitor to" in problem and "/login" in problem and "not open to everyone" in problem
