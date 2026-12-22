"""Run SQL on the workspace warehouse through the logged-in Databricks CLI."""

import json
import subprocess
import time

import pandas as pd


def api(method: str, path: str, body: dict | None = None) -> dict:
    args = ["databricks", "api", method, path] + (["--json", json.dumps(body)] if body else [])
    return json.loads(subprocess.run(args, capture_output=True, check=True, encoding="utf-8").stdout)


WAIT_SECONDS = 300  # a stopped serverless warehouse can take a minute to start


def query(sql: str, sleep=time.sleep) -> pd.DataFrame:
    """Every row of `sql`, as text the way the API returns it."""
    warehouses = api("get", "/api/2.0/sql/warehouses").get("warehouses", [])
    if not warehouses:
        raise RuntimeError("this identity can see no SQL warehouse: it needs Can use on one")
    reply = api("post", "/api/2.0/sql/statements",
                {"warehouse_id": warehouses[0]["id"], "statement": sql, "wait_timeout": "50s"})
    waited = 0
    while reply["status"]["state"] in ("PENDING", "RUNNING") and waited < WAIT_SECONDS:
        sleep(5)
        waited += 5
        reply = api("get", f"/api/2.0/sql/statements/{reply['statement_id']}")
    if reply["status"]["state"] != "SUCCEEDED":
        raise RuntimeError(f"query did not finish: {reply['status']}")
    columns = [c["name"] for c in reply["manifest"]["schema"]["columns"]]
    chunk, rows = reply["result"], []
    while True:
        rows += chunk.get("data_array", [])
        if not (link := chunk.get("next_chunk_internal_link")):
            break
        chunk = api("get", link)
    if len(rows) != reply["manifest"]["total_row_count"]:
        raise RuntimeError("download is incomplete")
    return pd.DataFrame(rows, columns=columns)
