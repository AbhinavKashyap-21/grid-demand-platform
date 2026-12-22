"""Check the tools against the frozen gold answers, using the local snapshot.

    python evals/check_tools.py

Gold was computed by SQL on the warehouse; the tools read the snapshot with DuckDB. Agreement between the two
is the test that the tools compute what the dashboard and the evaluation set mean.
"""

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "evals")]

from calls import expected_call  # noqa: E402

from grid.agent.backend import SnapshotBackend  # noqa: E402
from grid.agent.tools import Toolbox  # noqa: E402
from grid.evals.scoring import close  # noqa: E402


def matches(question: dict, result: dict) -> bool:
    gold, rows, summary = question["gold"], result.get("rows", []), result.get("summary", {})
    if result.get("error"):
        return False
    kind = question["type"]
    if kind == "value" and question["category"] == "forecast":
        return close(summary["average_p50_mwh"], gold["value"])
    if kind == "value":
        return len(rows) == 1 and close(
            next(v for v in rows[0].values() if isinstance(v, int | float)), gold["value"]
        )
    if kind == "range":
        return (
            close(summary["peak_p50_mwh"], gold["value"])
            and close(summary["peak_p10_mwh"], gold["low"])
            and close(summary["peak_p90_mwh"], gold["high"])
        )
    if kind == "hour":
        return summary["peak_hour_local"] == gold["hour"]
    if kind == "trend":
        by_year = {r["year"]: r["fuel_share_pct"] for r in rows}
        return close(by_year[2022], gold["first"]) and close(by_year[2025], gold["last"])
    if kind == "ranking":
        value_key = (
            next(k for k in rows[0] if k not in ("region", "change_abs") and not k.startswith("value_"))
            if "change_pct" not in rows[0]
            else "change_pct"
        )
        order = [r["region"] for r in rows]
        return order == gold["order"] and all(close(r[value_key], gold["values"][r["region"]]) for r in rows)
    raise ValueError(kind)


def main() -> None:
    questions = json.loads((ROOT / "evals" / "questions.json").read_text(encoding="utf-8"))["questions"]
    box = Toolbox(SnapshotBackend.from_folder(ROOT / "data" / "snapshot"), date(2026, 12, 22))
    bad, checked = [], 0
    for q in questions:
        call = expected_call(q)
        if call is None:
            continue
        checked += 1
        if not matches(q, box.call(call["tool"], call["args"])):
            bad.append(q["id"])
    print(
        f"{checked - len(bad)} of {checked} tool calls reproduce the frozen gold answers. Differences: {bad}"
    )
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
