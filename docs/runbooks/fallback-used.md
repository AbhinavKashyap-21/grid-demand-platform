# A fallback forecast was published

**Alert:** `Watchdog: A fallback forecast was published`. It names the regions and the method (`naive_48h` repeats the
same hour from two days earlier, one week earlier if that is missing).

**What people see:** a banner on the forecast saying it is the naive fallback, and the Data health page marks the
region. The forecast is still a real, labelled forecast, only a plainer one.

## Check

The fallback is written when a blocking rule fails: `demand is recent enough`, `weather covers every target hour`
(each falls back) or `one row per key` (the update fails). Find which:

    python scripts/sql.py "SELECT rule_name, table_name, rows_checked, rows_failed, action_taken FROM grid_dev.ops.dq_result WHERE rows_failed > 0 ORDER BY run_id DESC LIMIT 20"

| Rule that failed | Meaning | Usual cause |
|---|---|---|
| `demand is recent enough` | a region's newest demand is over 24 hours old | EIA late or down for that region ([daily-run-failed](daily-run-failed.md)) |
| `weather covers every target hour` | weather is missing for some target hours | Open-Meteo call failed or came back short |
| `one row per key` | duplicates reached silver | a parser or replay fault; see [quality-gate-blocked](quality-gate-blocked.md) |

## Fix

Fix the cause (usually: wait for the source, then run the daily workflow again, which replaces the fallback with a
model forecast because the forecast task merges by hour). A fallback needs no action if the source is plainly down:
it is the designed behaviour, and the alert is there so someone knows.

## Confirm

`ops.pipeline_run` shows the `forecast` step as `published` instead of `fallback`; after publishing, the snapshot's
forecast `method` is `model`. The `watchdog` run closes the issue.
