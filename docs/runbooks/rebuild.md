# The rebuild test

The document's test: **"Delete dev and rebuild from Git and landing files"**, before each release, to show that
"silver and gold can be rebuilt from bronze alone".

Two versions follow. The first changes nothing and runs before every release. The second is the full test and
needs a decision, because on one workspace it either spends an empty catalog or deletes dev.

## 1. The checks that change nothing

Run them from a clean clone, so that nothing depends on a file only your machine has:

    git clone https://github.com/AbhinavKashyap-21/grid-demand-platform.git rebuild-check
    cd rebuild-check
    ruff check .
    pytest -q

Then, from the same clone, against the workspace (these only read):

    databricks bundle validate -t dev
    databricks bundle validate -t prod
    databricks bundle plan -t dev
    databricks bundle plan -t prod
    terraform -chdir=infra plan -input=false

| Check | Passing looks like |
|---|---|
| `bundle validate`, both targets | no error. Warnings about `/Workspace/Shared` for prod are known, see below |
| `bundle plan -t dev` | only the git SHA in the job parameters changes. No resource added or removed, no permission change |
| `bundle plan -t prod` | creates every resource and changes and deletes nothing, because nothing is deployed there |
| `terraform plan` | no changes once `sp-snapshot` and `sp-llm` have been applied |

And the public host, as a stranger:

    python scripts/smoke.py https://your-app.example.app

then open the address in a private window with no login. This is the document's last test for Phase 6: **the public
link works logged out.**

## 2. The full rebuild

What it proves: a new environment can be made from the code in Git and the raw files alone, and comes out the same.

**Do it in an empty catalog, `grid_prod`, not by deleting dev.** Deleting dev also deletes what a rebuild cannot
make again: the forecasts that were issued (`gold.fact_forecast_hourly`), the accuracy scored from them, the
registered model versions and `ops.pipeline_run`. That history is the project's record of how the model did.
Rebuilding next to dev proves the same thing and keeps all of it.

1. **Bind** the `grid_prod` schemas and the landing volume to the bundle once, as [docs/foundations.md](../foundations.md)
   describes (`databricks bundle deployment bind ... -t prod`).
2. **Deploy**: `databricks bundle deploy -t prod`. Settle the two warnings first: give `sp-pipeline` Can read on
   `/Workspace/Shared/.bundle/grid-demand-platform/prod/files`, and decide whether that folder should be
   readable and writable by everyone (it is, by default) or moved under a restricted folder.
3. **Landing files**: copy the raw files over (`databricks fs cp -r dbfs:/Volumes/grid_dev/bronze/landing
   dbfs:/Volumes/grid_prod/bronze/landing`), or fetch them again from the sources with
   `python -m grid.extract --start <first day> --upload /Volumes/grid_prod/bronze/landing`.
4. **Rebuild**: `databricks bundle run -t prod ingest --full-refresh-all`, then `train`, then the `daily` job.
5. **Compare** the two with the script, up to a day that both environments have all of:

       python scripts/rebuild_check.py --old grid_dev --new grid_prod --before <yesterday>

   For demand, generation and weather, it compares for each region the number of hours, the totals and the first and
   last hour, and prints `rebuild matches the original`, or one line for each difference. It exits 0 only when
   everything is equal. Forecast and accuracy rows are left out on purpose, because a rebuild cannot recreate them.

The rebuild passes when step 5 says the tables match and the `daily` job runs green in `grid_prod`: ingest, gate and
forecast, with the gate's results in `grid_prod.ops.dq_result`.

### Deleting dev instead

Only if the history above can go (for example, nothing has been scored yet). Drop `silver`, `gold`, `ml` and `ops`
in `grid_dev`, keep the landing volume, `databricks bundle deploy -t dev`, then steps 4 and 5 against `grid_dev`. Take a
copy of `fact_forecast_hourly` first (`CREATE TABLE ... DEEP CLONE`) if you want to put it back.

## Known before a first prod deploy

- `bundle validate -t prod` warns that `sp-pipeline` may not be able to read `/Workspace/Shared`, and that everyone
  in the workspace can write to the bundle folder. Both are in step 2.
- `grid_prod` is empty and unbound. The first deploy will fail with `SCHEMA_ALREADY_EXISTS` until step 1 is done.
- A model has to be trained in `grid_prod` before its first `forecast`.

## Record of runs

| Date | Which | Result |
|---|---|---|
| 2026-12-22 | the checks that change nothing, part 1: `bundle validate` both targets, `bundle plan` both targets, `terraform plan`, a clean-host start of the public app from a local copy of the release | passed; findings below |
| 2026-12-22 | first public snapshot published; read back with no login by the app's own downloader (all 7 files verified), the app started from a clean clone with no data folder, `scripts/smoke.py` and a dry run of the 15:05 check against the real release | passed; the check raised nothing |
| 2026-12-22 | the full rebuild, part 2 | **not run**: it needs a go-ahead (it creates a prod deployment) |

Findings from the first run, all fixed or listed above:

- `bundle plan -t dev` showed that a deploy from a laptop would remove `sp-deploy` from the daily job's permissions,
  and a later deploy from CI would then be refused. The job now names both identities in `resources/daily.job.yml`.
- `terraform plan` wants four resources: `sp-snapshot`, `sp-llm` and their catalog grants. Not applied yet.
