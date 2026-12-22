import gzip
import io
import json
import urllib.error
from datetime import date

import pytest

from grid.extract import eia, weather
from grid.extract.http import FetchError, get_json
from grid.extract.landing import write_pages


def http_error(code):
    return urllib.error.HTTPError("https://x/?api_key=SECRET", code, "no", {}, None)


def test_retries_throttling_then_succeeds():
    replies, waits = [http_error(429), http_error(503), io.BytesIO(b'{"ok": 1}')], []

    def opener(url, timeout):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    assert get_json("https://x/", [], opener=opener, sleep=waits.append) == {"ok": 1}
    assert len(waits) == 2


def test_client_error_is_not_retried_and_hides_the_key():
    def opener(url, timeout):
        raise http_error(403)

    with pytest.raises(FetchError) as caught:
        get_json("https://x/", [("api_key", "SECRET")], opener=opener, sleep=pytest.fail)
    assert "SECRET" not in str(caught.value)


def test_eia_pages_until_total_and_drops_request_echo():
    offsets = []

    def fetch(url, params):
        offset = int(dict(params)["offset"])
        offsets.append(offset)
        rows = [{}] * (2 if offset == 0 else 1)
        return {"request": {"params": {"api_key": "SECRET"}}, "response": {"total": "3", "data": rows}}

    found = list(eia.pages("region_data", "2026-12-01", "2026-12-02", "SECRET", fetch=fetch, pause=0))
    assert offsets == [0, 2]
    assert "SECRET" not in json.dumps(found)


def test_eia_short_download_fails():
    def fetch(url, params):
        return {"response": {"total": "3", "data": []}}

    with pytest.raises(FetchError):
        list(eia.pages("region_data", "2026-12-01", "2026-12-02", "k", fetch=fetch, pause=0))


def test_weather_blocks_cover_range_without_overlap():
    assert list(weather.blocks(date(2026, 1, 1), date(2026, 1, 20))) == [
        (date(2026, 1, 1), date(2026, 1, 14)),
        (date(2026, 1, 15), date(2026, 1, 20)),
    ]


def test_landing_files_round_trip(tmp_path):
    [entry] = write_pages(tmp_path, "s", "d", "run1", "2026-12-21", [{"data": [1, 2]}], lambda p: 2)
    assert entry["path"] == "s/d/ingest_date=2026-12-21/run1_00000.json.gz"
    assert json.loads(gzip.decompress((tmp_path / entry["path"]).read_bytes())) == {"data": [1, 2]}


def test_daily_job_is_found_by_name_started_and_awaited():
    import json

    from grid.extract.start import run_job

    calls = []
    states = iter(["RUNNING", "TERMINATED"])

    def fake(method, url, headers, data=None):
        calls.append((method, url))
        if "oidc" in url:
            return b'{"access_token": "t"}'
        if "jobs/list" in url:
            return json.dumps({"jobs": [{"job_id": 7, "settings": {"name": "[dev me] grid-daily"}},
                                        {"job_id": 8, "settings": {"name": "grid-train"}}]}).encode()
        if "run-now" in url:
            assert json.loads(data)["job_id"] == 7
            return b'{"run_id": 99}'
        state = next(states)
        return json.dumps({"state": {"life_cycle_state": state, "result_state": "SUCCESS"}}).encode()

    assert run_job("grid-daily", "https://h", "id", "secret", call=fake, sleep=lambda s: None) == "SUCCESS"
    assert sum("runs/get" in url for _, url in calls) == 2
