# The workspace is out of quota, or the model endpoint is down

**Alert:** none. The document has the quota "checked weekly by hand on Free Edition". A daily run that cannot start
a job or a warehouse shows up as [daily-run-failed](daily-run-failed.md) or [snapshot-stale](snapshot-stale.md).

**What people see:** the public demo keeps working from its last snapshot (the footer says how old). New data stops.
On the Ask page a live question gets a polite message, and the five examples fall back to their recorded answers.

## Check

1. Open the workspace and read the usage or quota message it shows. On Free Edition that is the only meter.
2. Is it one thing or everything? The daily job and the warehouse are compute, which the quota stops for the
   day. The model endpoint is a shared pay-per-token endpoint with its own limits, so it can fail while compute
   is fine, and the other way round.
3. Try the endpoint the way the app does, from a machine signed in to Databricks: ask a question on the Ask page. If
   it fails there as well, the endpoint is the problem, not the public host.

## Fix

The document: "Wait for the reset. Cut dev runs. The public demo is unaffected."

- **Wait for the reset.** Compute quota returns the next day.
- **Cut dev runs.** Do not start experiments, training or backfills while the quota is short. Dev runs are not
  started from 13:00 to 15:00 UTC in any case: they compete with the daily run.
- **Do not rerun the daily workflow in a loop.** Each try spends quota. Once the quota is back, run it once.
- **The model endpoint alone.** Wait, or point the app at another endpoint with `GRID_LLM_ENDPOINT`
  (`python -m grid.evals.run assistant --endpoint <name>` shows how a different model does on the evaluation set
  before you trust it). The public host needs no change while it serves recorded answers.

## Every week

Write down the remaining quota. If the project uses more than about half of it before the end of the week,
look at what ran. (There is no threshold in the document; this is a habit, not a rule.)

## Confirm

The next `daily` run is green and the next `watchdog` run is quiet.
