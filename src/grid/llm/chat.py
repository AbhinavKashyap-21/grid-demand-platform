"""One small interface to the language model: messages and tools in, tool calls or text out.

The planner knows nothing else about the model, so a different hosted model, or a small fine-tuned one, can
replace it by providing `complete`. The endpoint name comes from configuration.
"""

import json
import os
import subprocess
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

DEFAULT_ENDPOINT = "databricks-gpt-oss-120b"
RETRY_WAITS = (2, 6, 15)


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict | None  # None when the model wrote arguments that were not valid JSON


@dataclass
class ModelReply:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


class ChatModel(Protocol):
    name: str

    def complete(
        self, messages: list[dict], tools: list[dict], timeout: float | None = None
    ) -> ModelReply: ...


def cli_post(path: str, body: dict, timeout: float | None = None) -> dict:
    """POST through the logged-in Databricks CLI (development). The app uses `http_post` instead."""
    env = {
        k: v for k, v in os.environ.items() if k not in ("DATABRICKS_CLIENT_ID", "DATABRICKS_CLIENT_SECRET")
    }
    try:
        run = subprocess.run(
            ["databricks", "api", "post", path, "--json", json.dumps(body)],
            capture_output=True,
            encoding="utf-8",
            env=env,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as error:  # the child process is stopped by run()
        raise TimeoutError("The model did not answer in time.") from error
    if run.returncode:
        raise RuntimeError("model call failed")
    return json.loads(run.stdout)


_TOKENS: dict[str, tuple[str, float]] = {}


def _request(method: str, url: str, headers: dict, data: bytes | None, timeout: float | None) -> bytes:
    """One request with a time limit. Retrying is the caller's business, so that the limit holds overall."""
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout or 60) as response:
            return response.read()
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise TimeoutError("The model did not answer in time.") from error
        raise


def http_post(path: str, body: dict, timeout: float | None = None) -> dict:
    """POST with the LLM service identity: LLM_CLIENT_ID and LLM_CLIENT_SECRET against DATABRICKS_HOST."""
    from grid.extract.upload import access_token

    host = os.environ["DATABRICKS_HOST"].rstrip("/")
    client = os.environ["LLM_CLIENT_ID"]
    token, until = _TOKENS.get(client, ("", 0.0))
    if time.monotonic() >= until:  # an access token lasts an hour; ask for a new one every half hour
        token = access_token(
            host,
            client,
            os.environ["LLM_CLIENT_SECRET"],
            call=lambda method, url, headers, data=None: _request(method, url, headers, data, timeout),
        )
        _TOKENS[client] = (token, time.monotonic() + 1800)
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    return json.loads(_request("POST", host + path, headers, json.dumps(body).encode(), timeout))


def service_identity() -> bool:
    """Whether the LLM service identity is set up: the one credential a public host is given."""
    return all(os.environ.get(name) for name in ("LLM_CLIENT_ID", "LLM_CLIENT_SECRET", "DATABRICKS_HOST"))


def default_post() -> Callable[[str, dict], dict]:
    return http_post if service_identity() else cli_post


class DatabricksChat:
    """A chat endpoint on the workspace that speaks the OpenAI message format."""

    def __init__(
        self,
        endpoint: str | None = None,
        post: Callable[[str, dict], dict] | None = None,
        max_tokens: int = 900,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.name = endpoint or os.environ.get("GRID_LLM_ENDPOINT", DEFAULT_ENDPOINT)
        self.post = post or default_post()
        self.max_tokens, self.sleep = max_tokens, sleep

    def complete(self, messages: list[dict], tools: list[dict], timeout: float | None = None) -> ModelReply:
        """One model turn. With `timeout`, the whole turn, retries included, ends within that many seconds."""
        body = {"messages": messages, "max_tokens": self.max_tokens, "temperature": 0}
        if tools:
            body["tools"] = [{"type": "function", "function": t} for t in tools]
        deadline = None if timeout is None else time.monotonic() + timeout
        path = f"/serving-endpoints/{self.name}/invocations"
        for wait in (*RETRY_WAITS, None):
            left = None if deadline is None else deadline - time.monotonic()
            if left is not None and left <= 0.5:
                raise TimeoutError("The model did not answer in time.")
            try:
                data = self.post(path, body) if left is None else self.post(path, body, timeout=left)
                break
            except TimeoutError:
                raise  # the time is spent; trying again would only make the person wait longer
            except Exception:
                if wait is None or (left is not None and wait >= left):
                    raise
                self.sleep(wait)
        message = data["choices"][0]["message"]
        calls = []
        for c in message.get("tool_calls") or []:
            try:
                args = json.loads(c["function"].get("arguments") or "{}")
                args = args if isinstance(args, dict) else None
            except json.JSONDecodeError:
                args = None
            calls.append(ToolCall(c.get("id", f"call_{len(calls)}"), c["function"]["name"], args))
        usage = data.get("usage") or {}
        return ModelReply(
            text=_text(message.get("content")),
            tool_calls=calls,
            input_tokens=int(usage.get("prompt_tokens", 0)),
            output_tokens=int(usage.get("completion_tokens", 0)),
        )


def _text(content) -> str:
    """Text from a reply that is a string or a list of parts; reasoning parts are dropped."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        return "".join(
            p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text"
        ).strip()
    return ""
