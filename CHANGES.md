# Dashboard redesign: what changed

Branch `ui-v2`. Streamlit, the hand-written SVG charts and Plotly stay; no chart library was added.

## The numbers

The old and new dashboards were run side by side on the same snapshot on 21 December 2026, and every
figure was read off both: Overview 660 values, Forecast 4,090, History 50,354, Accuracy 135 and Data
health 20. None differ. What differs is presentation: full region names, fuel columns in stack order and
a proper minus sign.

The snapshot includes the fix for the bad PJM demand spike of July 2020, which is a data change made
before the redesign. It moves four PJM daily peaks, leaves seven California days of 2019 out of History,
and shows California's operator error over 365 days as 9.3% instead of 9.4%. None of these is in the
original screenshots.

## Every page

| Before | After |
|---|---|
| Colours and sizes written in several places | One set of design values in `app/theme.py`, for both modes and all charts |
| Separate dark stylesheet, `dark.css` | The same stylesheet in both modes |
| No product name | Mark and name, pill navigation, sticky blurred header, visible focus rings |
| Short and long region names mixed | One list: Texas (ERCOT), California (CAISO), PJM, Midcontinent (MISO), New York (NYISO), each with its own accent |
| Snapshot time in the footer | Status line under the header: data time, forecast day, stale regions. Snapshot time is on Data health |
| Settings only for Dark | Settings: MWh or GW, local time or UTC, copy link to this view |
| Only `?dark=1` in the address | Page, region, period, comparisons, units and times are in the address |

Also new: keyboard shortcuts (1 to 5 region, left and right arrows along the chart, D dark mode, ? help),
info icons explaining WAPE, 80% range, ISO/RTO and peak hour, and a notice with a Refresh button when a
newer snapshot arrives (checked every 15 minutes).

**A fault in the first version of this redesign, now fixed:** the font import inside the Overview and
Forecast panels was ignored, so they drew in a fallback font instead of Barlow. A test now guards it, and the
screenshots in `screenshots/v2/` were retaken.

## Intro

A first visit of a browser session now opens with a 3.2 second sequence in which the app assembles from
tomorrow's figures and ends on the Overview. The steps and timings are in the Motion table in [docs/dashboard.md](docs/dashboard.md#motion).

| Before | After |
|---|---|
| The Overview draws itself in | Line, five curves, sunlight, headline, then the chosen curve becomes the chart |
| Same on every visit | Once per browser session, per tab; `?intro=1` replays, `?intro=0` turns off |
| Not skippable | Skip button, Esc, Enter, Space, click or tap |

- It plays only when a visit starts on the Overview.
- The sunlight runs from the first to the last sunlit hour of the region shown; the data has no sunrise time.
- The softness and glow are layered faint strokes rather than blur filters, which dropped frames.
- Streamlit's own start-up screen still appears first, and in dark mode it is visibly light.
- On a 390 px phone the bottom of the chart sits below the first screen, so the curve lands partly out of view.
- Speed was measured on this computer in headless Edge, with a slowed processor standing in for a phone. Most
  runs drop a few frames, and a short hitch can show as the page comes through at 2.75 s. That browser also
  froze now and then for 0.2 to 1 s; plain loads without the intro froze as often.

## Overview

| Before | After |
|---|---|
| Figures of equal weight | Region, then peak, then three chips: peak hour, 80% range, temperature |
| Change against the 28-day average in the table | Also beside the peak, coloured |
| Bars without a clear zero | Bars grow from a zero line with the value beside them |
| Small curves on their own scales | One scale, with a baseline and a note saying so |
| One sentence under the title | Region furthest from normal, peak risk, and the largest model to operator gap when there is one |

New: peak risk badge ("Near record" within 3% of the 12-month high, or "Upper range above last year's
high"), PNG and CSV export, and the chosen region stays in the address. The threshold is
`NEAR_RECORD_PCT` in `src/grid/dashboard.py`.

## Forecast

| Before | After |
|---|---|
| All hours the same width | The forecast day is wider |
| No marker for where the data ends | "Now" line at the last actual hour, and hatching for hours not yet reported |
| Value box only on hover | Rests on the peak hour, placed where it hides the least |
| Colour-only legend | Legend draws each line style |
| Plain table, not sortable in dark mode | Sortable table with a fixed header and CSV download |

New: compare with yesterday or the same weekday last week, temperature strip, model against operator gap
bars, peak risk badge, export, and replay of a past day with its error.

## History

| Before | After |
|---|---|
| Default Plotly look | Shared template: no upright grid lines, styled hover box |
| Daily peak only | Daily peak, 7-day average, and the highest peak labelled |
| Fuel colours from a general list | A colour per fuel, checked for colour-blind readers, in a fixed stack order |
| Unfinished month looks like the others | Hatched and faded |

New: this week against the same week of earlier years, renewable share with its record month, export.

## Accuracy

| Before | After |
|---|---|
| Blue info box when the model has no score | Says when the first score is expected, with a placeholder in the legend |
| Value labels could be clipped | Headroom above the bars |
| No summary | One line written from the figures |

New: rolling 7-day error, error by weekday, five biggest misses, replay a past day.

The summary line is generated, so it says what is true now: the grid operator beats both simple
baselines in four of five regions, not in California.

## Data health

| Before | After |
|---|---|
| One wide table | Five status cards with the age of the data; the exact UTC time on hover |
| Method and version repeated on every row | One note when they are all the same |
| Set-aside rows as a plain table | Same table with a bar per row, identical in both modes |

New: a 30-day strip per region (hours reported and hours flagged suspect).

## Phone

The menu button says "Menu", the dark panels run edge to edge, chips wrap, rows are tall enough to tap,
dates on the Forecast axis thin out, and the value box sits above the chart. The five region buttons wrap
onto two lines.

## Not built, because the data is not there

| Asked for | What is missing |
|---|---|
| Compare with the same date last year | That day's hourly demand is not in the snapshot |
| Error by hour of day | The snapshot has one error figure per day |
| Bad rows per day, and when data arrived | Set-aside rows are stored without dates or arrival times |
| What drove the forecast, pipeline run history | Not recorded |

Each shows an empty state that says so.

## Built, but waiting for data

The model against operator gap, replay, and this model's accuracy need a forecast day that has both the
forecast and actual demand. None exists yet, so they show empty states. They were tested on a throwaway
copy with made-up demand for 22 December.

## Checks

- `ruff check .` passes and `pytest -q` gives 42 passed.
- Every page in light and dark at 1440 px (saved at 2160 px wide) and at 390 px: no sideways overflow.
- Text contrast is AA in both modes. The lowest pair is 4.96:1 in light and 7.11:1 in dark; on the
  brightest part of the sunlight shading it is 4.7:1.
- Reduced motion, emulated in the browser: the charts are complete from the first frame and nothing moves.
- PNG and CSV export, copy link, units, times, shortcuts, sorting and the refresh notice were exercised.
- Intro, light and dark, at 1440 px and 390 px: the page after it, and after skipping it, is identical pixel
  for pixel to a plain load. Every skip input, once per session, both address flags, reduced motion and a
  held-back download were exercised in headless Edge.

## Known limits

- Streamlit's own start-up screen cannot be given a skeleton.
- Opening a page other than Overview directly logs two 404 errors in the console. They are Streamlit's
  own requests; the page works.
- Phone layouts were checked in an emulated window, not on a phone. Screen reader labels and summaries
  are in place but were not tried with a screen reader. Only Chromium browsers were used.
- `app/requirements.txt` is unchanged.

## Files

| File | Why |
|---|---|
| `app/theme.py`, `app/ui.py`, `app/views/` (new) | Design values, shared parts, one module per page |
| `app/streamlit_app.py` | Now only the shell: header, navigation, status line, footer |
| `app/web/` | Rebuilt stylesheets and charts; new `bits.css`, `tools.html`, `keys.html`, `table.html` |
| `app/web/intro.html`, `intro.js` (new) | The intro; `overview.js` hands its chart over to it |
| `app/web/dark.css` | Removed |
| `src/grid/dashboard.py` | New calculations for the new features; existing ones unchanged |
| `tests/test_dashboard_features.py` (new) | Tests for those calculations |
