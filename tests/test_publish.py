"""The published snapshot: the manifest, and reading it on a host that has no warehouse."""

import hashlib
import json
from datetime import UTC, datetime

import pytest

from grid import publish

NAMES = publish.names()
BUILT = "2026-12-22T13:50:00Z"
URL = "https://example.org/releases/download/snapshot"


@pytest.fixture(autouse=True)
def fresh():
    publish.reset()


def blobs(tag: str = "a") -> dict[str, bytes]:
    return {name: f"{tag}:{name}|".encode() * 20 for name in NAMES}


def manifest_for(data: dict[str, bytes], built: str = BUILT) -> dict:
    files = {n: {"sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b)} for n, b in data.items()}
    return {"format": 1, "built_at": built, "catalog": "grid_dev", "files": files}


class Site:
    """Stands in for the release page: serves files by address and remembers what was asked for."""

    def __init__(self, data: dict[str, bytes], built: str = BUILT):
        self.publish(data, built)
        self.asked: list[str] = []
        self.down = False

    def publish(self, data: dict[str, bytes], built: str = BUILT) -> None:
        self.data, self.manifest = dict(data), manifest_for(data, built)

    def __call__(self, url: str, timeout: float, limit: int) -> bytes:
        self.asked.append(url)
        if self.down:
            raise OSError("network is down")
        name = url.rsplit("/", 1)[1]
        if name == "manifest.json":
            body = json.dumps(self.manifest).encode()
        elif name in self.data:
            body = self.data[name]
        else:
            raise OSError(f"HTTP Error 404: {name}")
        if len(body) > limit:
            raise ValueError("the file is larger than the manifest says")
        return body


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def files_in(folder) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(folder.iterdir()) if p.suffix == ".parquet"}


# ---- the manifest ----


def test_the_manifest_names_every_file_with_its_size_and_hash(tmp_path):
    for name, body in blobs().items():
        (tmp_path / name).write_bytes(body)
    built = datetime(2026, 12, 22, 13, 50, 7, tzinfo=UTC)
    manifest = publish.build_manifest(tmp_path, catalog="grid_dev", built_at=built, rows={"forecast": 24})
    assert manifest["built_at"] == "2026-12-22T13:50:07Z" and manifest["catalog"] == "grid_dev"
    assert set(manifest["files"]) == set(NAMES)
    assert manifest["files"]["forecast.parquet"]["rows"] == 24
    weather = blobs()["weather.parquet"]
    expected = {"sha256": hashlib.sha256(weather).hexdigest(), "bytes": len(weather)}
    assert manifest["files"]["weather.parquet"] == expected
    publish.write_manifest(tmp_path, manifest)
    assert publish.read_manifest(tmp_path) == manifest
    assert publish.built_at(manifest) == built.replace(microsecond=0)
    assert not list(tmp_path.glob("*.tmp"))


def test_a_folder_that_matches_its_manifest_has_no_problems_and_damage_is_named(tmp_path):
    data = blobs()
    for name, body in data.items():
        (tmp_path / name).write_bytes(body)
    manifest = manifest_for(data)
    assert publish.problems(tmp_path, manifest) == []
    (tmp_path / "weather.parquet").write_bytes(b"x" * len(data["weather.parquet"]))  # same size, other bytes
    (tmp_path / "forecast.parquet").write_bytes(b"short")
    (tmp_path / "accuracy.parquet").unlink()
    found = publish.problems(tmp_path, manifest)
    assert "weather.parquet does not match its hash" in found
    assert "forecast.parquet has a different size from the manifest" in found
    assert "accuracy.parquet is missing" in found
    assert "weather.parquet does not match its hash" not in publish.problems(tmp_path, manifest, hashes=False)


def broken(change):
    manifest = manifest_for(blobs())
    change(manifest)
    return manifest


@pytest.mark.parametrize(
    "manifest",
    [
        broken(lambda m: m.update(format=2)),
        broken(lambda m: m.pop("built_at")),
        broken(lambda m: m.update(built_at="yesterday")),
        broken(lambda m: m["files"].pop("forecast.parquet")),
        broken(lambda m: m["files"].update({"../escape.parquet": m["files"]["forecast.parquet"]})),
        broken(lambda m: m["files"]["forecast.parquet"].update(sha256="abc")),
        broken(lambda m: m["files"]["forecast.parquet"].update(sha256="G" * 64)),
        broken(lambda m: m["files"]["forecast.parquet"].update(bytes=0)),
        broken(lambda m: m["files"]["forecast.parquet"].update(bytes=True)),
        broken(lambda m: m["files"]["forecast.parquet"].update(bytes=publish.MAX_BYTES + 1)),
        broken(lambda m: m["files"].update(forecast="not a mapping")),
        ["a list"],
        None,
    ],
)
def test_a_manifest_that_does_not_name_exactly_our_files_is_refused(manifest):
    with pytest.raises(ValueError):
        publish.valid(manifest)


def test_a_missing_or_garbled_manifest_reads_as_none(tmp_path):
    assert publish.read_manifest(tmp_path) is None
    (tmp_path / "manifest.json").write_text("{not json", encoding="utf-8")
    assert publish.read_manifest(tmp_path) is None


# ---- reading it ----


def test_the_first_fetch_downloads_everything_and_marks_the_folder_public(tmp_path):
    site, folder = Site(blobs()), tmp_path / "snapshot"
    out = publish.fetch(URL, folder, get=site, clock=Clock())
    assert (out.status, out.built_at, out.error) == ("updated", BUILT, None)
    assert files_in(folder) == blobs()
    assert publish.read_manifest(folder)["built_at"] == BUILT
    assert publish.is_public(folder)
    assert not (tmp_path / "snapshot.incoming").exists()


def test_looking_again_soon_does_not_touch_the_network(tmp_path):
    site, folder, clock = Site(blobs()), tmp_path / "snapshot", Clock()
    publish.fetch(URL, folder, get=site, clock=clock)
    asked = len(site.asked)
    clock.now += 599
    assert publish.fetch(URL, folder, get=site, clock=clock).status == "skipped"
    assert len(site.asked) == asked


def test_after_the_wait_an_unchanged_snapshot_costs_one_small_request(tmp_path):
    site, folder, clock = Site(blobs()), tmp_path / "snapshot", Clock()
    publish.fetch(URL, folder, get=site, clock=clock)
    site.asked.clear()
    clock.now += 601
    out = publish.fetch(URL, folder, get=site, clock=clock)
    assert (out.status, out.built_at) == ("unchanged", BUILT)
    assert site.asked == [f"{URL}/manifest.json"]


def test_a_new_build_downloads_only_the_files_that_changed(tmp_path):
    site, folder, clock = Site(blobs()), tmp_path / "snapshot", Clock()
    publish.fetch(URL, folder, get=site, clock=clock)
    newer = blobs()
    newer["forecast.parquet"] = b"tomorrow's forecast " * 30
    site.publish(newer, "2026-12-23T13:50:00Z")
    site.asked.clear()
    clock.now += 601
    out = publish.fetch(URL, folder, get=site, clock=clock)
    assert (out.status, out.built_at) == ("updated", "2026-12-23T13:50:00Z")
    assert site.asked == [f"{URL}/manifest.json", f"{URL}/forecast.parquet"]
    assert files_in(folder) == newer
    assert publish.read_manifest(folder)["built_at"] == "2026-12-23T13:50:00Z"


def test_a_file_that_does_not_match_the_manifest_changes_nothing(tmp_path):
    site, folder, clock = Site(blobs()), tmp_path / "snapshot", Clock()
    publish.fetch(URL, folder, get=site, clock=clock)
    newer = blobs("b")
    site.publish(newer, "2026-12-23T13:50:00Z")
    site.data["weather.parquet"] = b"garbled in transit"  # the manifest still lists the right hash
    clock.now += 601
    out = publish.fetch(URL, folder, get=site, clock=clock)
    assert out.status == "failed" and "weather.parquet does not match the manifest" in out.error
    assert out.built_at == BUILT  # still serving the old build
    assert files_in(folder) == blobs()
    assert publish.read_manifest(folder)["built_at"] == BUILT
    assert not (tmp_path / "snapshot.incoming").exists()


def test_a_network_failure_keeps_serving_what_there_is(tmp_path):
    site, folder, clock = Site(blobs()), tmp_path / "snapshot", Clock()
    publish.fetch(URL, folder, get=site, clock=clock)
    site.down = True
    clock.now += 601
    out = publish.fetch(URL, folder, get=site, clock=clock)
    assert out.status == "failed" and "network is down" in out.error and out.built_at == BUILT
    assert files_in(folder) == blobs()


def test_a_failed_first_fetch_is_tried_again_after_a_short_wait_not_at_once(tmp_path):
    site, folder, clock = Site(blobs()), tmp_path / "snapshot", Clock()
    site.down = True
    first = publish.fetch(URL, folder, get=site, clock=clock)
    assert first.status == "failed" and first.built_at is None
    asked = len(site.asked)
    clock.now += 5
    assert publish.fetch(URL, folder, get=site, clock=clock) == first and len(site.asked) == asked
    site.down = False
    clock.now += 20
    assert publish.fetch(URL, folder, get=site, clock=clock).status == "updated"


@pytest.mark.parametrize(
    "address",
    ["http://example.com/x", "file:///etc/passwd", "ftp://example.com/x", f"{URL}?token=1", f"{URL}#x", "", "https://"],
)
def test_addresses_that_are_not_plain_https_are_refused_without_a_request(tmp_path, address):
    site = Site(blobs())
    out = publish.fetch(address, tmp_path / "snapshot", get=site, clock=Clock())
    assert out.status == "failed" and not site.asked and not (tmp_path / "snapshot").exists()


def test_a_server_on_this_machine_may_use_plain_http(tmp_path):
    site = Site(blobs())
    out = publish.fetch("http://127.0.0.1:8765/", tmp_path / "snapshot", get=site, clock=Clock())
    assert out.status == "updated" and site.asked[0] == "http://127.0.0.1:8765/manifest.json"


def test_a_manifest_with_a_path_in_it_is_never_followed(tmp_path):
    site = Site(blobs())
    site.manifest["files"]["../../evil.parquet"] = site.manifest["files"].pop("forecast.parquet")
    out = publish.fetch(URL, tmp_path / "snapshot", get=site, clock=Clock())
    assert out.status == "failed" and "exactly the expected files" in out.error
    assert site.asked == [f"{URL}/manifest.json"]


def test_public_by_setting_or_by_what_is_on_disk(monkeypatch, tmp_path):
    monkeypatch.delenv("GRID_PUBLIC", raising=False)
    assert not publish.is_public(tmp_path)
    (tmp_path / publish.MARKER).touch()
    assert publish.is_public(tmp_path)
    other = tmp_path / "elsewhere"
    monkeypatch.setenv("GRID_PUBLIC", "1")
    assert publish.is_public(other)


def test_the_address_can_be_set_and_has_a_default(monkeypatch):
    monkeypatch.delenv("GRID_SNAPSHOT_URL", raising=False)
    assert publish.snapshot_url() == publish.DEFAULT_URL and publish.DEFAULT_URL.startswith("https://github.com/")
    monkeypatch.setenv("GRID_SNAPSHOT_URL", URL)
    assert publish.snapshot_url() == URL
