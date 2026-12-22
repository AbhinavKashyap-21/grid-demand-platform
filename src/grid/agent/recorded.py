"""Answers recorded from the live assistant, for when it cannot answer: the day's questions are used
up, the model is out of reach, or this host has no model connected at all.

Only the example questions are recorded. Each was answered by the real assistant, with its tools and its
number check, and is shown with the date it was recorded, so nobody takes it for a live answer.

    python scripts/record_examples.py        # records the examples again, from the snapshot on disk
"""

import json
from datetime import datetime
from pathlib import Path

FORMAT = 1
PATH = Path(__file__).resolve().parents[3] / "app" / "recorded.json"
EXAMPLES = [
    "What is tomorrow's peak in Texas, and how sure are you?",
    "Which region used the most electricity in 2025?",
    "How has solar's share of generation in California changed since 2022?",
    "What was peak demand in PJM yesterday?",
    "Which region's electricity use grew the most from 2024 to 2025?",
]


def key(question: str) -> str:
    return " ".join(question.lower().split())


def usable(entry) -> bool:
    """A recorded answer is shown only if it was checked, was not a refusal and has its data behind it."""
    try:
        return (
            isinstance(entry["question"], str)
            and isinstance(entry["text"], str)
            and entry["verified"] is True
            and entry["refused"] is False
            and isinstance(entry["results"], list)
            and isinstance(entry["sources"], list)
            and len(entry["sources"]) > 0
        )
    except (KeyError, TypeError):
        return False


def load(path: Path = PATH) -> dict[str, dict]:
    """The recorded answers by question. A damaged file gives none, a damaged answer only itself."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["format"] != FORMAT:
            return {}
        top = {"recorded_at": data["recorded_at"], "data_as_of": data["data_as_of"]}
        top["model"] = data.get("model", "")
        when(top["recorded_at"]), when(top["data_as_of"])  # both must be real times
        return {key(entry["question"]): {**entry, **top} for entry in data["answers"] if usable(entry)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def find(question: str, answers: dict[str, dict]) -> dict | None:
    return answers.get(key(question))


def when(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def dump(path: Path, answers: list[dict], *, recorded_at: datetime, data_as_of: datetime, model: str) -> None:
    """Write the recorded answers. Every one must be a checked, unrefused answer with its data behind it."""
    for entry in answers:
        if not (entry["verified"] and not entry["refused"] and entry["sources"]):
            raise ValueError(f"not a checked answer with data behind it: {entry['question']!r}")
    stamp = "%Y-%m-%dT%H:%M:%SZ"
    document = {
        "format": FORMAT,
        "recorded_at": recorded_at.strftime(stamp),
        "data_as_of": data_as_of.strftime(stamp),
        "model": model,
        "answers": answers,
    }
    path.write_text(json.dumps(document, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
