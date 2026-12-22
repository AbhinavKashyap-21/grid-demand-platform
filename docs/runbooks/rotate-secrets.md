# Rotate the secrets

The document: a stored secret "can last up to 365 days, but rotate it every 90". Put the next date in your calendar
when you create one.

**Nothing here is done by an assistant or a script.** Secrets are generated in the Databricks UI and set by you.
Never paste a secret into a chat, a file in this repository or a command line (a command line is saved in your shell
history). `gh secret set` asks for the value itself, as shown below.

## What there is

| Secret | Identity | Where it is set | Used by |
|---|---|---|---|
| `EIA_API_KEY` | an EIA account | GitHub environment `dev` | the daily extract |
| `EXTRACT_CLIENT_ID`, `EXTRACT_CLIENT_SECRET` | `sp-extract` | GitHub environment `dev` | the daily extract and the job start |
| `SNAPSHOT_CLIENT_ID`, `SNAPSHOT_CLIENT_SECRET` | `sp-snapshot` | GitHub environment `dev` | the `publish` job |
| `DATABRICKS_CLIENT_ID`, `DATABRICKS_CLIENT_SECRET` | `sp-deploy` | GitHub environment `dev` | `deploy-dev` |
| `DATABRICKS_HOST` | the workspace address (not secret) | GitHub environment `dev` | all of the above |
| `LLM_CLIENT_ID`, `LLM_CLIENT_SECRET`, `DATABRICKS_HOST` | `sp-llm` | the public host's secrets | the live assistant |
| `PUBLIC_APP_URL` | a repository variable, not secret | GitHub repository variables | the watchdog |

The watchdog holds none of them. It reads GitHub and the public release only.

## To rotate one

1. In the workspace: **Settings**, **Identity and access**, **Service principals**, open the identity, **Secrets**,
   **Generate secret** (the labels may differ a little). Copy the value once; it is not shown again. Keep the old
   secret until step 4.
2. Set the new value where it is used. For GitHub, in a terminal, and paste when asked:

       gh secret set SNAPSHOT_CLIENT_SECRET --env dev --repo AbhinavKashyap-21/grid-demand-platform

   The client ID does not change when the secret does. For the public host, edit its secrets and reboot the app.
3. Prove it works: run the workflow that uses it (`daily` for the extract and the publish job, `deploy-dev` for
   `sp-deploy`, or open the Ask page on the host for `sp-llm`).
4. Delete the old secret in the workspace, after step 3 passed.

## Making `sp-snapshot` and `sp-llm` the first time

[0002](../adr/0002-two-narrow-identities.md) says why there are two. The order matters because the bundle looks
the identity up by name:

1. `terraform apply` in `infra/` creates both (you run it; it creates identities).
2. Generate a secret for each as above. `terraform output` prints the two application IDs.
3. Give `sp-snapshot` **Can use** on the SQL warehouse (SQL warehouses, the warehouse, Permissions).
4. Give it its schema grants in the bundle: a `snapshot_sp_id` lookup variable in `databricks.yml`, and
   `USE_SCHEMA` and `SELECT` on `gold` and `silver` in `resources/foundations.yml`. Then
   `databricks bundle validate -t dev` and the `deploy-dev` workflow.
5. Set `SNAPSHOT_CLIENT_ID` and `SNAPSHOT_CLIENT_SECRET` in GitHub; set the three `LLM_` values on the host.
6. Run the `daily` workflow once and read the `publish` job.

## If a secret leaked

Treat it as rotated now: generate a new one, set it, delete the old one first if the identity can do harm
(`sp-deploy` can change the project's resources). Then read the workspace's audit and the GitHub run history for
anything you did not start. The identities were made narrow so that a leak costs a little:
`sp-extract` cannot read tables, `sp-snapshot` cannot write, `sp-llm` cannot read data.
