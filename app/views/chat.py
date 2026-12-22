"""Ask: questions in plain words, answered from the data with the sources shown."""

import html
import json
import time
import uuid
from datetime import UTC, date, datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import theme
import ui

from grid.agent.backend import SnapshotBackend
from grid.agent.charts import chart_spec, describe, shown
from grid.agent.planner import Assistant, RateLimit, Reply, TraceLog
from grid.agent.sample import sample_answer
from grid.agent.tools import Toolbox
from grid.dashboard import FUEL_GROUPS, SOURCE_NAMES
from grid.llm.chat import DatabricksChat

LOGS = ui.ROOT / "data" / "logs"
AVATARS = {"user": ":material/person:", "assistant": ":material/bolt:"}
EXAMPLES = [
    "What is tomorrow's peak in Texas, and how sure are you?",
    "Which region used the most electricity in 2025?",
    "How has solar's share of generation in California changed since 2022?",
    "What was peak demand in PJM yesterday?",
    "Which region's electricity use grew the most from 2024 to 2025?",
]
OPENING_REGION = "ERCO"  # the first example asks about Texas
SOURCE_NAMES_PLAIN = {
    "fact_demand_hourly": "Hourly demand",
    "fact_generation_hourly": "Generation by fuel",
    "fact_accuracy_daily": "Forecast accuracy",
    "fact_forecast_hourly": "Forecasts",
    "metrics.yml": "Definitions",
}
HELP = (
    "Answers come from the latest snapshot of the data. Forecasts are estimates, not guarantees. "
    "Each question is answered on its own, so name the region and the period. "
    "I can't give trading, safety or outage advice."
)


# ---- the assistant, built once per visit from the snapshot ----


@st.cache_resource
def _shared() -> tuple[RateLimit, TraceLog]:
    return RateLimit(), TraceLog(LOGS / "assistant.jsonl")


@st.cache_resource(max_entries=2)
def _backend(written: float) -> SnapshotBackend:
    return SnapshotBackend.from_folder(ui.SNAPSHOT)


def today() -> date:
    return datetime.now(UTC).date()


def make_assistant() -> Assistant:
    limit, log = _shared()
    tools = Toolbox(_backend(st.session_state["stamp"]), today())
    return Assistant(DatabricksChat(), tools, log, limit)


def opening() -> dict | None:
    """What the first visit opens with: the first example, answered from tomorrow's forecast by the
    assistant's own tool, no model involved. None when there is none, and the page just opens."""
    try:
        written = st.session_state.get("stamp")
        if written is None:
            return None
        day = today()
        example = sample_answer(Toolbox(_backend(written), day), day, OPENING_REGION,
                                theme.SHORT[OPENING_REGION], EXAMPLES[0])
    except Exception:  # the opening is never worth a broken page
        return None
    if example:
        example["chips"] = plain_names(example.pop("sources"))
    return example


# ---- the page ----


def page() -> None:
    ui.title("Ask", "Questions about demand, generation and the forecast, answered from the data")
    st.caption(HELP)
    history: list[dict] = st.session_state.setdefault("chat", [])
    typed = st.chat_input("Ask a question about the data", max_chars=500)
    question = typed or st.session_state.pop("asked", None)
    if not history and not question:
        welcome()
    for index, message in enumerate(history):
        show(index, message)
    if question:
        answer(question, history)


def pick(question: str) -> None:
    st.session_state["asked"] = question


def welcome() -> None:
    if example := opening():
        ui.ask_intro(example)  # first, so that it covers the page while the examples are still being drawn
    st.html("<p class='lead'>Try one of these, or type your own question below.</p>")
    with st.container(key="examples"):
        for index, question in enumerate(EXAMPLES):
            st.button(question, key=f"example-{index}", on_click=pick, args=(question,))


def words(text: str):
    """The checked answer, a word at a time. It is checked first, so it streams once it has passed."""
    for part in text.split(" "):
        yield part + " "
        time.sleep(0.012)


def answer(question: str, history: list[dict]) -> None:
    user = st.session_state.setdefault("uid", uuid.uuid4().hex[:12])
    with st.chat_message("user", avatar=AVATARS["user"]):
        st.text(question)
    with st.chat_message("assistant", avatar=AVATARS["assistant"]):
        status = st.status("Reading the question", expanded=False)
        try:
            reply = make_assistant().ask(question, user, progress=lambda text: status.update(label=text))
        except Exception:  # the page never shows a raw error
            reply = Reply("The assistant is not available right now. Please try again in a moment.")
        status.update(label=f"Answered in {reply.seconds:.1f} seconds", state="complete")
        message = {
            "role": "assistant",
            "text": reply.text,
            "refused": reply.refused,
            "verified": reply.verified,
            "results": reply.results,
            "sources": reply.sources,
            "question": question,
        }
        if reply.verified and not reply.refused:
            st.write_stream(words(escape(reply.text)))
        else:
            body(message)
        # A question and its answer are kept together, so a page that was interrupted keeps neither.
        history += [{"role": "user", "text": question}, message]
        extras(len(history) - 1, message)


def escape(text: str) -> str:
    """Dollar signs would start a formula in Markdown."""
    return text.replace("$", "\\$")


def show(index: int, message: dict) -> None:
    with st.chat_message(message["role"], avatar=AVATARS[message["role"]]):
        if message["role"] == "user":
            st.text(message["text"])
            return
        body(message)
        extras(index, message)


def body(message: dict) -> None:
    if not message["verified"]:
        st.caption("I could not check a written answer against the data, so here is the data itself.")
    st.markdown(escape(message["text"]))


def extras(index: int, message: dict) -> None:
    spec = chart_spec(message["results"])
    if spec:
        st.html(f"<p class='sr-only'>{html.escape(describe(spec))}</p>")
        st.caption(spec["title"])
        st.plotly_chart(
            figure(spec), key=f"chat-chart-{index}-{ui.mode()}", theme=None, config={"displayModeBar": False}
        )
    if message["sources"] or message["results"]:
        sources(message)
    if not message["refused"] and message["sources"]:
        st.feedback("thumbs", key=f"rate-{index}", on_change=rated, args=(index,))


def plain_names(sources) -> list[str]:
    """The tables an answer used, in the words a visitor would use."""
    names: list[str] = []
    for source in sources:
        name = SOURCE_NAMES_PLAIN.get(source.split(" ")[0].removeprefix("gold."), source)
        if name not in names:
            names.append(name)
    return names


def sources(message: dict) -> None:
    names = plain_names(s for r in message["results"] if not r.get("error") for s in r.get("sources", []))
    if not names:
        return
    chips = "".join(f"<span class='src-chip'>{html.escape(n)}</span>" for n in names)
    st.html(f"<div class='src-chips'><span class='note-line'>Sources</span>{chips}</div>")
    queries = [s for s in message["sources"] if s.get("sql")]
    if queries:
        with st.expander(f"The query behind this answer ({len(queries)})", icon=":material/database:"):
            for s in queries:
                taken = (
                    pd.Timestamp(s["snapshot"]).strftime("%d %b %Y %H:%M UTC") if s.get("snapshot") else ""
                )
                st.caption(f"{s['tool']} · query {s['query_id']} · data as of {taken}")
                st.code(s["sql"], language="sql", wrap_lines=True)


def feedback_line(message: dict, rating: int | None, user: str | None) -> dict:
    """One line for the feedback log: the rating, the question and the query ids behind the answer."""
    return {
        "at": datetime.now(UTC).isoformat(),
        "user": user,
        "rating": {1: "up", 0: "down"}.get(rating),
        "question": message.get("question"),
        "queries": [s["query_id"] for s in message["sources"]],
    }


def rated(index: int) -> None:
    """Thumbs up or down, written to data/logs/feedback.jsonl."""
    message = st.session_state["chat"][index]
    line = feedback_line(message, st.session_state.get(f"rate-{index}"), st.session_state.get("uid"))
    LOGS.mkdir(parents=True, exist_ok=True)
    with (LOGS / "feedback.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, ensure_ascii=False) + "\n")


# ---- the chart that goes with an answer ----


def figure(spec: dict) -> go.Figure:
    mode = ui.mode()
    colours = theme.COLORS[mode]
    template = theme.plotly_template(mode)
    fig = go.Figure()
    unit = spec.get("unit", "")
    if spec["kind"] == "band":
        accent = theme.ACCENTS[mode].get(spec.get("region"), colours["accent"])
        fig.add_trace(
            go.Scatter(
                x=spec["x"],
                y=spec["p90"],
                mode="lines",
                line={"width": 0},
                hoverinfo="skip",
                showlegend=False,
            )
        )
        fig.add_trace(
            go.Scatter(
                x=spec["x"],
                y=spec["p10"],
                mode="lines",
                line={"width": 0},
                fill="tonexty",
                fillcolor=to_rgba(accent, 0.22),
                name="P10 to P90",
                hovertemplate="%{y:,.0f}",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=spec["x"],
                y=spec["p50"],
                mode="lines",
                line={"width": 2.5, "color": accent},
                name="P50",
                hovertemplate="%{y:,.0f}",
            )
        )
        fig.update_xaxes(title=spec["x_label"], dtick=3)
    elif spec["kind"] == "bar":
        names = [label(spec["by"], x) for x in spec["x"]]
        accents = theme.ACCENTS[mode]
        colour = [accents.get(x, colours["accent"]) for x in spec["x"]]
        fig.add_trace(
            go.Bar(
                x=names,
                y=spec["y"],
                marker={"color": colour},
                text=[shown(v) for v in spec["y"]],
                textposition="outside",
                cliponaxis=False,
                hovertemplate="%{x}: %{y:,.1f}<extra></extra>",
            )
        )
        fig.update_layout(showlegend=False)
    else:
        for name, s in spec["series"].items():
            code = name if name in theme.REGIONS else None
            colour = theme.ACCENTS[mode].get(code, colours["accent"])
            fig.add_trace(
                go.Scatter(
                    x=s["x"],
                    y=s["y"],
                    mode="lines+markers",
                    name=label(spec["by"], name) if name else "",
                    line={"width": 2.5, "color": colour},
                    marker={"size": 7},
                    hovertemplate="%{y:,.1f}<extra></extra>",
                )
            )
        if spec["period"] == "year":
            fig.update_xaxes(type="category")
        fig.update_layout(showlegend=len(spec["series"]) > 1)
    fig.update_layout(
        template=template,
        height=300,
        font=template.layout.font,
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        margin={"t": 32, "l": 8, "r": 8, "b": 8},
    )
    fig.update_yaxes(title=unit if unit else None, rangemode="tozero" if spec["kind"] == "bar" else "normal")
    return fig


def label(by: str | None, value) -> str:
    text = str(value)
    if by == "region":
        return theme.SHORT.get(text, text)
    if by == "fuel":
        return FUEL_GROUPS.get(text, text)
    if by == "source":
        return SOURCE_NAMES.get(text, text)
    return text


def to_rgba(hex_colour: str, alpha: float) -> str:
    h = hex_colour.lstrip("#")
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{alpha})"
