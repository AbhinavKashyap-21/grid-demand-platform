# 0003. Recorded answers and a daily cap that survives a restart

Accepted, 2026-12-22.

## The document says

On the public demo the chat is "a live model with a global daily cap, then recorded examples". Questions are
logged and deleted after 90 days, with no names or email addresses stored with them.

## Decided

- **Recorded examples.** `scripts/record_examples.py` asks the real assistant the five example questions on the
  Ask page and saves the answers in `app/recorded.json`: text, tool results, SQL, when, from which data and with which
  model. It writes nothing unless every answer passed the number check and has data behind it. A test checks the
  saved answers again with the same checker.
- **When they are shown.** The host has no model credential, the day's questions are used up, or the live model
  fails on an example. The answer carries a note: "A recorded answer, made on 22 Dec 2026 from data as of ...". There
  are no thumbs on it. Any other question gets a plain message that points to the examples. Typing is switched off
  while the live model is off.
- **A public host never uses a person's login.** It reaches the model only with all three of `LLM_CLIENT_ID`,
  `LLM_CLIENT_SECRET` and `DATABRICKS_HOST`. Without them it does not try the Databricks CLI.
- **The cap survives a restart.** The day's count for everyone is written to `data/logs/limits.json` (day and count,
  atomically) and read back at start, so a restart does not hand out a fresh allowance. `RateLimit.exhausted()` lets
  the page see that the day is used up without counting a question.
- **Logs expire.** `data/logs/assistant.jsonl` and `feedback.jsonl` lose lines older than 90 days when opened and
  once a day after that. A line whose age cannot be read is removed too. Writing a log never stops an answer.
  The Ask page says questions are logged, without names or email addresses, and deleted after 90 days.

## Costs

- **The cap is kept on the host's disk.** A host that rebuilds its disk on every deploy (Streamlit Community Cloud
  does) forgets the count when it redeploys. A person who can make the host redeploy can spend one more day's
  allowance, not more. The Free Edition quota is the hard stop behind it, and a lasting fix needs a store outside the
  host.
- **Visitors are browser sessions.** One person can look like many. The cap for everyone is the real guard, the
  per-visitor limits are manners.
- **A recording gets old.** The first example talks about tomorrow's forecast. The note says when it was made and that
  newer data may give another answer. Record again after the data has moved ([release-and-rollback](../runbooks/release-and-rollback.md)).

## What would change it

A paid host with a database (store the count and the logs there), or a model endpoint with its own budget.
