"""Paged downloads from the EIA-930 routes."""

import time
from collections.abc import Iterator

from grid.extract.http import FetchError, get_json

BASE = "https://api.eia.gov/v2/electricity/rto"
REGIONS = ("ERCO", "CISO", "PJM", "MISO", "NYIS")
PAGE = 5000
# dataset name -> (route, sort columns that make paging stable)
DATASETS = {
    "region_data": ("region-data", ("period", "respondent", "type")),
    "fuel_type_data": ("fuel-type-data", ("period", "respondent", "fueltype")),
}


def pages(dataset: str, start: str, end: str, api_key: str, *, fetch=get_json, pause=0.5) -> Iterator[dict]:
    """Yield each page's `response` object for whole UTC days start..end (YYYY-MM-DD).

    The rest of the reply is dropped because it echoes the request, including the API key.
    """
    route, sort = DATASETS[dataset]
    params = [("api_key", api_key), ("frequency", "hourly"), ("data[0]", "value")]
    params += [("facets[respondent][]", region) for region in REGIONS]
    params += [("start", f"{start}T00"), ("end", f"{end}T23"), ("length", str(PAGE))]
    for index, column in enumerate(sort):
        params += [(f"sort[{index}][column]", column), (f"sort[{index}][direction]", "asc")]
    offset = 0
    while True:
        response = fetch(f"{BASE}/{route}/data/", [*params, ("offset", str(offset))])["response"]
        total, rows = int(response["total"]), len(response["data"])
        if rows:
            yield response
        offset += rows
        if offset >= total:
            return
        if not rows:
            raise FetchError(f"{dataset}: got {offset} of {total} rows")
        time.sleep(pause)
