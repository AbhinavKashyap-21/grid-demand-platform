# 0002. Two narrow identities: one builds the snapshot, one calls the model

Accepted, 2026-12-22. **Not applied yet:** `terraform apply` creates them, and the owner runs it.

## The document says

"Public demo abused: per-visitor and daily limits. No path to the warehouse. The LLM credential can call one
endpoint only." Keys live only in GitHub environment secrets and the Databricks secret scope.

## Decided

| Identity | Used by | May | May not |
|---|---|---|---|
| `sp-snapshot` | the `publish` job in `daily.yml` | run SQL on the warehouse; read the schemas `gold` and `silver` | write anything; read other schemas |
| `sp-llm` | the public host, as `LLM_CLIENT_ID`, `LLM_CLIENT_SECRET` and `DATABRICKS_HOST` | call model endpoints | read any table: it has no grant on any catalog |

`infra/main.tf` creates both and gives `sp-snapshot` `USE_CATALOG`. Its `USE_SCHEMA` and `SELECT` belong in the
bundle (`resources/foundations.yml`), because bundle grants replace whatever else is set on a schema. They are
added after the identity exists, so that `bundle deploy` does not fail looking for it
([rotate-secrets](../runbooks/rotate-secrets.md) has the order).

The owner generates each identity's OAuth secret in the Databricks UI and sets it in GitHub or on the host. No
tool used to build this ever sees a secret.

## Where this differs from the document

1. **"One endpoint only" is not enforced.** Pay-per-token model endpoints on Free Edition are open to the
   principals of the workspace by default, and narrowing one to a single identity was not tried. `sp-llm` should
   be assumed able to call any of them. It cannot read data, and the daily cap and the Free Edition quota bound
   what a leaked key could spend. Where a workspace allows it, give `sp-llm` Can query on the one endpoint and take
   it off the others.
2. **`sp-snapshot` reads all of `silver`, not only `silver.quarantine`.** The Data health page shows what was set
   aside, and that table is in `silver`. A bundle grant is for a whole schema. Silver holds typed EIA and weather
   rows, nothing secret. A table-level grant in a SQL step would narrow it.

## Costs

- Two more secrets to rotate every 90 days.
- The first run of `publish` is the test that `sp-snapshot` can see a warehouse. If it cannot, give it Can use on
  the warehouse in the UI ([snapshot-stale](../runbooks/snapshot-stale.md)).

## What would change it

Paid Databricks, where an endpoint can be restricted to one principal, or a `gold` table of
quarantine counts, which would let `sp-snapshot` drop `silver`.
