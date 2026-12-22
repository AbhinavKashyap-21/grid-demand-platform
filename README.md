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

The address keeps the page, region, period, comparisons, units, times and dark mode (`?dark=1`).
**Settings** switches between MWh and GW and between local time and UTC, and copies a link to the view.
Press `?` for keyboard shortcuts. [CHANGES.md](CHANGES.md) lists what each page does.

### Design

- Colour, spacing, radius and type are set once in `app/theme.py`, for light and black dark mode. The page
  stylesheet, the hand-built charts and the Plotly template all read from it.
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
motion there is no sequence: the Overview fades in over 200 ms.

## Layout

| Path | Contents |
|---|---|
| `infra/` | Terraform: schemas, landing volume, service principals, grants |
| `databricks.yml`, `resources/` | Declarative Automation Bundle |
| `src/grid/` | Python package |
| `app/` | Streamlit dashboard |
| `scripts/phase0/` | One-off checks that could change the design |
| `.github/workflows/` | CI and manual dev deploy |
