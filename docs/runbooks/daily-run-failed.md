# The daily run failed, finished late or did not start

**Alert:** `Watchdog: The daily run failed`, `... has not finished`, `... finished late` or `... did not start`.

**What people see:** the dashboard and the public demo keep yesterday's data and say how old it is. Nothing is lost:
the next run reads the last 14 days again and fills the gap.

## Check

1. Open the run linked in the issue, or list the latest:

       gh run list --workflow daily.yml --limit 5
       gh run view <run-id> --log-failed

2. Find the step that failed.

| Step | Likely cause | What the log shows |
|---|---|---|
| `python -m grid.extract` | EIA throttled or down, the key is wrong or expired, or Open-Meteo failed | `... failed after 5 retries: HTTP 429` (throttled) or `HTTP 5xx` (down), or `... returned HTTP 403` (the key) |
| `python -m grid.extract.start grid-daily` | the Databricks job ended badly: a task failed, or the workspace is stopped or out of quota | `started grid-daily, run <id>`, then `result: FAILED`, or `TIMED_OUT` if it took over an hour |
| the same step, before the job starts | `sp-extract`'s secret is expired or revoked, or the bundle is not deployed | an HTTP error from `/oidc/v1/token`, or `expected one job named grid-daily, found 0` |

3. If the Databricks job failed, open its run: use the run id from the log in the workspace (Jobs and pipelines,
   `grid-daily`, Runs), or `databricks jobs get-run <id>`. Read which task failed: `ingest`, `gate` or `forecast`.
   The gate and forecast tasks run even when ingest fails, so a failure there is a real fault, not a cascade.

## Fix

- **EIA or Open-Meteo down.** Wait and run it again. The 14-day window fills the gap.
- **Late start.** If GitHub never started the run, start it:

      gh workflow run daily.yml

  Do not start a dev run between 13:00 and 15:00 UTC for any other reason: it competes with the real one (the
  workflow's concurrency group allows one run at a time).
- **Expired or revoked secret.** [rotate-secrets](rotate-secrets.md).
- **Workspace stopped or out of quota.** [quota-or-model-down](quota-or-model-down.md).
- **A real failure in a task.** Fix the cause, then `databricks bundle run -t dev ingest` (and `forecast`) from your
  machine, or run the workflow again.

## The two source problems in the document's table

**EIA API down or throttled.** First checks: the status code in the extract's message, and the last successful run
(`gh run list --workflow daily.yml --status success --limit 1`). The extract already retries a 429 or a 5xx five
times, waiting 2 to 32 seconds, so a failure here means the source stayed down for about a minute. Fix: wait, then
run the workflow again. The 14-day window fills the gap, so a missed day costs nothing once the next run succeeds.
A 403 is the key: [rotate-secrets](rotate-secrets.md).

**Weather missing.** First checks: the Open-Meteo status code in the same message, and the line `weather: N files`
in the log, which counts one call for each point in `seeds/weather_points.csv`. Open-Meteo limits free use for each
day, so many reruns in one day can use it up. Fix: run it again later. If the weather for tomorrow is still missing
at forecast time, the gate has already written the naive fallback for those regions, so a forecast is published
anyway ([fallback-used](fallback-used.md)).

## Confirm

The `daily` run turns green, and the next `watchdog` run closes the issue. To see it sooner, run the `watchdog`
workflow by hand. If the run was late only, the issue stays open until the next on-time run.
