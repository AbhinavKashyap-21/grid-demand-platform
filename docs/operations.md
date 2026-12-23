# Public demo and operations

**Status:** the daily run (extract, ingest, quality gate, forecast), the model, the dashboard and the assistant
work in dev. The daily schedule is new, so the quality gate has not yet passed seven days in a row. The public demo,
its daily snapshot, the 15:05 UTC check and the runbooks are built and tested. The first snapshot was published on
22 Dec 2026, and the demo is public. Until its own identity exists, the snapshot is refreshed by hand.
[What is left](#where-phase-6-stands) is a short list of steps that are yours to take. See [phase 0 progress](phase0.md).

The public demo is the same app on a free host. It reads a snapshot of the gold tables that the daily run publishes
as a GitHub release, and has no warehouse, no workspace login and no data of its own, so there is nothing on it to
reach. The setup guide is [docs/public-demo.md](public-demo.md); the reasons are in
[ADR 0001](adr/0001-public-demo-on-a-published-snapshot.md).

| Part | What it does |
|---|---|
| Snapshot: `scripts/snapshot.py`, `scripts/publish_snapshot.py`, `src/grid/publish.py` | Seven Parquet files and a manifest with each file's size, rows and SHA-256, on the rolling `snapshot` release. The app downloads what changed, checks every file against the manifest, and keeps what it has if a download is wrong. |
| Daily publish: `daily.yml` | After the Databricks job, a `publish` job rebuilds the snapshot as `sp-snapshot` and puts it on the release. It skips itself, with a warning, until that identity exists. |
| Ask page on the host | Five answers recorded from the real assistant (`app/recorded.json`), each saying when it was made. Live questions only with the model identity, capped at 10 a minute and 200 a day for one visitor and 1,000 a day for everyone, and the count survives a restart. |
| Watchdog: `watchdog.yml`, `src/grid/ops/` | At 15:05 UTC, from GitHub Actions with no Databricks credential: the run finished by 14:15, tomorrow's forecast is out in every region, no fallback was used, quarantine is under 1%, the snapshot is under 26 hours old, error and range are inside the document's triggers, and the public app answers with no login. Each problem is one GitHub issue, commented on while it lasts and closed when it passes. |
| Runbooks: [docs/runbooks/](runbooks/README.md) | What to do for every alert, the weekly and 90-day jobs, release and rollback, and the rebuild test. |
| Decisions: [docs/adr/](adr/README.md) | Where this project differs from the document, and why. |
| Walkthrough: [docs/walkthrough.md](walkthrough.md) | The script for a three-minute recording. |

## Where Phase 6 stands

The document's test for this phase is "rebuild test passes and the public link works logged out".

| | State |
|---|---|
| Public link, logged out | **Shown on 23 Dec 2026.** A new browser with no login opened [grid-demand.streamlit.app](https://grid-demand.streamlit.app), saw the Overview and the Forecast page, and got a recorded answer on the Ask page. The first snapshot is on the `snapshot` release and downloads with no login: the app's own downloader fetched and checked all seven files from it. On a clean clone with no data folder the app started from that release, showed the Overview and the Ask examples, and `scripts/smoke.py` passed against it. |
| Rebuild test | **Part run.** The clean-clone tests, `bundle validate`, `bundle plan` and `terraform plan` ran; the full rebuild did not, because it deploys to `grid_prod` or deletes dev. [runbooks/rebuild.md](runbooks/rebuild.md) |
| Alerts | Built and rehearsed with `--dry-run` against the real GitHub Actions history. Not yet run by the schedule. |
| Recorded walkthrough | The script is written. The video is yours to record. |

Your steps, in order, are in [docs/public-demo.md](public-demo.md): the app on the host and
`PUBLIC_APP_URL` are done; what is left is to apply `sp-snapshot` and `sp-llm` with
Terraform, set their secrets, and record the walkthrough.
Until `sp-snapshot` exists the snapshot is refreshed by hand (`python scripts/snapshot.py`, then
`python scripts/publish_snapshot.py`), and the demo shows older data each day.

## What is not built

- **Weekly retraining** (`train` is run by hand), **the input-drift report**, and **the challenger-against-champion
  gate**: a retrain promotes any model that beats the naive baseline, not only one that beats the current model.
- **Automatic alerts for the assistant and the quota.** The log and the usage page are on machines the outside check
  cannot read, so both are weekly by hand: `scripts/log_report.py` and the workspace usage page.
- **A production target.** `-t prod` is validated and planned but not deployed; the `grid_prod` schemas are not yet
  bound, and there is no approval step or smoke test after a deploy.
- **A limit of one endpoint for the model identity.** `sp-llm` has no access to data, but Free Edition does not let
  this project narrow it to one endpoint ([ADR 0002](adr/0002-two-narrow-identities.md)).
- **A lasting count of the day's questions on a host that rebuilds its disk.** A redeploy can reset it
  ([ADR 0003](adr/0003-recorded-answers-and-the-daily-cap.md)).
