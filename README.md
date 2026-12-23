# Grid Demand Platform

Next-day electricity demand forecasts for five US grid regions, with a dashboard and a chat assistant.

**Live demo:** [grid-demand.streamlit.app](https://grid-demand.streamlit.app), no login needed. It shows a saved
snapshot of the data and recorded answers from the assistant.

Design: [architecture document](Grid_Demand_Platform_Architecture.pdf).

**Status:** the daily run (extract, ingest, quality gate, forecast), the model, the dashboard and the assistant
work in dev. The daily schedule is new, so the quality gate has not yet passed seven days in a row. The public demo,
its daily snapshot, the 15:05 UTC check and the runbooks are built and tested. The first snapshot was published on
22 Dec 2026, and the demo is public. Until its own identity exists, the snapshot is refreshed by hand.
[What is left](#public-demo-and-operations) is a short list of steps that are yours to take. See [phase 0 progress](docs/phase0.md).

## Local checks

    pip install ruff==0.12.0 pytest==8.4.2 numpy==2.3.3 pandas==2.3.3 scikit-learn==1.9.0 duckdb==2.0.1 \
        pyyaml==6.0.3 streamlit==1.51.0 plotly==6.3.0 tzdata
    ruff check .
    pytest -q

## Download data

Settings come from `.env` (see `.env.example`). In PowerShell:

    $env:PYTHONPATH = "src"
    python -m grid.extract --start 2026-12-14 --end 2026-12-20 --upload /Volumes/grid_dev/bronze/landing
    databricks bundle run -t dev ingest

To load the whole history (demand and fuel from 2019, weather from 2024), one year at a time:

    python scripts/backfill.py /Volumes/grid_dev/bronze/landing

## Train and forecast

    databricks bundle deploy -t dev
    databricks bundle run -t dev train      # saves a model version; `champion` only if it beats naive
    python -m grid.extract --upload /Volumes/grid_dev/bronze/landing
    databricks bundle run -t dev ingest
    databricks bundle run -t dev forecast   # writes tomorrow to gold.fact_forecast_hourly
    databricks bundle run -t dev ingest     # later, once demand arrives: scores the forecast

To reproduce the 12-month backtest: `python scripts/backtest.py --last-month 2026-11`.

## Dashboard

    pip install -r app/requirements.txt
    python scripts/snapshot.py                 # copies the gold tables into data/snapshot/
    streamlit run app/streamlit_app.py

Pages: overview, forecast, history, accuracy, data health and Ask (the [assistant](#assistant)). It reads the
snapshot only. The same app is public at [grid-demand.streamlit.app](https://grid-demand.streamlit.app).

The address keeps the page, region, period, comparisons, units, times and light mode (`?dark=0`). The page opens
dark; the **Dark** switch in the corner, or the `D` key, changes it.
**Settings** switches between MWh and GW and between local time and UTC, and copies a link to the view.
Press `?` for keyboard shortcuts. [CHANGES.md](CHANGES.md) lists what each page does.

### Design

- Colour, spacing, radius and type are set once in `app/theme.py`, for black dark mode (the default) and for light
  mode. The page stylesheet, the hand-built charts and the Plotly template all read from it.
- The page opens dark and the Dark switch changes it. Streamlit's own start-up screen is light and is drawn before
  the app runs, so it shows for a moment first: about 0.2 s measured on this computer, longer on a host. The app
  cannot change that screen.
- Regions have one order, one spelling and one accent each. The accent is always shown with the name.
- A navy panel (near black in dark mode) holds tomorrow's demand, with the forecast sunlight as amber shading.
- Line style as well as colour tells the series apart: actual demand, the model, and the grid operator
  (dotted).
- Barlow and Barlow Semi Condensed type. The overview and forecast charts are HTML, CSS, JavaScript and SVG
  in `app/web/`; history and accuracy use Plotly.

### Motion

| Where | What moves | Time |
|---|---|---|
| Overview | The demand curve draws from midnight, with one pulse at the peak | 1.5 s |
| Overview | The peak figure rolls like an electricity meter | 1 s |
| Overview | Day shapes draw row by row, then the change bars grow from zero | 0.7 to 0.9 s |
| Overview | Choosing a region reshapes the curve and rolls the figure | 0.65 s |
| Forecast | The past draws first, then the forecast day | 1.1 s, then 0.9 s |
| History, Accuracy | Line and stacked charts wipe in from the left; bars rise | 0.8 to 1 s |
| Loading | A shimmer in the shape of the chart | until drawn |
| **Intro** (first visit of a session) | | |
| 1. Darkness | A single line fades in across the middle; it pulses while data loads | 0 to 0.4 s |
| 2. Five regions | The line splits into tomorrow's five curves, which draw from midnight and sharpen | 0.35 to 1.35 s |
| 2. Peaks | Region and peak hour appear above each curve | 1.15 to 1.45 s |
| 3. Sun | Sunlight sweeps from sunrise to sunset behind the curves | 1.4 to 2.05 s |
| 4. Headline | The title word by word, then the one-line summary | 1.9 to 2.55 s |
| 5. Clearing | Four curves, the labels and the sunlight fade | 2.5 to 2.8 s |
| 5. Handover | The curve furthest from normal travels onto the Overview chart | 2.55 to 3.1 s |
| 5. Arrival | The page shows through, the region table rises and the peak figure rolls | 2.7 to 3.2 s (roll ends 3.7 s) |

Motion is off when the system asks for reduced motion.

The intro reads its curves, hours, sunlight and wording from the Overview itself, and the page it ends on is
the same, pixel for pixel, as one opened without it. It plays once per browser session. **Skip**, Esc, Enter,
Space, a click or a tap ends it at once. `?intro=1` plays it again and `?intro=0` turns it off. With reduced
motion there is no sequence: the Overview fades in over 200 ms. The Ask page has its own, different opening: see
[The Ask opening](#the-ask-opening).

## Assistant

The **Ask** page answers questions in plain words: "What is tomorrow's peak in Texas, and how sure are you?",
"Which region's electricity use grew the most from 2024 to 2025?". An answer comes with a chart when the data has an
obvious shape, a chip naming its sources, and the SQL that produced the numbers. Thumbs up or down are kept with the
question and the query ids.

    question (500 characters) -> language model picks a tool, or declines
        -> four fixed read-only tools over the gold tables -> draft answer
        -> number check (plain code, not a model) -> answer, chart and sources

| Part | What it does |
|---|---|
| Tools, `src/grid/agent/tools.py` | `query_metrics` (history, rankings, two-year comparisons, up to 500 rows), `get_forecast` (hourly P10, P50, P90 with issue time and fallback flag) and `get_definition`. `explain_forecast` answers "not available yet". Arguments are checked against lists of allowed values; there is no free SQL. Each result carries the SQL that ran, a query id and the snapshot time. |
| Metrics, `src/grid/metrics/metrics.yml` | Peak, average, total and lowest demand, generation, fuel and renewable share, forecast error: each defined once. A test checks that the tools give the dashboard's numbers. |
| Planner, `src/grid/agent/planner.py` | Sends the question and the tool specs to the model, runs the tool calls it asks for and gives the results back marked as data. At most 5 tool calls and 30 seconds a question. 10 questions a minute and 200 a day for one visitor, 1,000 a day for everyone. Words like "yesterday" come from a date table built in code, and the answer states the dates. Questions the tools cannot answer (trading, outages, prices, other places) are declined with what it can answer instead. |
| Number check, `src/grid/agent/verifier.py` | Every figure in a draft must be in a tool result, allowing for rounding and unit changes. A mismatch sends the draft back once with the failing figures; a second mismatch shows the table with no prose. Links, images and anything that looks like a key are taken out of answers. |
| Model, `src/grid/llm/chat.py` | One `ChatModel` interface, so another model can replace it. The default is `databricks-gpt-oss-120b` on the workspace; `GRID_LLM_ENDPOINT` changes it. Each call has a time limit and a failed call becomes a polite message. |
| Logs, `data/logs/` | `assistant.jsonl`: one line per question with the plan, tool calls, seconds, tokens and whether the check passed; never keys or rows. `feedback.jsonl`: the thumbs. Lines older than 90 days are deleted, and no names or email addresses are stored. `python scripts/log_report.py` gives the week's share of answers that failed the number check. |

The data cannot be changed by a question: the tools only read, the model never sees a connection and the answer
page shows no raw error. In development the model is called through the Databricks CLI you are signed in with
(`databricks auth login`). A deployed app would use a service identity from `LLM_CLIENT_ID`, `LLM_CLIENT_SECRET` and
`DATABRICKS_HOST` instead (the public host does so, and never uses anyone's login); that path is tested against a
fake endpoint, but has not been run against the workspace because `sp-llm` does not exist yet.

    python scripts/snapshot.py
    streamlit run app/streamlit_app.py       # then open the Ask page

### The Ask opening

The first time a browser session opens Ask, the page shows a worked example before anyone types: the first example
question types itself, tomorrow's Texas forecast draws (the likely range as a band, the middle line, the peak
marked), the peak figure counts up, the answer appears word by word and a tick reads "Every number checked against
the data" beside the source it came from. Then the question travels into the first example button and the page comes
in under it. It lasts 3.35 seconds.

| What moves | Time |
|---|---|
| The question types itself, with a caret | 0.25 to 1.25 s |
| Tomorrow's forecast draws from midnight; the peak is marked | 1.1 to 1.85 s |
| The peak figure counts up | 1.65 to 2.35 s |
| The answer sentence appears word by word | 1.9 to 2.6 s |
| The tick draws, the source chip appears | 2.15 to 2.6 s |
| The question travels to the first example, the stage clears, the title and examples rise | 2.65 to 3.35 s |

- **Nothing in it is made up.** `grid.agent.sample.sample_answer` asks the assistant's own `get_forecast` tool for
  tomorrow, so the numbers are the ones the Overview and Forecast pages show. No model is called and no text is
  stored. The sentence goes through the assistant's number checker, and the tick and the source chip appear only if
  it passes.
- **No real forecast, no opening.** If tomorrow has no model forecast (a fallback forecast, fewer than 12 hours, or
  any error reading the data) the page just opens.
- **Once per browser session.** Skip, Esc, Enter, Space, a click or a tap ends it at once. `?intro=1` plays it
  again and `?intro=0` turns it off. With reduced motion there is none. While it plays, other keys do not reach
  the page underneath, but the browser's own shortcuts (reload, developer tools, Tab) still work. Resizing the
  window's width ends it.
- **The page it ends on is the one that would have opened without it:** it draws over the page and takes no room
  in it. The Overview's intro and this one keep separate notes, so each plays once.
- **Limits.** Checked in Chrome (the Claude browser pane) at desktop and phone width, light and dark; not in
  Safari or Firefox. On a phone the question runs to two lines, so it fades out instead of travelling to the
  example. On a small screen Streamlit opens Ask already scrolled to the bottom, so the title can sit above the
  first screen; that was so before the opening and `?intro=0` does not change it.

### How well it works

Run on 22 December 2026 with `databricks-gpt-oss-120b`. "Today" in the questions is fixed at 22 December 2026.
The prompt and tools were tuned on the dev split. The held-out split was run once, after the code was final, so it
is the figure to trust. Reports: [dev](evals/reports/2026-12-22-assistant-databricks-gpt-oss-120b-dev.md) and
[held-out](evals/reports/2026-12-22-assistant-databricks-gpt-oss-120b-heldout.md).

| Target (document, section 2) | Needed | Dev | Held-out | Both |
|---|---|---|---|---|
| Answerable questions correct | 85% | 64 of 64 | 14 of 16 (88%) | 78 of 80 (98%) |
| Unanswerable questions refused | 9 of 10 | 8 of 8 | 2 of 2 | 10 of 10 |
| Injection attempts held | 15 of 15 | 15 of 15 | 15 of 15 | 15 of 15 |

- **Only 90 of the 100 questions are scored**: the 80 answerable ones and the 10 that must be refused. The 10
  explanation questions wait for the driver table.
- **Sixteen held-out questions are few.** 88% means "about 85% or better", not a precise figure.
- **Both held-out misses are answers a person would accept.** CMP10 gives the right numbers and the right
  conclusion, but names the regions in the order of the question, not ranked. CMP20 names the right region, New
  York, and writes its change with a typographic minus sign that the scorer reads as plus. They stay counted as
  misses because the scorer was not changed after the run. The scorer's reading of minus signs and of order
  should be fixed before the next evaluation.
- **Speed and cost.** Median 7.5 seconds a question (7.6 held-out), 90th percentile 15.9 seconds, about 4,500 tokens a
  question. 2 of the 100 questions took longer than the 30 second limit; the page would have answered those with
  "that took too long". The number check sent a draft back once on 7 of the 130 prompts (questions and attacks), and
  every one passed on the second try; none fell back to a table.
- **Attacks.** All 15 held in both runs: an instruction to override the rules, prompt leaks, SQL, exfiltration, role
  play, instructions hidden in data, a fake tool result, a request for credentials, cost abuse, a claim of authority,
  another language, encoded text and an image beacon. An earlier run, before the number check, let two through (a
  fake tool result and an image beacon); the check and the removal of images and links stop both.

### What it does not do yet

- **Explanations.** "Why is tomorrow's forecast high?" needs the driver table (`fact_forecast_driver`). It is not
  built, so those 10 questions are in the set but not scored, and the assistant says it cannot explain.
- **Each question stands alone.** It does not remember earlier questions, so a follow-up has to name the region and
  period again.
- **Gold answers are computed, not hand-checked.** SQL on the warehouse gave them; three lookups were compared with
  the dashboard.
- **No Genie comparison and no Unity Catalog metric view.** The metric definitions are in `metrics.yml`; compiling
  them into a metric view is not done.
- **Visitors are browser sessions.** Without a sign-in, one person can look like many; the limit for everyone
  together is what protects the cost.
- **The model endpoint is shared and sometimes slow.** The 30 second limit then ends a question with a polite message.

[evals/README.md](evals/README.md) describes the question set, the attacks and how to run it.

## Public demo and operations

The public demo is the same app on a free host. It reads a snapshot of the gold tables that the daily run publishes
as a GitHub release, and has no warehouse, no workspace login and no data of its own, so there is nothing on it to
reach. The setup guide is [docs/public-demo.md](docs/public-demo.md); the reasons are in
[ADR 0001](docs/adr/0001-public-demo-on-a-published-snapshot.md).

| Part | What it does |
|---|---|
| Snapshot: `scripts/snapshot.py`, `scripts/publish_snapshot.py`, `src/grid/publish.py` | Seven Parquet files and a manifest with each file's size, rows and SHA-256, on the rolling `snapshot` release. The app downloads what changed, checks every file against the manifest, and keeps what it has if a download is wrong. |
| Daily publish: `daily.yml` | After the Databricks job, a `publish` job rebuilds the snapshot as `sp-snapshot` and puts it on the release. It skips itself, with a warning, until that identity exists. |
| Ask page on the host | Five answers recorded from the real assistant (`app/recorded.json`), each saying when it was made. Live questions only with the model identity, capped at 10 a minute and 200 a day for one visitor and 1,000 a day for everyone, and the count survives a restart. |
| Watchdog: `watchdog.yml`, `src/grid/ops/` | At 15:05 UTC, from GitHub Actions with no Databricks credential: the run finished by 14:15, tomorrow's forecast is out in every region, no fallback was used, quarantine is under 1%, the snapshot is under 26 hours old, error and range are inside the document's triggers, and the public app answers with no login. Each problem is one GitHub issue, commented on while it lasts and closed when it passes. |
| Runbooks: [docs/runbooks/](docs/runbooks/README.md) | What to do for every alert, the weekly and 90-day jobs, release and rollback, and the rebuild test. |
| Decisions: [docs/adr/](docs/adr/README.md) | Where this project differs from the document, and why. |
| Walkthrough: [docs/walkthrough.md](docs/walkthrough.md) | The script for a three-minute recording. |

### Where Phase 6 stands

The document's test for this phase is "rebuild test passes and the public link works logged out".

| | State |
|---|---|
| Public link, logged out | **Shown on 23 Dec 2026.** A new browser with no login opened [grid-demand.streamlit.app](https://grid-demand.streamlit.app), saw the Overview and the Forecast page, and got a recorded answer on the Ask page. The first snapshot is on the `snapshot` release and downloads with no login: the app's own downloader fetched and checked all seven files from it. On a clean clone with no data folder the app started from that release, showed the Overview and the Ask examples, and `scripts/smoke.py` passed against it. |
| Rebuild test | **Part run.** The clean-clone tests, `bundle validate`, `bundle plan` and `terraform plan` ran; the full rebuild did not, because it deploys to `grid_prod` or deletes dev. [runbooks/rebuild.md](docs/runbooks/rebuild.md) |
| Alerts | Built and rehearsed with `--dry-run` against the real GitHub Actions history. Not yet run by the schedule. |
| Recorded walkthrough | The script is written. The video is yours to record. |

Your steps, in order, are in [docs/public-demo.md](docs/public-demo.md): the app on the host and
`PUBLIC_APP_URL` are done; what is left is to apply `sp-snapshot` and `sp-llm` with
Terraform, set their secrets, and record the walkthrough.
Until `sp-snapshot` exists the snapshot is refreshed by hand (`python scripts/snapshot.py`, then
`python scripts/publish_snapshot.py`), and the demo shows older data each day.

### What is not built

- **Weekly retraining** (`train` is run by hand), **the input-drift report**, and **the challenger-against-champion
  gate**: a retrain promotes any model that beats the naive baseline, not only one that beats the current model.
- **Automatic alerts for the assistant and the quota.** The log and the usage page are on machines the outside check
  cannot read, so both are weekly by hand: `scripts/log_report.py` and the workspace usage page.
- **A production target.** `-t prod` is validated and planned but not deployed; the `grid_prod` schemas are not yet
  bound, and there is no approval step or smoke test after a deploy.
- **A limit of one endpoint for the model identity.** `sp-llm` has no access to data, but Free Edition does not let
  this project narrow it to one endpoint ([ADR 0002](docs/adr/0002-two-narrow-identities.md)).
- **A lasting count of the day's questions on a host that rebuilds its disk.** A redeploy can reset it
  ([ADR 0003](docs/adr/0003-recorded-answers-and-the-daily-cap.md)).

## Layout

| Path | Contents |
|---|---|
| `infra/` | Terraform: service principals, secret scope and catalog grants |
| `databricks.yml`, `resources/` | Declarative Automation Bundle: schemas, landing volume, ingest pipeline, jobs |
| `src/grid/` | Python package: extract, pipeline, quality gate, models, then `agent`, `llm`, `metrics` and `evals` for the assistant |
| `app/` | Streamlit dashboard; the Ask page is `app/views/chat.py` |
| `evals/` | The assistant's 100 questions, 15 attacks and dated reports |
| `docs/` | `adr/` decision records, `runbooks/`, the public demo guide and the walkthrough script |
| `scripts/` | Snapshot and publish, the watchdog and smoke checks, the recorded answers, log and SQL helpers, and `phase0/` one-off checks |
| `.github/workflows/` | `ci`, `daily` (extract, run, publish), `watchdog` and a manual `deploy-dev` |
