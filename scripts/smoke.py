"""Open the public address the way a stranger would, with no login and no cookies, and say whether it works.

    python scripts/smoke.py https://your-app.example.app

It asks for the app's health check and its front page, and fails if either does not answer, or if the address
sends the visitor to another host (a sign-in page is the usual reason). It cannot see inside the page, which
Streamlit draws with JavaScript, so open the address in a private window as well: docs/runbooks/rebuild.md.
Exit 0 when everything passed.
"""

import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from grid.ops import watchdog  # noqa: E402

# Streamlit Community Cloud sends a visitor round a cookie hand-shake first.
# A browser keeps the cookie, so this does too.
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())


def get(url: str) -> tuple[int, str, str]:
    """Status, the start of the body and the address that finally answered, after any redirects."""
    request = urllib.request.Request(url, headers={"User-Agent": "grid-demand-smoke"})
    try:
        with OPENER.open(request, timeout=30) as reply:
            return reply.status, reply.read(4096).decode("utf-8", "replace"), reply.geturl()
    except urllib.error.HTTPError as error:
        return error.code, "", error.geturl()


def check(url: str, fetch=get) -> list[str]:
    """What is wrong, one line each; an empty list means it works."""
    problems = [finding.detail for finding in watchdog.check_app(url, lambda u: fetch(u)[:2])]
    try:
        final = fetch(url.rstrip("/") + "/")[2]
    except Exception:  # already reported above
        return problems
    if urlparse(final).netloc != urlparse(url).netloc:
        problems.append(f"{url} sent the visitor to {final}: it is not open to everyone")
    return problems


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].startswith(("https://", "http://")):
        print(__doc__.strip().splitlines()[0], file=sys.stderr)
        print("usage: python scripts/smoke.py https://your-app.example.app", file=sys.stderr)
        return 2
    problems = check(sys.argv[1])
    for line in problems:
        print(f"FAIL {line}")
    if not problems:
        print(f"PASS {sys.argv[1]} answers a stranger: health ok, front page 200, no sign-in in the way")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
