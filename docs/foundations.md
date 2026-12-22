# Who owns what

Decision 12 (new, replaces the Terraform part of decision 10): **the bundle owns schemas, the landing volume
and their grants; Terraform keeps only what a bundle cannot make.**

| Owner | Resources | Applied |
|---|---|---|
| Terraform (`infra/`) | service principals `sp-extract` and `sp-pipeline`, the `grid` secret scope, catalog grants | by hand, from a laptop, local state |
| Bundle (`resources/foundations.yml`) | schemas `bronze`, `silver`, `gold`, `ml`, `ops`; volume `bronze.landing`; their grants | `databricks bundle deploy`, by hand or from CI |
| You, in the UI | catalogs `grid_dev` and `grid_prod`; `sp-deploy` and its secret | once |

**Why.** HCP Terraform (remote state) was the document's answer for applying from CI. Without it, applying
from CI would run against empty local state and try to recreate everything. Moving the frequently deployed
resources into the bundle means CI needs only `bundle deploy`. **Phase 0's test becomes:** "`bundle deploy`
works from CI, and all checks have answers". Terraform is still applied from a laptop and is not in CI.

**Cost.** Two things the document wanted are gone: Terraform in CI, and Terraform state with locking.

## How the move was made (21-22 Dec 2026)

Existing schemas cannot be created again (`SCHEMA_ALREADY_EXISTS`), so each was adopted:

    databricks bundle deployment bind bronze grid_dev.bronze -t dev     # likewise silver, gold, ml, ops
    databricks bundle deployment bind landing grid_dev.bronze.landing -t dev
    terraform state rm databricks_schema.layer databricks_volume.landing ...   # forgets, never deletes

Checked afterwards: the grants, the table counts per schema and the 349,348 demand rows were identical,
and `terraform plan` showed no changes.

## Still to do

- **grid_prod** schemas and volume are forgotten by Terraform but not yet bound. Before the first prod deploy,
  run the same `bind` commands with `-t prod` and ids `grid_prod.<schema>`. Until then they are unmanaged
  (nothing was deleted).
- The dev target no longer uses `mode: development` (it renamed schemas to `dev_<user>_*`). Its state stays in
  the deploying user's folder, so CI as `sp-deploy` needs access to
  `/Workspace/Users/<you>/.bundle/grid-demand-platform/dev`, or the state must move to a shared folder
  with `bundle deployment` re-bound.
- Create `sp-deploy` and put its secret in the GitHub `dev` environment, then run `deploy-dev` once.
