"""Upload landing files to a Unity Catalog volume as the sp-extract service principal."""

import base64
import json
import urllib.parse
import urllib.request
from pathlib import Path


def _call(method: str, url: str, headers: dict, data: bytes | None = None) -> bytes:
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def upload(root: Path, paths: list[str], volume: str, host: str, client_id: str, secret: str, *, call=_call):
    host = host.rstrip("/")
    basic = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
    body = urllib.parse.urlencode({"grant_type": "client_credentials", "scope": "all-apis"}).encode()
    reply = call("POST", f"{host}/oidc/v1/token", {"Authorization": f"Basic {basic}"}, body)
    auth = {"Authorization": f"Bearer {json.loads(reply)['access_token']}"}
    for path in paths:
        url = f"{host}/api/2.0/fs/files{volume}/{urllib.parse.quote(path)}?overwrite=true"
        call("PUT", url, auth, (root / path).read_bytes())
