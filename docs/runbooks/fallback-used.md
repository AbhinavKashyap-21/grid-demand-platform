# A fallback forecast was published

**Alert:** `Watchdog: A fallback forecast was published`. It names the regions and the method (`naive_48h` repeats the
same hour from two days earlier, one week earlier if that is missing).

**What people see:** a warning on the Overview ("Fallback in use: some regions show a simple copy of earlier
demand, not the model"), the same kind of note on the Forecast page for that day, and the Data health page names the
method used for each region. The forecast is still a real, labelled forecast, only a plainer one, and it has no range.

## Check

The fallback is written when a blocking rule fails: `demand is recent enough`, `weather covers every target hour`
(each falls back) or `one row per key` (the update fails). Find which:

    python scripts/sql.py "SELECT rule_name, table_name, rows_checked, rows_failed, action_taken FROM grid_dev.ops.dq_result WHERE rows_failed > 0 ORDER BY run_id DESC LIMIT 20"

| Rule that failed | Meaning | Usual cause |
|---|---|---|
| `demand is recent enough` | the region's newest good demand hour is more than 6 hours older than the data cutoff (13:00 UTC the day before the forecast day) | EIA late or down for that region ([daily-run-failed](daily-run-failed.md)) |
| `weather covers every target hour` | weather is missing for some of the forecast day's hours, or not every weather point answered | an Open-Meteo call failed or came back short |
| `one row per key` | duplicates reached silver, so the update itself fails and there is no forecast at all | a parser or replay fault; see [quality-gate-blocked](quality-gate-blocked.md) |

## Fix

Fix the cause (usually: wait for the source, then run the daily workflow again, which replaces the fallback with a
model forecast because the forecast task merges by hour). A fallback needs no action if the source is plainly down:
it is the designed behaviour, and the alert is there so someone knows.

## Confirm

`ops.pipeline_run` shows the `forecast` step as `published` instead of `fallback`; after publishing, the snapshot's
forecast `method` is `model`. The `watchdog` run closes the issue.
