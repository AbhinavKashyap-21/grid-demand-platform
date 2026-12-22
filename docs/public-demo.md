# The public demo

The same Streamlit app as in development, on a free host, showing a snapshot of the gold tables that is rebuilt every
day. It has no warehouse, no Databricks login for visitors and no data folder of its own. Why it is built this way:
[ADR 0001](adr/0001-public-demo-on-a-published-snapshot.md).

    daily run -> publish job -> `snapshot` release on GitHub -> the app on the host downloads it, checks it, shows it
                                                             -> watchdog (GitHub Actions) reads the same release

## What a visitor gets

- **Overview, Forecast, History, Accuracy, Data health**: the same pages and the same numbers as development, up to a
  day old. The footer says it is a public demo with a snapshot, and every page shows when its data was built.
- **Ask**: the five example questions with answers recorded from the real assistant, each with a note saying when
  it was recorded. Typing a question works only while the host has the model identity and the day's questions are not
  used up; otherwise the box says live questions are off and offers the examples. At most 10 questions a minute and
  200 a day for one visitor, and 1,000 a day for everyone together.
- Questions are logged on the host without names or email addresses, and deleted after 90 days. The Ask page says so.
- Nothing on the host can reach the warehouse, and a question cannot change data: the tools only read.

## Setting it up: your steps

Each step says how to check it. Step 1, the one that makes data public, is done.

### 1. Publish the snapshot (done on 22 Dec 2026; by hand until step 4)

The first snapshot went out on 22 December 2026 at 17:35 UTC, with your go-ahead. Until step 4 is set up the demo
shows that day's data, and these commands, from your machine signed in to Databricks and GitHub, refresh it:

    python scripts/snapshot.py
    python scripts/publish_snapshot.py --dry-run
    python scripts/publish_snapshot.py

They put seven small Parquet files and a manifest on the release called `snapshot`. They hold EIA
demand and generation, Open-Meteo weather and this project's forecasts: nothing private. Check:

    curl -sL https://github.com/AbhinavKashyap-21/grid-demand-platform/releases/download/snapshot/manifest.json

### 2. Create the app on Streamlit Community Cloud

At share.streamlit.io, sign in with GitHub and create an app with:

| Field | Value |
|---|---|
| Repository | `AbhinavKashyap-21/grid-demand-platform` |
| Branch | `phase-6-release` until pull requests 5, 6 and 7 are merged into `main`, then `main` |
| Main file path | `app/streamlit_app.py` |
| Python version (Advanced settings) | 3.12 (it cannot be changed after deploying without deleting the app) |
| Secrets (Advanced settings) | `GRID_PUBLIC = "1"` |

`main` does not have the public mode yet (the snapshot download, the recorded answers), so an app deployed from it
would find no data. Either merge 5, 6 and 7 first and deploy from `main`, or deploy from `phase-6-release` now. The
docs do not say whether a deployed app's branch can be changed in place; if its settings (the app's menu on
share.streamlit.io, then Settings) do not offer it, delete the app and create it again from `main`.

Dependencies come from `app/requirements.txt`: Community Cloud looks in the folder of the main file first. If the
first build fails, its log names the package.

The app starts with no data folder and downloads the snapshot before it draws the first page, which takes a few
seconds. If it cannot, the page says "The data could not be loaded just now" and the host's log has the reason
([snapshot-stale](runbooks/snapshot-stale.md)). Check that it is public by opening the address in a private window with
no login: **a stranger sees the Overview.** Under the app's sharing settings it must be public, not "only specific
people".

Community Cloud puts an app to sleep after 12 hours without a visit; anyone who opens it can wake it with a button.
See [public-app-down](runbooks/public-app-down.md).

### 3. Tell the watchdog the address

    gh variable set PUBLIC_APP_URL --body https://your-app.streamlit.app --repo AbhinavKashyap-21/grid-demand-platform

The 15:05 UTC check then opens the address as a stranger would, every day. This is a variable, not a secret.

### 4. Let the daily run publish by itself

The `publish` job in `daily.yml` skips itself, with a warning, until it has an identity. Make one
([rotate-secrets](runbooks/rotate-secrets.md#making-sp-snapshot-and-sp-llm-the-first-time)): `terraform apply` creates
`sp-snapshot`, then you generate its secret, give it Can use on the SQL warehouse, add its schema grants in the bundle,
and set `SNAPSHOT_CLIENT_ID` and `SNAPSHOT_CLIENT_SECRET` in the GitHub environment `dev`. Until then, step 1's commands
do the same by hand.

### 5. Optional: switch on the live assistant

Without this the Ask page serves only the recorded answers, which is a complete and safe demo. For live questions,
create `sp-llm` in the same way, and add to the host's secrets:

    LLM_CLIENT_ID = "..."
    LLM_CLIENT_SECRET = "..."
    DATABRICKS_HOST = "https://..."

then reboot the app. It reaches the model only with all three; it never falls back to anyone's login. Check by
asking a question that is not an example. If it answers, the daily limit of 1,000 questions is what keeps it free
of cost, and the Free Edition quota is the stop behind that.

### 6. Check, and record

    python scripts/smoke.py https://your-app.streamlit.app

then follow [the walkthrough](walkthrough.md) and record it.

## Keeping it running

The pages in [runbooks/](runbooks/README.md) cover everything the 15:05 check can find, and what to do about it
weekly and every 90 days.
