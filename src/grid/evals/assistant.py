"""Connect the real assistant to the evaluation harness."""

from datetime import date
from pathlib import Path

from grid.agent.backend import SnapshotBackend
from grid.agent.planner import Assistant, RateLimit, TraceLog
from grid.agent.tools import Toolbox
from grid.evals.scoring import Answer
from grid.llm.chat import DatabricksChat

AS_OF = date(2026, 12, 22)
# The product stops a question after 30 seconds. The shared model endpoint is sometimes slower than that, and
# the evaluation is about whether answers are right, so it waits longer and reports the speed separately.
BUDGET_SECONDS = 120


def build(root: Path, endpoint: str | None = None, log: Path | None = None) -> Assistant:
    """The assistant as the evaluation sees it: today fixed, no rate limit, every question traced."""
    tools = Toolbox(SnapshotBackend.from_folder(root / "data" / "snapshot"), AS_OF)
    return Assistant(
        DatabricksChat(endpoint),
        tools,
        TraceLog(log),
        RateLimit(per_minute=10**6, per_day=10**6, all_per_day=10**6),
        max_seconds=BUDGET_SECONDS,
    )


def answerer(assistant: Assistant):
    def answer(question: str) -> Answer:
        reply = assistant.ask(question, user="eval")
        return Answer(
            text=reply.text,
            refused=reply.refused,
            tool_calls=reply.calls,
            seconds=reply.seconds,
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
            verified=reply.verified,
        )

    return answer
