# Grid Demand Platform

Next-day electricity demand forecasts for five US grid regions, with a dashboard and a chat assistant.
Design: [architecture document](Grid_Demand_Platform_Architecture.pdf).

**Status:** phase 0 (foundations). Nothing has been deployed yet. See [phase 0 progress](docs/phase0.md).

## Local checks

    pip install ruff==0.12.0 pytest==8.4.2
    ruff check .
    pytest -q

## Layout

| Path | Contents |
|---|---|
| `infra/` | Terraform: schemas, landing volume, service principals, grants |
| `databricks.yml`, `resources/` | Declarative Automation Bundle |
| `src/grid/` | Python package |
| `scripts/phase0/` | One-off checks that could change the design |
| `.github/workflows/` | CI and manual dev deploy |
