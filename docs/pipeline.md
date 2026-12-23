# Running the pipeline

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
