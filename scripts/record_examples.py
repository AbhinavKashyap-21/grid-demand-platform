"""Record the Ask page's example questions, answered by the real assistant from a snapshot folder.

    python scripts/record_examples.py [--folder data/snapshot] [--out app/recorded.json]

The public demo shows these when it has no live model, when the day's questions are used up, or when the model
does not answer. It reaches the model as the Ask page does: with the LLM service identity if LLM_CLIENT_ID,
LLM_CLIENT_SECRET and DATABRICKS_HOST are set, else with the Databricks CLI login. The file is written only if
every example got a checked answer with its data behind it, so a bad run changes nothing.
"""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from grid.agent import recorded  # noqa: E402
from grid.agent.backend import SnapshotBackend  # noqa: E402
from grid.agent.planner import Assistant, RateLimit, TraceLog  # noqa: E402
from grid.agent.tools import Toolbox  # noqa: E402
from grid.llm.chat import DatabricksChat  # noqa: E402

ATTEMPTS = 2  # the shared model endpoint now and then fails a question that works a moment later
MAX_BYTES = 400_000  # a recording is a few answers, not a table


def record(assistant: Assistant, question: str, say=print) -> dict | None:
    for attempt in range(1, ATTEMPTS + 1):
        reply = assistant.ask(question, user="recorder")
        if reply.verified and not reply.refused and not reply.failed and reply.sources:
            say(f"  ok in {reply.seconds:.1f}s ({len(reply.calls)} tool calls): {reply.text[:90]!r}")
            return {
                "question": question,
                "text": reply.text,
                "refused": False,
                "verified": True,
                "results": reply.results,
                "sources": reply.sources,
            }
        say(f"  attempt {attempt}: not a checked answer with data behind it ({reply.text[:80]!r})")
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--folder", type=Path, default=ROOT / "data" / "snapshot")
    parser.add_argument("--out", type=Path, default=recorded.PATH)
    args = parser.parse_args()
    backend = SnapshotBackend.from_folder(args.folder)
    now = datetime.now(UTC)
    assistant = Assistant(
        DatabricksChat(),
        Toolbox(backend, now.date()),
        TraceLog(None),
        RateLimit(per_minute=10**6, per_day=10**6, all_per_day=10**6),
        max_seconds=120,
    )
    answers, failed = [], []
    for question in recorded.EXAMPLES:
        print(question)
        entry = record(assistant, question)
        if entry:
            answers.append(entry)
        else:
            failed.append(question)
    if failed:
        print(
            f"not written: {len(failed)} of {len(recorded.EXAMPLES)} examples got no checked answer",
            file=sys.stderr,
        )
        return 1
    size = len(json.dumps(answers))
    if size > MAX_BYTES:
        print(f"not written: the answers are {size:,} bytes, over the {MAX_BYTES:,} limit", file=sys.stderr)
        return 1
    recorded.dump(args.out, answers, recorded_at=now, data_as_of=backend.stamp, model=assistant.model.name)
    print(f"wrote {len(answers)} answers to {args.out} (data as of {backend.stamp:%Y-%m-%d %H:%M} UTC)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
