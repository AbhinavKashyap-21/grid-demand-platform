# Runbooks

What is watched, how an alert reaches you, and what to do about each one. The signals are the ones in section 12 of
the [architecture document](../../Grid_Demand_Platform_Architecture.pdf), plus the public snapshot and the public
address, which exist only because of the public demo.

## How you hear about a problem

`.github/workflows/watchdog.yml` runs at 15:05 UTC, five minutes after the deadline for tomorrow's forecast. It runs
in GitHub Actions because a stopped workspace cannot report its own failure. It looks at GitHub and the public
snapshot the way a stranger would, with no Databricks credential.

- **One issue per problem**, titled `Watchdog: ...`, labelled `watchdog`, linking to the page below. While the problem
  goes on the check adds a comment each day; when it passes the check closes the issue.
- **The email** is GitHub's own mail for new issues. It reaches you only if the repository is on your watch list: on
  the repository page, **Watch**, **Custom**, tick **Issues**.
- If the check itself breaks, or cannot open an issue, the run turns red and GitHub mails the failed run.
- Run it by hand any time: **Actions**, **watchdog**, **Run workflow**. Locally,
  `python scripts/watchdog.py --dry-run` prints what it would do and changes nothing.

## What is watched

| Signal | Alert when | Where it is read | Page |
|---|---|---|---|
| Extract finished | the daily workflow fails, or its extract and pipeline job has not succeeded by 14:15 UTC | GitHub Actions | [daily-run-failed](daily-run-failed.md) |
| Snapshot published | the publish job fails, the snapshot is over 26 hours old, or it cannot be downloaded and verified | the `publish` job, the release | [snapshot-stale](snapshot-stale.md) |
| Forecast published | no complete forecast for tomorrow in a region by 15:00 UTC | the published snapshot | [forecast-missing](forecast-missing.md) |
| Fallback used | any region's forecast for tomorrow is not from the model | the published snapshot | [fallback-used](fallback-used.md) |
| Data quality | rows in quarantine are over 1% of demand rows | the published snapshot | [quality-gate-blocked](quality-gate-blocked.md) |
| Model error | 14-day error over 1.5 times the backtest, or 30-day coverage outside 70% to 90% | the published snapshot | [model-error](model-error.md) |
| Public app | the address, with no login, fails its health check or front page | `PUBLIC_APP_URL` | [public-app-down](public-app-down.md) |
| Assistant quality | verifier mismatches over 5% of answers in a week | **by hand**: `scripts/log_report.py` | [assistant-answers-wrongly](assistant-answers-wrongly.md) |
| Quota | | **by hand**, weekly: the workspace usage page | [quota-or-model-down](quota-or-model-down.md) |

Two things the check does not do, and why:

- **It cannot see `ops.dq_result`.** That table is in the workspace, and the check holds no workspace credential.
  A blocking rule shows up as a fallback forecast, and the pages above say how to read the table.
- **It cannot see the assistant's log.** The log is on the host. `scripts/log_report.py` reads it where the app
  runs. Until the model-error numbers have 7 scored days the check says so in its log and judges nothing.

## The architecture document's runbook table

| Problem in the document | Page |
|---|---|
| EIA API down or throttled | [daily-run-failed](daily-run-failed.md#the-two-source-problems-in-the-documents-table) |
| Weather missing | [daily-run-failed](daily-run-failed.md#the-two-source-problems-in-the-documents-table), [fallback-used](fallback-used.md) |
| Quality gate blocked | [quality-gate-blocked](quality-gate-blocked.md) |
| Quota exhausted | [quota-or-model-down](quota-or-model-down.md) |
| Model error rising | [model-error](model-error.md) |
| Assistant answers wrongly | [assistant-answers-wrongly](assistant-answers-wrongly.md) |

The pages the project added to that table, because the public demo and the daily publishing needed them:
[snapshot-stale](snapshot-stale.md), [forecast-missing](forecast-missing.md), [public-app-down](public-app-down.md),
[rotate-secrets](rotate-secrets.md), [release-and-rollback](release-and-rollback.md) and [rebuild](rebuild.md).

## Every week, by hand

1. Open the Databricks workspace usage page and note how much of the quota is left ([quota-or-model-down](quota-or-model-down.md)).
2. Run `python scripts/log_report.py` where the app runs, and read the thumbs-down in `data/logs/feedback.jsonl`.
3. Look at the recorded examples. If the data has moved a lot, record them again ([release-and-rollback](release-and-rollback.md)).

## Every 90 days, and before a release

[rotate-secrets](rotate-secrets.md) and [release-and-rollback](release-and-rollback.md). The document's rebuild test
runs before each release: [rebuild](rebuild.md).

## The day, in UTC

| Time | Step | If it fails |
|---|---|---|
| 13:10 | `daily` starts: extract, upload, then the Databricks job (pipeline, gate, forecast) | [daily-run-failed](daily-run-failed.md) |
| after the job | `publish` rebuilds the snapshot and puts it on the release | [snapshot-stale](snapshot-stale.md) |
| 14:15 | the extract has to have finished | the same |
| 15:00 | tomorrow's forecast has to be out | [forecast-missing](forecast-missing.md) |
| 15:05 | `watchdog` looks at all of it | |

GitHub starts scheduled runs when it can, sometimes late, which is why there is about an hour of slack.
