"""JSON over HTTP with retries. Errors never include the query string, which can hold an API key."""

import json
import random
import time
import urllib.error
import urllib.parse
import urllib.request

RETRY_WAITS = (2, 4, 8, 16, 32)


class FetchError(RuntimeError):
    pass


def get_json(url: str, params: list[tuple[str, str]], *, opener=urllib.request.urlopen, sleep=time.sleep):
    full = f"{url}?{urllib.parse.urlencode(params)}"
    for wait in (*RETRY_WAITS, None):
        try:
            # Standard client name on purpose: EIA's edge servers refused a custom one.
            with opener(full, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code != 429 and exc.code < 500:
                raise FetchError(f"{url} returned HTTP {exc.code}") from None
            problem = f"HTTP {exc.code}"
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            problem = type(exc).__name__
        if wait is None:
            raise FetchError(f"{url} failed after {len(RETRY_WAITS)} retries: {problem}")
        sleep(wait + random.random())
