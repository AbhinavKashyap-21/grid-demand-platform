# Grid Demand Platform

Next-day electricity demand forecasts for five US grid regions, with a dashboard and a chat assistant.
Design: [architecture document](Grid_Demand_Platform_Architecture.pdf).

**Status:** phase 3 (forecasting). History from 2019 is loaded in dev, the model is registered and
next-day forecasts can be run by hand. A dashboard runs locally. There is no daily schedule or assistant yet.
See [phase 0 progress](docs/phase0.md).

## Local checks

    pip install ruff==0.12.0 pytest==8.4.2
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

Pages: overview, forecast, history, accuracy and data health. It reads the snapshot only; it is not
deployed yet.

The overview draws tomorrow's demand curve over the forecast sunlight; choose a region to see its day.
The **Dark** switch at the top right turns the page black, and the address keeps the choice (`?dark=1`).
The overview and forecast charts are HTML, CSS and JavaScript in `app/web/`. Motion is skipped when the
system asks for reduced motion.

## Layout

| Path | Contents |
|---|---|
| `infra/` | Terraform: schemas, landing volume, service principals, grants |
| `databricks.yml`, `resources/` | Declarative Automation Bundle |
| `src/grid/` | Python package |
| `app/` | Streamlit dashboard |
| `scripts/phase0/` | One-off checks that could change the design |
| `.github/workflows/` | CI and manual dev deploy |
