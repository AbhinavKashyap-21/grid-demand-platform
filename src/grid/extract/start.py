"""Start the daily Databricks job as sp-extract and wait for it to finish.

    python -m grid.extract.start grid-daily

Exits with an error unless every task succeeded, so the GitHub workflow fails and sends its email.
"""

import json
import os
import sys
import time
import uuid

from grid.extract.__main__ import ROOT, load_env
from grid.extract.upload import _call, access_token

DONE = {"TERMINATED", "SKIPPED", "INTERNAL_ERROR"}


def run_job(name: str, host: str, client_id: str, secret: str, *, call=_call, sleep=time.sleep,
            wait_s: int = 3600) -> str:
    """Start the job whose name ends with `name`; return how its run ended."""
    host = host.rstrip("/")
    auth = {"Authorization": f"Bearer {access_token(host, client_id, secret, call=call)}"}

    def get(path: str) -> dict:
        return json.loads(call("GET", f"{host}{path}", auth))

    jobs = [j["job_id"] for j in get("/api/2.1/jobs/list?limit=100").get("jobs", [])
            if j["settings"]["name"].endswith(name)]
    if len(jobs) != 1:
        raise RuntimeError(f"expected one job named {name}, found {len(jobs)}")
    body = json.dumps({"job_id": jobs[0], "idempotency_token": uuid.uuid4().hex}).encode()
    run = json.loads(call("POST", f"{host}/api/2.1/jobs/run-now", auth, body))["run_id"]
    print(f"started {name}, run {run}", flush=True)
    for _ in range(wait_s // 30):
        state = get(f"/api/2.1/jobs/runs/get?run_id={run}")["state"]
        if state["life_cycle_state"] in DONE:
            return state.get("result_state", state["life_cycle_state"])
        sleep(30)
    return "TIMED_OUT"


def main() -> None:
    load_env(ROOT / ".env")
    outcome = run_job(sys.argv[1], os.environ["DATABRICKS_HOST"], os.environ["DATABRICKS_CLIENT_ID"],
                      os.environ["DATABRICKS_CLIENT_SECRET"])
    print("result:", outcome)
    sys.exit(0 if outcome == "SUCCESS" else 1)


if __name__ == "__main__":
    main()
