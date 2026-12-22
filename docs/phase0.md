# Phase 0 progress

## Setup

- [x] EIA API key, stored in `.env`
- [x] Databricks Free Edition account, CLI logged in; `bundle validate -t dev` passes
- [x] GitHub repository, pushed; CI passes
- [x] Terraform 1.17.3 and Databricks CLI 1.32.0 installed; Terraform validates
- [x] Create catalogs `grid_dev` and `grid_prod` in the Databricks UI
- [x] `terraform apply` in `infra/` (no drift afterwards)
- [x] `databricks bundle deploy -t dev`, then `databricks bundle run -t dev phase0_checks`

## Checks that could change the design

| Check | How | Answer |
|---|---|---|
| Can a service principal upload to the volume from outside? | `scripts/phase0/upload_check.py` | Yes, with `workspace_consume` on `sp-extract`; without an entitlement the upload returns 403. Secret lasts 90 days. |
| Can a new catalog be created? | `terraform apply` | Not through Terraform: "Metastore storage root URL does not exist" (Default Storage). Created `grid_dev` and `grid_prod` in the UI; Terraform uses them but does not manage them. |
| Is the planned model available and calling tools? | `phase0_checks` job | Yes: `databricks-gpt-oss-120b` called the tool 10/10 times from outside the workspace, and once from inside it. It was 2/5 until the tool described the region codes. |
| Can the workspace reach EIA directly? | `phase0_checks` job | The host answered HTTP 403 without a key; this does not show that a keyed request would succeed from Databricks. The GitHub extractor stays the plan. |
| Are 48-hour-old weather forecasts there for tomorrow? | `scripts/phase0/source_checks.py` | Yes: 24 of 24 hours for Dallas on 2026-12-22, checked 2026-12-21 06:31 UTC. |
| How late does demand arrive per region? | `scripts/phase0/source_checks.py`, on several days around 13:00 UTC | 1.5 h in all five regions at 2026-12-21 06:31 UTC (one reading, within the 6 h buffer). Repeat around 13:00 UTC. |
| Does the EIA hour label mark the start or end of the hour? | Read the EIA-930 form instructions | End of the hour (EIA-930 [about page](https://www.eia.gov/electricity/930-content/about.html)). So `ts_utc = period - 1 hour`, applied once in silver. The API docs do not restate this; we assume `period` follows it. |

## Where this differs from the document so far

- Terraform is applied from your computer with local state, and stays out of CI. HCP Terraform could not be set up, so schemas, the volume and their grants moved to the bundle (see [foundations.md](foundations.md)). Phase 0's test is read as: `bundle deploy` works from CI.
- If `separate_catalogs=false`, also override the bundle variables `catalog` and `schema_prefix`.
- `sp-deploy` is created by hand, because Terraform cannot create the identity it runs as.
- No dependency lock file yet; CI pins the two tool versions.
- The document says to send a plain custom client name to EIA. EIA's edge servers refused `grid-demand-platform` (HTTP 403), so keep the HTTP library's default.
- `sp-pipeline` has no workspace entitlement yet. It will likely need one before the prod target can run as it.
