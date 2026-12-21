# Phase 0 progress

## Setup

- [ ] EIA API key (eia.gov/opendata)
- [x] Databricks Free Edition account, CLI logged in; `bundle validate -t dev` passes
- [ ] GitHub repository, pushed
- [x] Terraform 1.17.3 and Databricks CLI 1.32.0 installed; Terraform validates
- [x] Create catalogs `grid_dev` and `grid_prod` in the Databricks UI
- [x] `terraform apply` in `infra/` (no drift afterwards)
- [x] `databricks bundle deploy -t dev`, then `databricks bundle run -t dev phase0_checks`

## Checks that could change the design

| Check | How | Answer |
|---|---|---|
| Can a service principal upload to the volume from outside? | `scripts/phase0/upload_check.py` | open |
| Can a new catalog be created? | `terraform apply` | Not through Terraform: "Metastore storage root URL does not exist" (Default Storage). Created `grid_dev` and `grid_prod` in the UI; Terraform uses them but does not manage them. |
| Is the planned model available and calling tools? | `phase0_checks` job | Yes: `databricks-gpt-oss-120b` called the tool 10/10 times from outside the workspace, and once from inside it. It was 2/5 until the tool described the region codes. |
| Can the workspace reach EIA directly? | `phase0_checks` job | Yes (HTTP 403 without a key, so the host answers). The GitHub extractor stays the plan. |
| Are 48-hour-old weather forecasts there for tomorrow? | `scripts/phase0/source_checks.py` | open |
| How late does demand arrive per region? | `scripts/phase0/source_checks.py`, on several days around 13:00 UTC | open |
| Does the EIA hour label mark the start or end of the hour? | Read the EIA-930 form instructions | open |

## Where this differs from the document so far

- Terraform is applied from your computer with local state. Applying from CI needs a remote state backend first.
- If `separate_catalogs=false`, also override the bundle variables `catalog` and `schema_prefix`.
- `sp-deploy` is created by hand, because Terraform cannot create the identity it runs as.
- No dependency lock file yet; CI pins the two tool versions.
