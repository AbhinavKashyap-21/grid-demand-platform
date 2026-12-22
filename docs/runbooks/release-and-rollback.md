# Release and rollback

The document: "Tag every production release. To roll back code, redeploy the previous tag. To roll back a model,
move the champion alias to the previous version. No deployment is needed. To roll back data, restore the gold table
to an earlier Delta version, then replay from bronze if needed. Make table changes in two steps: add the new column
and fill it, then remove the old one in a later release."

## What runs from where

| What | Runs from | Changed by |
|---|---|---|
| The public app | the host, from `main` | a push to `main`; the host redeploys by itself |
| Pipelines, jobs, schemas, grants | the Databricks workspace | `databricks bundle deploy`, or the `deploy-dev` workflow |
| The data the public demo shows | the `snapshot` release on GitHub | the `publish` job after each daily run |
| The model in use | the registry alias `champion` | the `train` job, or you, by hand |
| The assistant's recorded answers | `app/recorded.json` in Git | `scripts/record_examples.py` |

## Release

Before each release, in this order:

1. `ruff check .` and `pytest -q` pass, and CI is green on the pull request.
2. The rebuild test passes: [rebuild](rebuild.md).
3. The pull request is merged into `main`. That is the owner's call.
4. The host has redeployed. Check from outside: `python scripts/smoke.py <address>`, then open the address in a
   private window (no login) and look at the Overview, the Forecast, and the Ask page with an example.
5. Tag it, with the owner's go-ahead (a tag and a GitHub Release are public):

       git tag -a v0.1.0 -m "First public release"
       git push origin v0.1.0
       gh release create v0.1.0 --title "v0.1.0" --notes "What changed, in a few lines"

   The release called `snapshot` is not a version: it is the data, replaced every day, and its tag is only a
   name for it (GitHub makes the tag when the first snapshot is published). Version tags such as `v0.1.0` are
   separate and are the ones to roll back to.

## Roll back code

- **The public app.** Revert the change on `main` and push; the host redeploys. Never force-push `main`.

      git revert <bad-commit>
      git push origin main

- **Databricks.** Deploy the previous tag, then come back:

      git switch --detach v0.1.0
      databricks bundle validate -t dev
      databricks bundle deploy -t dev
      git switch main

  A later deploy from `main` puts the current code back.

## Roll back a model

No deployment is needed. Find the version before the bad one and move the alias:

    databricks model-versions list grid_dev.ml.demand_forecast
    databricks registered-models set-alias grid_dev.ml.demand_forecast champion <previous version number>

Tomorrow's forecast uses it. To use it now, run `databricks bundle run -t dev forecast`, then publish the snapshot
([snapshot-stale](snapshot-stale.md#publish-by-hand)).

## Roll back data

The tables are not all alike:

| Table | What it is | Rolling back |
|---|---|---|
| `gold.fact_forecast_hourly` | a Delta table the forecast job writes: the forecasts we issued, which nothing can recompute | restore an earlier version (below) |
| every other gold table, and silver | materialized views and tables the pipeline computes from bronze | recompute, do not restore |
| bronze and the landing files | the raw files | never edited; the extract can fetch them again from the sources |

Restore the forecast table (in the workspace SQL editor; it writes, so you run it):

    DESCRIBE HISTORY grid_dev.gold.fact_forecast_hourly;
    RESTORE TABLE grid_dev.gold.fact_forecast_hourly TO VERSION AS OF <n>;

Recompute everything else from bronze: "replay":

    databricks bundle run -t dev ingest --full-refresh-all

then run the `daily` job's gate and forecast again (or the `daily` workflow), and publish the snapshot. The
snapshot release keeps no history: publishing replaces it, so the previous day's files are gone once a new one
is out.

## Refresh the recorded answers

When the data has moved enough that an example's answer is stale, or an example question changes:

    python scripts/snapshot.py
    python scripts/record_examples.py

It asks the real assistant the five examples and writes `app/recorded.json` only if every one was checked and has
its data behind it. Read the diff, then commit and push it to `main`. `pytest -q` re-checks the saved answers against
their own data.

## Changing a table

In two releases. First add the new column and fill it. Remove the old one in a later release, after the app, the
snapshot script and the assistant's tools no longer read it. `scripts/snapshot.py` names its columns, and
`tests/test_public_app.py` checks that its tables match what the public app expects.

## Not done yet

- **No production target.** `-t prod` has not been deployed: the `grid_prod` schemas are not yet bound to the bundle
  (see [docs/foundations.md](../foundations.md)), and the document's manual approval before production is not built.
  Releases today are code on `main`, the dev workspace, the daily data and the public demo.
- **No tags yet.** The first tag waits for the first public release.
- **No smoke test after a deploy** in the `deploy-dev` workflow. `scripts/smoke.py` is run by hand.
