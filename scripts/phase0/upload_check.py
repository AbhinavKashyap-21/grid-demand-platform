"""Can a service principal upload to the landing volume from outside Databricks?

Set DATABRICKS_HOST, DATABRICKS_CLIENT_ID and DATABRICKS_CLIENT_SECRET for sp-extract.
Writes one tiny file and deletes it again.
"""

import base64
import json
import os
import sys
import urllib.parse
import urllib.request


def call(method: str, url: str, headers: dict, data: bytes | None = None) -> bytes:
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def main(volume_path: str) -> None:
    host = os.environ["DATABRICKS_HOST"].rstrip("/")
    pair = f"{os.environ['DATABRICKS_CLIENT_ID']}:{os.environ['DATABRICKS_CLIENT_SECRET']}"
    token = json.loads(
        call(
            "POST",
            f"{host}/oidc/v1/token",
            {"Authorization": f"Basic {base64.b64encode(pair.encode()).decode()}"},
            urllib.parse.urlencode({"grant_type": "client_credentials", "scope": "all-apis"}).encode(),
        )
    )["access_token"]
    url = f"{host}/api/2.0/fs/files{volume_path}/_phase0_upload_check.txt"
    auth = {"Authorization": f"Bearer {token}"}
    call("PUT", url, auth, b"ok")
    call("DELETE", url, auth)
    print("upload and delete succeeded")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/Volumes/grid_dev/bronze/landing")
