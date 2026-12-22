"""Which chart, if any, goes with an answer. Pure data in, plain description out, so it can be tested.

The chat page turns the description into a Plotly figure in the dashboard's own look. Only results that came
from the tools are drawn, and a chart is drawn only when the data has an obvious shape.
"""

from grid.agent.tools import METRICS

PERIODS = ("year", "month", "day")


def chart_spec(results: list[dict]) -> dict | None:
    """A description of one chart for the newest tool result that suits one, or None."""
    for result in reversed(results):
        if result.get("error") or not result.get("rows"):
            continue
        spec = forecast_spec(result) if result.get("tool") == "get_forecast" else metric_spec(result)
        if spec:
            return spec
    return None


def forecast_spec(result: dict) -> dict | None:
    rows = result["rows"]
    if len(rows) < 2:
        return None
    region = result.get("args", {}).get("region")
    return {
        "kind": "band",
        "region": region,
        "title": f"Forecast for {result['args'].get('local_date')}",
        "x": [r["hour_local"] for r in rows],
        "p10": [r["p10_mwh"] for r in rows],
        "p50": [r["p50_mwh"] for r in rows],
        "p90": [r["p90_mwh"] for r in rows],
        "unit": "MWh",
        "x_label": "Hour of day, local time",
    }


def metric_spec(result: dict) -> dict | None:
    rows, columns = result["rows"], result.get("columns", [])
    units = result.get("units", {})
    values = [c for c in columns if c in units]
    groups = [c for c in columns if c not in units and c != "region_code"]
    if not values or not groups:
        return None
    if any(c.startswith("value_") for c in values):  # a comparison of two years: draw the change
        value = "change_pct"
    else:
        value = values[0]
    unit = units.get(value, "")
    label = METRICS.get(value, {}).get(
        "label", "Change between the years" if value == "change_pct" else value
    )
    if groups == ["region"] or groups in (["fuel"], ["source"]):
        if not 2 <= len(rows) <= 12:
            return None
        return {
            "kind": "bar",
            "title": label,
            "unit": unit,
            "x": [r[groups[0]] for r in rows],
            "y": [r[value] for r in rows],
            "by": groups[0],
        }
    if groups[-1] in PERIODS and len(groups) <= 2 and len({r[groups[-1]] for r in rows}) >= 2:
        series: dict[str, list] = {}
        for r in rows:
            series.setdefault(str(r[groups[0]]) if len(groups) == 2 else "", []).append(
                (r[groups[-1]], r[value])
            )
        if len(series) > 5:
            return None
        return {
            "kind": "line",
            "title": label,
            "unit": unit,
            "period": groups[-1],
            "series": {k: {"x": [p[0] for p in v], "y": [p[1] for p in v]} for k, v in series.items()},
            "by": groups[0] if len(groups) == 2 else None,
        }
    return None


def shown(value: float) -> str:
    """One decimal and thousands separators; a tiny negative reads 0.0, not -0.0."""
    text = f"{value:,.1f}"
    return "0.0" if text == "-0.0" else text


def describe(spec: dict) -> str:
    """The chart in words, for people who cannot see it."""
    unit = f" {spec['unit']}" if spec.get("unit") and spec["unit"] != "%" else spec.get("unit", "")
    if spec["kind"] == "bar":
        parts = [f"{x}: {shown(y)}{unit}" for x, y in zip(spec["x"], spec["y"], strict=True)]
        return f"Bar chart of {spec['title']} by {spec['by']}. " + "; ".join(parts) + "."
    if spec["kind"] == "line":
        parts = []
        for name, s in spec["series"].items():
            first, last = (s["x"][0], s["y"][0]), (s["x"][-1], s["y"][-1])
            label = f"{name}: " if name else ""
            parts.append(
                f"{label}{shown(first[1])}{unit} in {first[0]} to {shown(last[1])}{unit} in {last[0]}"
            )
        return f"Line chart of {spec['title']} by {spec['period']}. " + "; ".join(parts) + "."
    peak = max(range(len(spec["p50"])), key=spec["p50"].__getitem__)
    return (
        f"{spec['title']}. Hourly P50 forecast with its P10 to P90 band; the highest hour is "
        f"{spec['x'][peak]}:00 at {spec['p50'][peak]:,.0f} MWh."
    )
