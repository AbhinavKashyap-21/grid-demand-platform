# Grid Demand Platform

Next-day electricity demand forecasts for five US grid regions, with a dashboard and a chat assistant.
Design: [architecture document](Grid_Demand_Platform_Architecture.pdf).

**Status:** phase 1 (ingestion). One week of data is loaded into the dev bronze tables. See [phase 0 progress](docs/phase0.md).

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

## Layout

| Path | Contents |
|---|---|
| `infra/` | Terraform: schemas, landing volume, service principals, grants |
| `databricks.yml`, `resources/` | Declarative Automation Bundle |
| `src/grid/` | Python package |
| `scripts/phase0/` | One-off checks that could change the design |
| `.github/workflows/` | CI and manual dev deploy |
