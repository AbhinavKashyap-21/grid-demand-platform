"""Log files that keep nothing for longer than the notice on the Ask page promises (90 days)."""

import json
import os
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

RETENTION_DAYS = 90
DAY = 86400
_done: dict[Path, float] = {}
_lock = threading.Lock()  # a line is never added while a file is being rewritten, so none is lost


def append(path: Path, record: dict) -> bool:
    """Add one JSON line. A log that cannot be written must never stop an answer: this says if it was."""
    try:
        with _lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        return True
    except OSError:
        return False


def prune(path: Path, *, days: int = RETENTION_DAYS, now: datetime | None = None) -> int:
    """Rewrite a JSON-lines file without the lines older than `days`, judged by each line's `at` time, and
    return how many went. A line whose age cannot be read goes too: nothing shows it is young enough."""
    with _lock:
        return _prune(path, days, now)


def _prune(path: Path, days: int, now: datetime | None) -> int:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return 0
    cutoff = (now or datetime.now(UTC)) - timedelta(days=days)
    kept = []
    for line in lines:
        if not line.strip():
            continue
        try:
            at = datetime.fromisoformat(json.loads(line)["at"])
            young = (at if at.tzinfo else at.replace(tzinfo=UTC)) >= cutoff
        except (ValueError, KeyError, TypeError):
            young = False
        if young:
            kept.append(line)
    dropped = len([line for line in lines if line.strip()]) - len(kept)
    if dropped or len(kept) != len(lines):
        try:
            temporary = path.with_name(path.name + ".tmp")
            temporary.write_text("".join(line + "\n" for line in kept), encoding="utf-8")
            os.replace(temporary, path)
        except OSError:
            return 0
    return dropped


def prune_daily(path: Path, *, clock=time.time, **kwargs) -> int:
    """`prune`, but at most once a day for each file in this process."""
    now = clock()
    if now - _done.get(path, -DAY) < DAY:
        return 0
    _done[path] = now
    return prune(path, **kwargs)
