# Databricks notebook source
# Phase 0 checks that must run inside the workspace. Read only.
import requests
from databricks.sdk import WorkspaceClient

MODEL = "databricks-gpt-oss-120b"
results = {}

# 1. Can the workspace reach EIA directly? Any HTTP reply, even 403, means yes.
try:
    status = requests.get("https://api.eia.gov/v2/", timeout=15).status_code
    results["eia_reachable"] = f"yes (HTTP {status})"
except requests.RequestException as exc:
    results["eia_reachable"] = f"no ({type(exc).__name__})"

# 2. Is the planned model available, and does it call a tool?
tool = {
    "type": "function",
    "function": {
        "name": "get_forecast",
        "description": "Electricity demand forecast for a US grid region. ERCO is Texas, CISO is California.",
        "parameters": {
            "type": "object",
            "properties": {"region": {"type": "string", "enum": ["ERCO", "CISO"]}},
            "required": ["region"],
        },
    },
}
try:
    reply = WorkspaceClient().api_client.do(
        "POST",
        f"/serving-endpoints/{MODEL}/invocations",
        body={
            "messages": [{"role": "user", "content": "What is tomorrow's forecast for Texas?"}],
            "tools": [tool],
            "max_tokens": 500,
        },
    )
    calls = reply["choices"][0]["message"].get("tool_calls") or []
    results["model_tool_call"] = calls[0]["function"]["arguments"] if calls else "replied without a tool call"
except Exception as exc:  # report any failure as a check result
    results["model_tool_call"] = f"failed: {exc}"[:300]

for name, value in results.items():
    print(f"{name}: {value}")
