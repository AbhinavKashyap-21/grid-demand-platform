"""Where the tools read from. They see a few read-only tables and nothing else.

The snapshot backend writes nothing: DuckDB reads the same parquet files the dashboard uses.
Another backend (the warehouse) can replace it by providing the same two things: `run` and `stamp`.
"""

import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

import duckdb
import pandas as pd

from grid import publish

RENEWABLE = {"SUN", "WND", "WAT", "GEO"}
TABLES = {
    "demand": "demand_daily",
    "generation": "generation_monthly",
    "accuracy": "accuracy",
    "forecast": "forecast",
}


class QueryBackend(Protocol):
    stamp: datetime

    def run(self, sql: str, params: list | None = None) -> pd.DataFrame: ...


class SnapshotBackend:
    """DuckDB over in-memory copies of the dashboard's tables."""

    def __init__(self, frames: dict[str, pd.DataFrame], stamp: datetime):
        self.stamp = stamp
        self.con = duckdb.connect(":memory:")
        self.lock = threading.Lock()
        for name, frame in frames.items():
            if name == "generation":
                frame = frame.assign(is_renewable=frame["fuel_code"].isin(RENEWABLE))
            self.con.register(f"{name}_frame", frame)
            self.con.execute(f"CREATE VIEW {name} AS SELECT * FROM {name}_frame")

    @classmethod
    def from_folder(cls, folder: Path) -> "SnapshotBackend":
        frames = {name: pd.read_parquet(folder / f"{file}.parquet") for name, file in TABLES.items()}
        manifest = publish.read_manifest(folder)  # a downloaded copy is as old as its build, not its download
        if manifest:
            return cls(frames, publish.built_at(manifest))
        newest = max((folder / f"{file}.parquet").stat().st_mtime for file in TABLES.values())
        return cls(frames, datetime.fromtimestamp(newest, tz=UTC))

    def run(self, sql: str, params: list | None = None) -> pd.DataFrame:
        with self.lock:
            return self.con.execute(sql, params or []).df()
