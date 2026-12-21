"""Write raw pages and a manifest to a local folder that mirrors the landing volume."""

import gzip
import hashlib
import json
from collections.abc import Iterable
from pathlib import Path


def write_pages(root: Path, source: str, dataset: str, run_id: str, ingest_date: str,
                pages: Iterable[dict], count) -> list[dict]:
    folder = Path(source) / dataset / f"ingest_date={ingest_date}"
    (root / folder).mkdir(parents=True, exist_ok=True)
    entries = []
    for number, page in enumerate(pages):
        relative = folder / f"{run_id}_{number:05d}.json.gz"
        payload = gzip.compress(json.dumps(page, separators=(",", ":")).encode(), mtime=0)
        (root / relative).write_bytes(payload)
        entries.append({"path": relative.as_posix(), "rows": count(page),
                        "sha256": hashlib.sha256(payload).hexdigest()})
    return entries


def write_manifest(root: Path, run_id: str, entries: list[dict]) -> str:
    relative = f"manifests/{run_id}.json"
    (root / "manifests").mkdir(parents=True, exist_ok=True)
    (root / relative).write_text(json.dumps({"run_id": run_id, "files": entries}, indent=1), encoding="utf-8")
    return relative
