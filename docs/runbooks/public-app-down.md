# The public app does not answer

**Alert:** `Watchdog: The public app does not answer`. It runs only when the repository variable `PUBLIC_APP_URL` is
set. The check asks the address for its health page and its front page with no login, as a stranger would.

**What people see:** an error page from the host, a page asking them to wake the app, or a sign-in page.

## Check

1. From any machine:

       python scripts/smoke.py https://your-app.example.app

   It prints `PASS`, or one `FAIL` line for each thing wrong, such as a status code or "sent the visitor to ...".
2. Open the address in a private window. A sleeping Streamlit Community Cloud app shows a page with a button
   ("Yes, get this app back up!"). Apps there sleep after 12 hours without a visit, and anyone who can open the
   address can wake one.
3. Look at the host's own status page, then the app's logs on the host (on Community Cloud: **Manage app**, then the
   cloud logs).

| What you see | Likely cause | Fix |
|---|---|---|
| The sleeping page | nobody visited for 12 hours | click the button; see below if it happens daily |
| A sign-in page, or "sent the visitor to" | the app is set to private | in the host's sharing settings, make the app public |
| The host's error page, or a 5xx | the host is down, or the app crashed on start | read the logs; reboot the app from the host's menu |
| A traceback about a missing package | `app/requirements.txt` is missing something the code now imports | add it, push to `main`; the host redeploys |
| The app starts and says the data could not be loaded | the host could not download the snapshot, and has none | [snapshot-stale](snapshot-stale.md): check the release, then reboot the app |
| The address has changed | the app was deleted and made again | set `PUBLIC_APP_URL` to the new address (below) |

## A sleeping app, every day

The check's request may find the app asleep. If the alert comes day after day for that reason, the app is too quiet
for a free host, and the choices are: accept the alert, visit the address each day yourself, or move to a host that
does not sleep. Do not turn the alert off to make it quiet; a sleeping demo is what a visitor sees.

## Change the address

    gh variable set PUBLIC_APP_URL --body https://your-app.example.app --repo AbhinavKashyap-21/grid-demand-platform

## Confirm

`python scripts/smoke.py <address>` passes, and the next `watchdog` run closes the issue.
