"""The dashboard's snapshot as something that can be published and read back.

The producer (scripts/snapshot.py) writes the Parquet files and, beside them, a manifest that names each file
with its size and hash. scripts/publish_snapshot.py puts both on a GitHub release. A public host has no
warehouse and no credentials for one: `fetch` reads the manifest, downloads what changed, checks every file
against its hash and only then puts the files in place, so a half-finished upload is never shown.
Standard library only, so the host needs nothing more than the app's own requirements.
"""

import hashlib
import json
import os
import shutil
import threading
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

FORMAT = 1
MANIFEST = "manifest.json"
MARKER = ".public"  # written beside fetched files: this folder came from the published snapshot
TABLES = (
    "demand_daily",
    "demand_recent",
    "forecast",
    "weather",
    "generation_monthly",
    "accuracy",
    "quarantine",
)
REPO_URL = "https://github.com/AbhinavKashyap-21/grid-demand-platform"
DEFAULT_URL = f"{REPO_URL}/releases/download/snapshot"
MAX_BYTES = 50_000_000
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def file_name(table: str) -> str:
    return f"{table}.parquet"


def names() -> tuple[str, ...]:
    return tuple(file_name(table) for table in TABLES)


def digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            sha.update(block)
    return sha.hexdigest()


# ---- the manifest ----


def build_manifest(
    folder: Path, *, catalog: str, built_at: datetime | None = None, rows: dict[str, int] | None = None
) -> dict:
    """What is in the folder, with each file's size and hash. All seven files must be there."""
    files = {}
    for table in TABLES:
        path = folder / file_name(table)
        entry = {"sha256": digest(path), "bytes": path.stat().st_size}
        if rows and table in rows:
            entry["rows"] = int(rows[table])
        files[file_name(table)] = entry
    when = (built_at or datetime.now(UTC)).astimezone(UTC)
    return {"format": FORMAT, "built_at": when.strftime(TIME_FORMAT), "catalog": catalog, "files": files}


def write_manifest(folder: Path, manifest: dict) -> None:
    """Written whole or not at all: a reader never sees half of it."""
    folder.mkdir(parents=True, exist_ok=True)
    temporary = folder / (MANIFEST + ".tmp")
    temporary.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, folder / MANIFEST)


def valid(manifest: object) -> dict:
    """The manifest if it can be trusted to name exactly our files; otherwise ValueError."""
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        raise ValueError("the manifest is not in a format this app reads")
    try:
        datetime.strptime(manifest["built_at"], TIME_FORMAT)
    except (KeyError, TypeError, ValueError):
        raise ValueError("the manifest has no valid build time") from None
    files = manifest.get("files")
    if not isinstance(files, dict) or set(files) != set(names()):  # nothing else, so no path can sneak in
        raise ValueError("the manifest does not list exactly the expected files")
    for name, entry in files.items():
        sha, size = (entry.get("sha256"), entry.get("bytes")) if isinstance(entry, dict) else (None, None)
        good = (
            isinstance(sha, str)
            and len(sha) == 64
            and set(sha) <= set("0123456789abcdef")
            and isinstance(size, int)
            and not isinstance(size, bool)
            and 0 < size <= MAX_BYTES
        )
        if not good:
            raise ValueError(f"the manifest entry for {name} is not valid")
    return manifest


def read_manifest(folder: Path) -> dict | None:
    """The folder's manifest, or None if it has none or it cannot be trusted."""
    try:
        return valid(json.loads((folder / MANIFEST).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def built_at(manifest: dict) -> datetime:
    return datetime.strptime(manifest["built_at"], TIME_FORMAT).replace(tzinfo=UTC)


def problems(folder: Path, manifest: dict, *, hashes: bool = True) -> list[str]:
    """What is wrong with the folder compared with its manifest, in words. Empty when it is right."""
    found = []
    for name, entry in manifest["files"].items():
        path = folder / name
        if not path.is_file():
            found.append(f"{name} is missing")
        elif path.stat().st_size != entry["bytes"]:
            found.append(f"{name} has a different size from the manifest")
        elif hashes and digest(path) != entry["sha256"]:
            found.append(f"{name} does not match its hash")
    return found


# ---- reading it on a host ----


def snapshot_url() -> str:
    return os.environ.get("GRID_SNAPSHOT_URL", DEFAULT_URL)


def is_public(folder: Path) -> bool:
    """A public host: told so, or running on files that came from the published snapshot."""
    return os.environ.get("GRID_PUBLIC") == "1" or (folder / MARKER).exists()


@dataclass(frozen=True)
class Outcome:
    status: str  # "updated", "unchanged", "skipped" (looked a moment ago) or "failed"
    built_at: str | None = None  # the build time of the data now in the folder, if there is any
    error: str | None = None


_lock = threading.Lock()
_last: dict = {"at": None, "outcome": None}


def reset() -> None:
    _last.update(at=None, outcome=None)


def _get(url: str, timeout: float, limit: int) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "grid-demand-snapshot"})
    with urllib.request.urlopen(request, timeout=timeout) as reply:  # the address was checked by _base
        data = reply.read(limit + 1)
    if len(data) > limit:
        raise ValueError("the file is larger than the manifest says")
    return data


def _base(url: str) -> str:
    parts = urllib.parse.urlsplit(url.strip())
    local = parts.hostname in LOCAL_HOSTS
    if not parts.hostname or parts.scheme not in {"https", "http"} or (parts.scheme == "http" and not local):
        raise ValueError("the snapshot address must be an https address")
    if parts.query or parts.fragment:
        raise ValueError("the snapshot address must not carry a query")
    return url.strip().rstrip("/")


def fetch(
    base_url: str,
    folder: Path,
    *,
    get: Callable[[str, float, int], bytes] = _get,
    clock: Callable[[], float] = time.time,
    every: float = 600.0,
    retry: float = 20.0,
) -> Outcome:
    """Bring `folder` up to date with the published snapshot. Never raises: a failure is returned.

    At most one look every `every` seconds when the folder is complete, every `retry` seconds when it is not.
    Files are downloaded to a side folder, checked against the manifest, and moved in only if all pass."""
    with _lock:
        have = read_manifest(folder)
        complete = have is not None and not problems(folder, have, hashes=False)
        now = clock()
        if _last["at"] is not None and now - _last["at"] < (every if complete else retry):
            return Outcome("skipped", have["built_at"], None) if complete else _last["outcome"]
        _last["at"] = now
        _last["outcome"] = _update(base_url, folder, have, complete, get)
        return _last["outcome"]


def _update(base_url: str, folder: Path, have: dict | None, complete: bool, get) -> Outcome:
    incoming = folder.with_name(folder.name + ".incoming")
    try:
        base = _base(base_url)
        remote = valid(json.loads(get(f"{base}/{MANIFEST}", 15.0, 1_000_000)))
        if complete and have["files"] == remote["files"] and have["built_at"] == remote["built_at"]:
            return Outcome("unchanged", remote["built_at"])
        shutil.rmtree(incoming, ignore_errors=True)
        incoming.mkdir(parents=True)
        changed = []
        for name, entry in remote["files"].items():
            path = folder / name
            kept = (
                have is not None
                and have["files"].get(name, {}).get("sha256") == entry["sha256"]
                and path.is_file()
                and path.stat().st_size == entry["bytes"]
            )
            if kept:
                continue
            data = get(f"{base}/{name}", 60.0, entry["bytes"])
            if len(data) != entry["bytes"] or hashlib.sha256(data).hexdigest() != entry["sha256"]:
                raise ValueError(f"{name} does not match the manifest")
            (incoming / name).write_bytes(data)
            changed.append(name)
        folder.mkdir(parents=True, exist_ok=True)
        for name in changed:
            os.replace(incoming / name, folder / name)
        write_manifest(folder, remote)  # last: until it is there the folder still shows the old build
        (folder / MARKER).touch()
        return Outcome("updated", remote["built_at"])
    except Exception as error:  # a page never fails because the network did
        return Outcome("failed", have["built_at"] if have else None, f"{type(error).__name__}: {error}"[:300])
    finally:
        shutil.rmtree(incoming, ignore_errors=True)
