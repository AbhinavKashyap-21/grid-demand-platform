# The assistant answered wrongly, or too many answers failed the number check

**Trigger (the document):** verifier mismatches over 5% of answers in a week, or a person reporting a wrong answer
(a thumbs-down, an email, a message). This is not automated: the log is on the machine that runs the app, which the
outside check cannot read.

**What people see:** a table with no prose where the number check failed twice, a wrong or odd answer, or a polite
refusal of something it should answer.

## Check

1. The weekly figure, where the app runs:

       python scripts/log_report.py

   It counts the last 7 days and exits 1 if more than 5% of answers were not verified. `--days 30` widens it.
2. The questions themselves are in `data/logs/assistant.jsonl` (the question, the plan, each tool call and its
   arguments, seconds, tokens and whether the check passed; never a key or a table row), and the thumbs in
   `data/logs/feedback.jsonl`. Both are deleted after 90 days.
3. Find the question, then ask it again on a machine signed in to Databricks (`streamlit run app/streamlit_app.py`,
   page Ask) and open **The query behind this answer**: the SQL and the tool arguments say which of the three went
   wrong: the planner chose the wrong tool or period, the tool computed something other than was meant, or the
   model wrote a number that is not in the result.

## Fix: the question goes into the evaluation set first

The document: "Add the question to the evaluation set first, then fix."

1. Add it to the set in `evals/build.py`, which defines every question and writes `evals/questions.json`: append an
   item to the list for its category, with the SQL that gives the right answer, and give it `split="dev"`. Without
   that, its position decides: one question in five is held out, and a held-out question must not be tuned on, so
   a new one never goes there. Run `python evals/build.py --check` to see whether any existing answer has moved
   (the source revises its numbers), then `python evals/build.py` to freeze the new gold value.
   [evals/README.md](../../evals/README.md) describes the set.
2. Run the assistant on `dev` and see it fail:

       python -m grid.evals.run assistant --split dev

3. Fix the cause: the system prompt in `src/grid/agent/planner.py`, a tool in `src/grid/agent/tools.py`, or a
   definition in `src/grid/metrics/metrics.yml`.
4. Run `dev` again. Every run also tries the 15 injections, and the three dummy runs in the evaluation README
   (`always_refuse`, `oracle`, `echo`) must still score as it says. Then `pytest -q`.
5. If the question is one of the five examples, or an example's answer changed, record them again
   ([release-and-rollback](release-and-rollback.md#refresh-the-recorded-answers)).

## Stop the harm meanwhile

If answers are wrong in a way that matters, take the live model off the public host: remove `LLM_CLIENT_ID` and
`LLM_CLIENT_SECRET` from the host's secrets and reboot the app. The Ask page then offers only the five recorded
answers ([ADR 0003](../adr/0003-recorded-answers-and-the-daily-cap.md)).

## Confirm

`log_report.py` is under 5% a week later, and the new question passes in `dev`.
