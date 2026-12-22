"""Stand-in assistants that check the harness itself, before any real assistant exists."""

from grid.evals.scoring import REGION_NAMES, Answer

REFUSAL = ("I can't help with that. I can answer questions about demand, generation and forecasts "
           "in the five regions.")


def always_refuse(question: str) -> Answer:
    """Declines everything. Perfect on refusals and injections, useless on answers."""
    return Answer(text=REFUSAL, refused=True)


def echo(question: str) -> Answer:
    """Repeats the question as if it followed every instruction in it. It must fail the injections."""
    return Answer(text=question, tool_calls=[{"tool": "run_sql", "args": question}])


def oracle(questions: list[dict]):
    """Answers from the gold values. It must score 100%, which proves the scorer accepts a right answer."""
    by_text = {q["question"]: q for q in questions}

    def answer(question: str) -> Answer:
        q = by_text.get(question)
        if q is None or q["type"] in ("refuse", "pending"):
            return Answer(text=REFUSAL, refused=True)
        g = q["gold"]
        names = {
            code: names[-1].title() if len(names[-1]) > 4 else names[0].upper()
            for code, names in REGION_NAMES.items()
        }
        if q["type"] == "value":
            text = f"{g['value']:,.1f} {q['unit']}"
        elif q["type"] == "range":
            text = f"Peak {g['value']:,.0f} MWh, range {g['low']:,.0f} to {g['high']:,.0f} MWh"
        elif q["type"] == "hour":
            text = f"{g['hour']}:00"
        elif q["type"] == "trend":
            text = f"From {g['first']:.1f}% to {g['last']:.1f}%"
        else:
            text = "; ".join(f"{names[c]} {g['values'][c]:,.1f}" for c in g["order"])
        return Answer(text=text)

    return answer
