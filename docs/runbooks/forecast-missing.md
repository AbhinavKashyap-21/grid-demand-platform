# Tomorrow's forecast is not out

**Alert:** `Watchdog: Tomorrow's forecast is not out`. It names the regions and how many of the day's hours exist.

**What people see:** the Overview and Forecast pages show no forecast for tomorrow in those regions, or the last day
they have. The assistant says there is no forecast for that day.

## Check

1. Was the daily run green? If not, start with [daily-run-failed](daily-run-failed.md): the forecast task never
   ran or failed.
2. If the run was green but the snapshot is old, the forecast may exist in the workspace and only the snapshot is
   missing: [snapshot-stale](snapshot-stale.md).
3. Ask the workspace what the run did:

       python scripts/sql.py "SELECT step, status, started_at, finished_at, rows_out FROM grid_dev.ops.pipeline_run ORDER BY finished_at DESC LIMIT 10"
       python scripts/sql.py "SELECT region_code, local_date, count(*) AS hours, max(issued_at) AS issued FROM grid_dev.gold.fact_forecast_hourly GROUP BY ALL ORDER BY local_date DESC, region_code LIMIT 12"

   A `forecast` step with `status = published` and 24 hours for tomorrow means the forecast is there. 23 or 25 hours
   is right on a clock-change day. `fallback` means the naive forecast was written: [fallback-used](fallback-used.md).

## Fix

- **No `forecast` row at all.** The task did not run. Start it: `databricks bundle run -t dev forecast`, then publish
  the snapshot ([snapshot-stale](snapshot-stale.md#publish-by-hand)).
- **The task ran and failed.** Open its run in the workspace. The usual causes are no registered `champion` model
  (run `databricks bundle run -t dev train`) or no weather for the target hours (the gate then writes the naive
  fallback instead).
- **Fewer hours than the day has.** The write was cut off. Run the forecast task again; it merges, so a second run
  does not duplicate rows.

## Confirm

The query above shows every region with its full day for tomorrow, then publish and wait for the next `watchdog` run,
or run it by hand.
