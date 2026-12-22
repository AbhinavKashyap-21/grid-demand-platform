# The public snapshot is stale, could not be published or could not be read

**Alert:** `Watchdog: The public snapshot is stale`, `... cannot be read` or `Publishing the snapshot failed`.

**What people see:** the public demo works but shows old data. The footer says it can be up to a day old, and the
data-as-of time on every page is the real age. The dashboard on your own machine is not affected.

## Check

1. Did the `publish` job run? Open the latest `daily` run.
   - **Skipped with a warning** that `SNAPSHOT_CLIENT_ID` or `SNAPSHOT_CLIENT_SECRET` is not set: the secrets do not
     exist yet. Do [the first publish](#publish-by-hand) now, then set them ([rotate-secrets](rotate-secrets.md)).
   - **Failed:** read the failing step.

| Failing step | Cause | Fix |
|---|---|---|
| `python scripts/snapshot.py`, 401 or 403 | the `sp-snapshot` secret is wrong or expired | [rotate-secrets](rotate-secrets.md) |
| `snapshot.py`, "can see no SQL warehouse" | `sp-snapshot` lacks Can use on the warehouse | in the workspace, SQL warehouses, the warehouse, Permissions, add `sp-snapshot` with Can use |
| `snapshot.py`, `PERMISSION_DENIED` or table not found | the schema grants for `sp-snapshot` are missing | add them to `resources/foundations.yml` and deploy ([0002](../adr/0002-two-narrow-identities.md)) |
| `snapshot.py`, "did not finish" | the warehouse could not start (quota) | [quota-or-model-down](quota-or-model-down.md) |
| `python scripts/publish_snapshot.py` | the token could not write the release | the job needs `contents: write`; check the workflow was not changed |

2. Is the release itself fine? From any machine, with no login:

       curl -sL https://github.com/AbhinavKashyap-21/grid-demand-platform/releases/download/snapshot/manifest.json

   It should print JSON with a recent `built_at`. A 404 means no release yet or a wrong tag.
3. **"cannot be read"** with a release present: a file does not match the manifest. This is a half-finished upload.
   The app ignores such a download and keeps its data; publish again.

## Publish by hand

From your machine, signed in to Databricks (`databricks auth login`) and GitHub (`gh auth login`):

    python scripts/snapshot.py
    python scripts/publish_snapshot.py --dry-run     # checks the folder and the manifest, uploads nothing
    python scripts/publish_snapshot.py

The first real publish creates the `snapshot` release, which makes the data public, so it needs the owner's go-ahead.
The public app picks the new files up within 10 minutes.

## Confirm

`curl` the manifest again: `built_at` is now. Open the public app: **Data as of** has moved. The next `watchdog` run
closes the issue.
