"""Upload landing files to a Unity Catalog volume as the sp-extract service principal."""

import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from grid.extract.http import RETRY_WAITS


def _call(method: str, url: str, headers: dict, data: bytes | None = None, *, sleep=time.sleep) -> bytes:
    """One request, retried after 429, server errors and dropped connections."""
    for wait in (*RETRY_WAITS, None):
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if wait is None or (exc.code != 429 and exc.code < 500):
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if wait is None:
                raise
        sleep(wait)


def access_token(host: str, client_id: str, secret: str, *, call=_call) -> str:
    basic = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
    body = urllib.parse.urlencode({"grant_type": "client_credentials", "scope": "all-apis"}).encode()
    reply = call("POST", f"{host.rstrip('/')}/oidc/v1/token", {"Authorization": f"Basic {basic}"}, body)
    return json.loads(reply)["access_token"]


def upload(root: Path, paths: list[str], volume: str, host: str, client_id: str, secret: str, *, call=_call):
    host = host.rstrip("/")
    auth = {"Authorization": f"Bearer {access_token(host, client_id, secret, call=call)}"}
    for path in paths:
        url = f"{host}/api/2.0/fs/files{volume}/{urllib.parse.quote(path)}?overwrite=true"
        call("PUT", url, auth, (root / path).read_bytes())
