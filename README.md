<p align="center">
  <a href="https://grid-demand.streamlit.app"><img src="docs/readme/hero.svg" width="100%" alt="Grid Demand. Tomorrow's power demand, hour by hour, in five US grids. Forecast curves for 23 December 2026 with their likely range, sunlight and peak hour."></a>
</p>

<p align="center">
  <a href="https://grid-demand.streamlit.app"><b>Open the live demo</b></a> (no login) &nbsp;·&nbsp;
  <a href="https://abhinav-portfolio-henna.vercel.app/crafts/grid-demand.mp4">21-second video</a> &nbsp;·&nbsp;
  <a href="#how-good-is-the-forecast">How good is the forecast?</a> &nbsp;·&nbsp;
  <a href="#ask-it-a-question">The assistant</a> &nbsp;·&nbsp;
  <a href="Grid_Demand_Platform_Architecture.pdf">Architecture document</a> &nbsp;·&nbsp;
  <a href="https://github.com/AbhinavKashyap-21/grid-demand-platform/actions/workflows/ci.yml"><img src="https://github.com/AbhinavKashyap-21/grid-demand-platform/actions/workflows/ci.yml/badge.svg" alt="CI status" align="center"></a>
</p>

Electricity has to be made at the moment it is used, so a grid needs to know today how much people will want tomorrow. **This project forecasts every hour of the next day for Texas, California, PJM, the Midcontinent and New York**, says how sure it is, and keeps score of how it did.

It covers the whole path: public data in, quality checks, a trained model, a dashboard, an assistant that answers questions, and a watchdog that opens an issue when something breaks.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/overview-dark.webp">
  <img src="docs/readme/overview-light.webp" width="100%" alt="The overview for Wednesday 23 December: PJM peaks at 99,992 MWh at 17:00, 4.9% below its 28-day average, with an hourly curve and its 80% range.">
</picture>

## How good is the forecast?

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/error-dark.svg">
  <img src="docs/readme/error-light.svg" width="100%" alt="Average forecast error by region. The model beats the best simple guess in all five regions and beats the grid operator in California only.">
</picture>

**The model beats the best simple guess in all five regions, by 32% to 50%.** The grids' own operators still do better in four of them. The model beats the operator in California.

<details>
<summary>The numbers, and where they come from</summary>

| Region | This model | Grid operator | Same hour, 2 days before | Same hour, 7 days before |
|---|---:|---:|---:|---:|
| Texas (ERCOT) | 3.79% | 1.79% | 6.17% | 7.54% |
| California (CAISO) | 5.02% | 9.19% | 7.43% | 7.93% |
| PJM | 4.15% | 3.49% | 7.94% | 9.01% |
| Midcontinent (MISO) | 3.63% | 2.54% | 6.49% | 7.42% |
| New York (NYISO) | 4.48% | 2.74% | 8.90% | 9.46% |

Error is WAPE: the sum of the misses divided by the actual demand. The model's figures are from a 12-month backtest ending November 2026 ([`backtest_reference.json`](src/grid/ops/backtest_reference.json)): it is trained on the past, skips 48 hours, and is tested on the next month, twelve times. The other columns are worked out from the public snapshot's `accuracy.parquet` for 1 December 2025 to 30 November 2026. The two sources cut days slightly differently (UTC and local time), so read small gaps with care.

</details>

## Ask it a question

"What is tomorrow's peak in Texas, and how sure are you?" The assistant answers in words, draws a chart, names its sources and shows the SQL behind the numbers.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/ask-dark.webp">
  <img src="docs/readme/ask-light.webp" width="100%" alt="An answer: 59,888 MWh peak in Texas at 20:00, with a range of 55,109 to 63,452 MWh, a chart, its source and the query behind it.">
</picture>

**The model picks the tool. Plain code checks the numbers.** Every figure in a draft must appear in a tool's result, or the draft goes back. The tools only read, and there is no free SQL.

| Tested on 22 December 2026 | Tuning questions | Held-out questions |
|---|---:|---:|
| Answerable questions right | 64 of 64 | **14 of 16** |
| Unanswerable questions refused | 8 of 8 | **2 of 2** |
| Attacks held | 15 of 15 | **15 of 15** |

The held-out questions were run once, after the code was final, so that column is the one to trust. Sixteen is a small number. [What the assistant does, how it was tested and what it can't do](docs/assistant.md).

## How it works

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 280, "nodeSpacing": 28, "rankSpacing": 28, "diagramPadding": 4}}}%%
flowchart TB
    SRC[("<b>Public data</b><br/>EIA demand and fuel, Open-Meteo weather")] -- "daily, by GitHub Actions" --> DB
    subgraph DB [Databricks]
        direction LR
        C["<b>Clean</b><br/>bronze, silver,<br/>gold tables"] --> G{{"<b>Quality gate</b>"}} --> F["<b>Forecast</b><br/>P10, P50, P90"]
    end
    DB --> P["<b>Snapshot</b><br/>files with checksums"] --> D(["<b>Dashboard and assistant</b>"])
    P -. "checked at 15:05 UTC" .-> W["<b>Watchdog</b><br/>opens an issue if anything is wrong"]
    classDef sun fill:#ffc247,stroke:#ffc247,color:#101b34
    classDef navy fill:#1b64be,stroke:#1b64be,color:#fff
    class G sun
    class D navy
```

- **The model** is gradient-boosted trees from scikit-learn, one per quantile, using demand 2, 7 and 14 days back, the weather forecast, the hour and holidays.
- **Late or missing data is caught.** That region gets a clearly marked fallback forecast instead.
- **The public demo has nothing to break into.** It reads published files only: no warehouse, no workspace login. The files are checked against a manifest before use.
- **Every alert has a runbook.** The [runbooks](docs/runbooks/README.md) say what to do, and the [decision records](docs/adr/README.md) say why it is built this way.

## Run it

The tests and the dashboard need no Databricks account.

```bash
pip install ruff==0.12.0 pytest==8.4.2 numpy==2.3.3 pandas==2.3.3 scikit-learn==1.9.0 duckdb==2.0.1 \
    pyyaml==6.0.3 streamlit==1.51.0 plotly==6.3.0 tzdata
pytest -q

pip install -r app/requirements.txt
streamlit run app/streamlit_app.py     # with no data folder, it downloads the public snapshot
```

To load the data, train and forecast on your own workspace, see [running the pipeline](docs/pipeline.md).

## Where things are

| Path | What |
|---|---|
| [`src/grid`](src/grid) | Extract, pipeline, quality gate and models, then `agent`, `llm`, `metrics` and `evals` for the assistant |
| [`app`](app) | The Streamlit dashboard and its hand-built charts |
| [`evals`](evals) | The assistant's 100 questions, 15 attacks and dated reports |
| [`resources`](resources), [`databricks.yml`](databricks.yml) | Databricks bundle: schemas, pipeline and jobs |
| [`infra`](infra) | Terraform: service identities, secrets and grants |
| [`.github/workflows`](.github/workflows) | Tests, the daily run, the watchdog and a manual deploy |

**Guides:** [dashboard and design](docs/dashboard.md) · [assistant](docs/assistant.md) · [pipeline](docs/pipeline.md) · [public demo and operations](docs/operations.md) · [what changed in the redesign](CHANGES.md)

## Not done yet

- The assistant can't explain *why* a forecast is high or low, and doesn't remember earlier questions.
- Retraining is started by hand, and a new model only has to beat the simple guess, not the current model.
- There is no production target yet: everything runs in dev. [The full list](docs/operations.md#what-is-not-built).

---

<sub>Demand and generation: U.S. Energy Information Administration. Weather: Open-Meteo.com (CC BY 4.0).</sub>

<sub>Made by Abhinav Kashyap, who also built <a href="https://github.com/AbhinavKashyap-21/nyaya-rag">Nyaya</a>, <a href="https://github.com/AbhinavKashyap-21/invoice-exception-desk">Invoice Exception Desk</a>, <a href="https://github.com/AbhinavKashyap-21/desk-hand">Deskhand</a> and <a href="https://github.com/AbhinavKashyap-21/LLM-Monitoring">LLM Monitoring</a>.</sub>
