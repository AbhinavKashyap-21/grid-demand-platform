"""The app on a public host: where its data comes from, what it says about it, and the publishing scripts."""

import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
from test_agent_tools import frames
from test_publish import manifest_for

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "scripts")]

import ui  # noqa: E402

from grid import publish  # noqa: E402
from grid.agent.backend import SnapshotBackend  # noqa: E402


@pytest.fixture
def folder(monkeypatch, tmp_path):
    """A snapshot folder of the app's own, with nothing in it, and no public setting."""
    monkeypatch.delenv("GRID_PUBLIC", raising=False)
    monkeypatch.setattr(ui, "SNAPSHOT", tmp_path / "snapshot")
    publish.reset()
    return ui.SNAPSHOT


SAME = {name: b"data" for name in publish.names()}  # what fill() writes, so that a manifest can match it


def fill(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in publish.names():
        (folder / name).write_bytes(b"data")


# ---- where the data comes from ----


def test_a_snapshot_on_disk_is_used_as_it_is_and_the_network_is_not_asked(monkeypatch, folder):
    fill(folder)
    monkeypatch.setattr(publish, "fetch", lambda *a, **k: pytest.fail("the network was asked"))
    assert ui.complete() and not ui.public()
    assert ui.sync_snapshot() is None


def test_without_a_snapshot_the_published_one_is_fetched_into_the_same_folder(monkeypatch, folder):
    asked = []
    outcome = publish.Outcome("updated", "2026-12-22T13:50:00Z")

    def fetch(url, where):
        asked.append((url, where))
        return outcome

    monkeypatch.setattr(publish, "fetch", fetch)
    assert not ui.complete()
    assert ui.sync_snapshot() == outcome
    assert asked == [(publish.snapshot_url(), folder)]


def test_a_public_host_keeps_looking_for_a_newer_snapshot(monkeypatch, folder):
    fill(folder)
    seen = []

    def fetch(url, where):
        seen.append(where)
        return publish.Outcome("unchanged")

    monkeypatch.setattr(publish, "fetch", fetch)
    monkeypatch.setenv("GRID_PUBLIC", "1")
    assert ui.public() and ui.sync_snapshot().status == "unchanged"
    monkeypatch.delenv("GRID_PUBLIC")
    (folder / publish.MARKER).touch()  # files that came from the published snapshot
    assert ui.public() and ui.sync_snapshot().status == "unchanged"
    assert seen == [folder, folder]


def test_the_time_shown_for_the_data_is_its_build_time_not_when_it_was_copied(folder):
    fill(folder)
    os.utime(folder / "quarantine.parquet", (1_700_000_000, 1_700_000_000))
    assert ui.snapshot_time() == datetime.fromtimestamp(1_700_000_000, UTC)
    publish.write_manifest(folder, manifest_for(SAME, "2026-12-22T13:50:00Z"))
    assert ui.snapshot_time() == datetime(2026, 12, 22, 13, 50, tzinfo=UTC)


def test_the_assistant_dates_its_answers_by_the_build_time_too(monkeypatch, folder):
    fill(folder)
    by_file = {"demand_daily": "demand", "generation_monthly": "generation", "accuracy": "accuracy",
               "forecast": "forecast"}
    monkeypatch.setattr(pd, "read_parquet", lambda path: frames()[by_file[Path(path).stem]])
    before = SnapshotBackend.from_folder(folder).stamp
    assert before.tzinfo is not None and before.year >= 2025  # from the files' own times
    publish.write_manifest(folder, manifest_for(SAME, "2026-12-22T13:50:00Z"))
    assert SnapshotBackend.from_folder(folder).stamp == datetime(2026, 12, 22, 13, 50, tzinfo=UTC)


# ---- what the page says ----


def footer_page():
    import ui

    ui.footer()


def captions(monkeypatch, public: bool) -> list[str]:
    monkeypatch.setattr(ui, "public", lambda: public)
    at = AppTest.from_function(footer_page, default_timeout=30).run()
    assert not at.exception
    return [c.value for c in at.caption]


def test_a_public_demo_says_so_and_links_to_the_code(monkeypatch):
    private, public = captions(monkeypatch, False), captions(monkeypatch, True)
    assert len(private) == 1 and "EIA" in private[0] and "Open-Meteo" in private[0]
    assert public[:1] == private and len(public) == 2
    assert "public demo" in public[1] and "up to a day old" in public[1] and publish.REPO_URL in public[1]


def test_when_no_data_can_be_loaded_the_page_says_so_plainly_and_stops(monkeypatch, folder):
    secret = "Traceback: token dapi-SECRET-123 at https://example.internal/api"
    monkeypatch.setattr(publish, "fetch", lambda *a, **k: publish.Outcome("failed", None, secret))
    at = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=30).run()
    assert not at.exception
    assert [e.value for e in at.error] == [
        "The data could not be loaded just now. Please try again in a minute."
    ]
    page = " ".join(str(getattr(e, "value", "")) for e in at.main)
    assert "SECRET" not in page and "Traceback" not in page


# ---- the scripts ----


def test_the_snapshot_script_builds_exactly_the_published_tables():
    import snapshot

    assert set(snapshot.QUERIES) == set(publish.TABLES)


def run_publish(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "publish_snapshot.py"), *args],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )


def test_a_dry_run_checks_the_folder_and_uploads_nothing(folder):
    fill(folder)
    publish.write_manifest(folder, manifest_for(SAME))
    done = run_publish("--folder", str(folder), "--repo", "owner/name", "--dry-run")
    assert done.returncode == 0, done.stderr
    assert "7 files built 2026-12-22T13:50:00Z for release 'snapshot' of owner/name" in done.stdout
    assert "nothing uploaded" in done.stdout


def test_a_folder_that_does_not_match_its_manifest_is_never_published(folder):
    fill(folder)
    publish.write_manifest(folder, manifest_for(SAME))
    (folder / "forecast.parquet").write_bytes(b"changed after the manifest was made")
    done = run_publish("--folder", str(folder), "--repo", "owner/name", "--dry-run")
    assert done.returncode != 0 and "forecast.parquet" in done.stderr


def test_a_folder_without_a_manifest_is_never_published(folder):
    fill(folder)
    done = run_publish("--folder", str(folder), "--repo", "owner/name", "--dry-run")
    assert done.returncode != 0 and "no valid manifest" in done.stderr


# ---- the warehouse, as a machine with no login of its own meets it ----


def fake_api(replies):
    calls = []

    def api(method, path, body=None):
        calls.append((method, path))
        return replies.pop(0)

    return api, calls


def done(rows, state="SUCCEEDED"):
    return {
        "statement_id": "s1",
        "status": {"state": state},
        "manifest": {"schema": {"columns": [{"name": "n"}]}, "total_row_count": len(rows)},
        "result": {"data_array": rows},
    }


def test_a_query_waits_for_a_warehouse_that_is_still_starting(monkeypatch):
    import warehouse

    starting = [done([], "PENDING"), done([], "RUNNING"), done([["1"]])]
    api, calls = fake_api([{"warehouses": [{"id": "w1"}]}, *starting])
    monkeypatch.setattr(warehouse, "api", api)
    napped = []
    frame = warehouse.query("SELECT 1", sleep=napped.append)
    assert frame["n"].tolist() == ["1"] and napped == [5, 5]
    assert calls[-1] == ("get", "/api/2.0/sql/statements/s1")


def test_a_query_that_never_starts_gives_up_with_what_the_api_said(monkeypatch):
    import warehouse

    api, _ = fake_api([{"warehouses": [{"id": "w1"}]}, *[done([], "PENDING") for _ in range(100)]])
    monkeypatch.setattr(warehouse, "api", api)
    with pytest.raises(RuntimeError, match="did not finish.*PENDING"):
        warehouse.query("SELECT 1", sleep=lambda seconds: None)


def test_an_identity_that_sees_no_warehouse_is_told_what_it_lacks(monkeypatch):
    import warehouse

    api, _ = fake_api([{}])
    monkeypatch.setattr(warehouse, "api", api)
    with pytest.raises(RuntimeError, match="Can use"):
        warehouse.query("SELECT 1")
