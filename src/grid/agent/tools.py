"""The four tools the assistant may call. They are typed, read-only and validated.

Every argument is checked against a fixed list or a strict format before anything reaches the database, so
no text from a question can become SQL. Every result carries the SQL that ran, a query id and where the data
came from, so an answer can show its sources.
"""

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import yaml

from grid.agent.backend import QueryBackend

SPEC = yaml.safe_load(
    (Path(__file__).resolve().parents[1] / "metrics" / "metrics.yml").read_text(encoding="utf-8")
)
METRICS: dict = SPEC["metrics"]
REGIONS = {
    "ERCO": ("Texas (ERCOT)", "America/Chicago"),
    "CISO": ("California (CAISO)", "America/Los_Angeles"),
    "PJM": ("PJM", "America/New_York"),
    "MISO": ("MISO", "America/Chicago"),
    "NYIS": ("New York (NYISO)", "America/New_York"),
}
FUELS = ["BAT", "COL", "GEO", "NG", "NUC", "OIL", "OTH", "SUN", "UES", "WAT", "WND"]
SOURCES = ["operator", "naive_48h", "naive_168h", "model"]
FIRST_DAY = date(2018, 12, 31)
MAX_ROWS = 500
DEFAULT_ROWS = 100
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SOURCE_NOTE = {
    "demand": "gold.fact_demand_hourly (daily snapshot)",
    "generation": "gold.fact_generation_hourly (monthly snapshot)",
    "accuracy": "gold.fact_accuracy_daily (snapshot)",
    "forecast": "gold.fact_forecast_hourly (snapshot)",
}


class ToolError(ValueError):
    """A problem with the request that is safe to show the user as it is."""


@dataclass
class ToolResult:
    tool: str
    args: dict
    columns: list[str] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)
    units: dict = field(default_factory=dict)
    summary: dict = field(default_factory=dict)
    sql: str = ""
    query_id: str = ""
    snapshot: str = ""
    sources: list[str] = field(default_factory=list)
    truncated: bool = False
    note: str = ""

    def to_dict(self) -> dict:
        return {
            "tool": self.tool,
            "args": self.args,
            "columns": self.columns,
            "rows": self.rows,
            "units": self.units,
            "summary": self.summary,
            "sql": self.sql,
            "query_id": self.query_id,
            "snapshot": self.snapshot,
            "sources": self.sources,
            "truncated": self.truncated,
            "note": self.note,
        }


# ---- argument checks --------------------------------------------------


def _only(args: dict, allowed: set[str]) -> None:
    extra = sorted(set(args) - allowed)
    if extra:
        raise ToolError(f"Unknown argument: {', '.join(extra)}. Allowed: {', '.join(sorted(allowed))}.")


def _choice(value, allowed: list[str], name: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise ToolError(f"{name} must be one of: {', '.join(allowed)}.")
    return value


def _list(value, allowed: list[str], name: str, low: int = 0, high: int = 12) -> list[str]:
    if value is None:
        value = []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not low <= len(value) <= high:
        raise ToolError(f"{name} must be a list of {low} to {high} items.")
    out = [_choice(v, allowed, name) for v in value]
    if len(set(out)) != len(out):
        raise ToolError(f"{name} has a repeated item.")
    return out


def _date(value, name: str, low: date, high: date) -> date:
    if not isinstance(value, str) or not ISO_DATE.match(value):
        raise ToolError(f"{name} must be a date written YYYY-MM-DD.")
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise ToolError(f"{name} is not a real date.") from None
    if not low <= day <= high:
        raise ToolError(f"{name} must be between {low} and {high}.")
    return day


def _int(value, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ToolError(f"{name} must be a whole number from {low} to {high}.")
    return value


def _literal(value) -> str:
    if isinstance(value, date):
        return f"DATE '{value.isoformat()}'"
    if isinstance(value, int):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


def _render(sql: str, params: list) -> str:
    """The query with its values written in, for people to read. Every value was validated first."""
    parts = sql.split("?")
    return "".join(p + (_literal(params[i]) if i < len(params) else "") for i, p in enumerate(parts))


def _cell(value):
    if isinstance(value, float):
        return None if pd.isna(value) else round(float(value), 4)
    if isinstance(value, pd.Timestamp | datetime | date):
        return (
            value.isoformat()[:10]
            if not isinstance(value, pd.Timestamp) or value.hour == 0
            else value.isoformat()
        )
    if hasattr(value, "item"):
        return _cell(value.item())
    return value


# ---- tools --------------------------------------------------


class Toolbox:
    """The tools, bound to one backend and one fixed idea of today."""

    def __init__(self, backend: QueryBackend, today: date):
        self.backend, self.today = backend, today

    # query_metrics
    def query_metrics(self, args: dict) -> ToolResult:
        _only(
            args,
            {
                "metrics",
                "group_by",
                "regions",
                "fuels",
                "sources",
                "start",
                "end",
                "compare_years",
                "order_by",
                "descending",
                "limit",
            },
        )
        names = _list(args.get("metrics"), list(METRICS), "metrics", 1, 4)
        tables = {METRICS[m]["table"] for m in names}
        if len(tables) != 1:
            raise ToolError(
                "Ask for metrics from one table at a time: demand, generation or forecast accuracy."
            )
        table = tables.pop()
        info = SPEC["tables"][table]
        group_by = _list(args.get("group_by"), info["group_by"], "group_by", 0, 3)
        regions = _list(args.get("regions"), list(REGIONS), "regions", 0, 5)
        fuels = _list(args.get("fuels"), FUELS, "fuels", 0, 11)
        sources = _list(args.get("sources"), SOURCES, "sources", 0, 4)
        needs_fuels = [m for m in names if METRICS[m].get("needs_fuels")]
        if needs_fuels and (len(names) > 1 or not fuels):
            raise ToolError("fuel_share_pct needs fuels and cannot be combined with other metrics.")
        if fuels and table != "generation":
            raise ToolError("fuels only applies to generation metrics.")
        if fuels and any(m == "renewable_share_pct" for m in names):
            raise ToolError("renewable_share_pct already covers the renewable fuels; do not pass fuels.")
        if sources and table != "accuracy":
            raise ToolError("sources only applies to forecast_wape_pct.")
        high = self.today - timedelta(days=1)
        compare = args.get("compare_years")
        params: list = []
        date_col = info["date_column"]
        dims = {d: SPEC["dimensions"][d].format(date=date_col) for d in SPEC["dimensions"]}
        where = ["TRUE"]
        if regions:
            where.append(f"region_code IN ({', '.join('?' * len(regions))})")
            params += regions
        if fuels and not needs_fuels:
            where.append(f"fuel_code IN ({', '.join('?' * len(fuels))})")
            params += fuels
        if sources:
            where.append(f"source IN ({', '.join('?' * len(sources))})")
            params += sources
        expressions = []
        for m in names:
            expr = METRICS[m]["expr"]
            if "{fuels}" in expr:
                expr = expr.replace("{fuels}", ", ".join("?" * len(fuels)))
            expressions.append(expr)
        fuel_params = fuels if needs_fuels else []
        select_dims = ", ".join(f"{dims[g]} AS {g}" for g in group_by)
        group_sql = f" GROUP BY {', '.join(group_by)}" if group_by else ""
        limit = _int(args.get("limit", DEFAULT_ROWS), "limit", 1, MAX_ROWS)

        if compare is not None:
            if len(names) != 1 or "year" in group_by or args.get("start") or args.get("end"):
                raise ToolError("compare_years takes one metric, no year in group_by, and no start or end.")
            if not isinstance(compare, list) or len(compare) != 2:
                raise ToolError("compare_years must be two years, for example [2024, 2025].")
            y1, y2 = (_int(y, "compare_years", FIRST_DAY.year, high.year) for y in compare)
            where.append(f"year({date_col}) IN (?, ?)")
            params += [y1, y2]
            inner_dims = (select_dims + ", " if select_dims else "") + f"year({date_col}) AS yr"
            inner_group = f" GROUP BY {', '.join(group_by + ['yr'])}"
            dim_names = ", ".join(group_by)
            lead = dim_names + ", " if dim_names else ""
            outer_group = f" GROUP BY {dim_names}" if dim_names else ""
            sql = (
                f"WITH base AS (SELECT {inner_dims}, {expressions[0]} AS value FROM {table} "
                f"WHERE {' AND '.join(where)}{inner_group}) "
                f"SELECT {lead}v1 AS value_{y1}, v2 AS value_{y2}, v2 - v1 AS change_abs, "
                f"100 * (v2 / nullif(v1, 0) - 1) AS change_pct FROM (SELECT {lead}"
                f"max(value) FILTER (WHERE yr = ?) AS v1, max(value) FILTER (WHERE yr = ?) AS v2 "
                f"FROM base{outer_group})"
            )
            all_params = fuel_params + params + [y1, y2]
            value_cols = [f"value_{y1}", f"value_{y2}", "change_abs", "change_pct"]
            units = {
                f"value_{y1}": METRICS[names[0]]["unit"],
                f"value_{y2}": METRICS[names[0]]["unit"],
                "change_abs": METRICS[names[0]]["unit"],
                "change_pct": "%",
            }
        else:
            start = _date(args.get("start", FIRST_DAY.isoformat()), "start", FIRST_DAY, high)
            end = _date(args.get("end", high.isoformat()), "end", FIRST_DAY, high)
            if end < start:
                raise ToolError("end must not be before start.")
            if info.get("monthly") and (start.day != 1 or (end + timedelta(days=1)).day != 1):
                raise ToolError(
                    "Generation data is monthly: start must be a first of the month and end a month end."
                )
            where += [f"{date_col} >= ?", f"{date_col} <= ?"]
            params += [start, end]
            cols = ", ".join(f"{e} AS {m}" for e, m in zip(expressions, names, strict=True))
            sql = (
                f"SELECT {select_dims + ', ' if select_dims else ''}{cols} FROM {table} "
                f"WHERE {' AND '.join(where)}{group_sql}"
            )
            all_params = fuel_params + params
            value_cols = names
            units = {m: METRICS[m]["unit"] for m in names}

        allowed_order = group_by + value_cols
        order = args.get("order_by")
        if order is not None:
            order = _choice(order, allowed_order, "order_by")
            descending = args.get("descending", True)
            if not isinstance(descending, bool):
                raise ToolError("descending must be true or false.")
            sql += f" ORDER BY {order} {'DESC' if descending else 'ASC'}"
        elif group_by:
            sql += f" ORDER BY {', '.join(group_by)}"
        sql += f" LIMIT {limit + 1}"
        frame = self.backend.run(sql, all_params)
        truncated = len(frame) > limit
        frame = frame.head(limit)
        columns = list(frame.columns)
        rows = [
            {c: _cell(v) for c, v in zip(columns, record, strict=True)}
            for record in frame.itertuples(index=False)
        ]
        shown = _render(sql, all_params)
        return ToolResult(
            "query_metrics",
            args,
            columns,
            rows,
            units,
            {},
            shown,
            self._query_id(shown),
            self.backend.stamp.isoformat(),
            [SOURCE_NOTE[table]],
            truncated,
            "Dates are local calendar dates in each region's own time zone.",
        )

    # get_forecast
    def get_forecast(self, args: dict) -> ToolResult:
        _only(args, {"region", "local_date"})
        region = _choice(args.get("region"), list(REGIONS), "region")
        day = _date(
            args.get("local_date"),
            "local_date",
            self.today - timedelta(days=60),
            self.today + timedelta(days=2),
        )
        sql = (
            "SELECT ts_utc, issued_at, p10_mwh, p50_mwh, p90_mwh, method, model_version FROM forecast "
            "WHERE region_code = ? AND local_date = ? ORDER BY ts_utc"
        )
        frame = self.backend.run(sql, [region, day])
        shown = _render(sql, [region, day])
        base = dict(
            tool="get_forecast",
            args=args,
            sql=shown,
            query_id=self._query_id(shown),
            snapshot=self.backend.stamp.isoformat(),
            sources=[SOURCE_NOTE["forecast"]],
        )
        if frame.empty:
            return ToolResult(**base, note=f"No forecast is stored for {REGIONS[region][0]} on {day}.")
        zone = REGIONS[region][1]
        local = pd.to_datetime(frame["ts_utc"], utc=True).dt.tz_convert(zone)
        hourly = pd.DataFrame(
            {
                "hour_local": local.dt.hour,
                "p10_mwh": frame["p10_mwh"],
                "p50_mwh": frame["p50_mwh"],
                "p90_mwh": frame["p90_mwh"],
            }
        )
        top = hourly.loc[hourly["p50_mwh"].idxmax()]
        issued = pd.to_datetime(frame["issued_at"].iloc[0], utc=True)
        method = str(frame["method"].iloc[0])
        summary = {
            "peak_p50_mwh": round(float(top["p50_mwh"]), 1),
            "peak_p10_mwh": round(float(top["p10_mwh"]), 1),
            "peak_p90_mwh": round(float(top["p90_mwh"]), 1),
            "peak_hour_local": int(top["hour_local"]),
            "average_p50_mwh": round(float(hourly["p50_mwh"].mean()), 1),
            "issued_at_utc": issued.isoformat(),
            "issued_at_local": issued.tz_convert(zone).isoformat(),
            "time_zone": zone,
            "fallback": method != "model",
            "method": method,
            "model_version": str(frame["model_version"].iloc[0]),
        }
        rows = [{c: _cell(v) for c, v in r.items()} for r in hourly.round(1).to_dict("records")]
        return ToolResult(
            **base,
            columns=list(hourly.columns),
            rows=rows,
            units={"p10_mwh": "MWh", "p50_mwh": "MWh", "p90_mwh": "MWh", "hour_local": "hour"},
            summary=summary,
            note="P10 to P90 is the 80% range. hour_local is the hour that starts.",
        )

    # explain_forecast
    def explain_forecast(self, args: dict) -> ToolResult:
        _only(args, {"region", "local_date"})
        region = _choice(args.get("region"), list(REGIONS), "region")
        _date(
            args.get("local_date"),
            "local_date",
            self.today - timedelta(days=60),
            self.today + timedelta(days=2),
        )
        return ToolResult(
            "explain_forecast",
            {"region": region, "local_date": args["local_date"]},
            note="Driver effects are not available yet: the table that stores why the model forecast "
            "what it did has not been built. Say so; do not guess at drivers.",
        )

    # get_definition
    def get_definition(self, args: dict) -> ToolResult:
        _only(args, {"term"})
        terms = list(METRICS) + list(SPEC["glossary"])
        term = _choice(args.get("term"), terms, "term")
        if term in METRICS:
            m = METRICS[term]
            row = {
                "term": term,
                "label": m["label"],
                "definition": m["definition"],
                "unit": m["unit"],
                "source": SOURCE_NOTE[m["table"]],
            }
        else:
            row = {
                "term": term,
                "label": term,
                "definition": SPEC["glossary"][term],
                "unit": "",
                "source": "metrics.yml",
            }
        return ToolResult(
            "get_definition",
            {"term": term},
            list(row),
            [row],
            sources=["metrics.yml"],
            snapshot=self.backend.stamp.isoformat(),
        )

    def _query_id(self, sql: str) -> str:
        return "q_" + hashlib.sha1(f"{sql}|{self.backend.stamp.isoformat()}".encode()).hexdigest()[:10]

    def call(self, name: str, args: dict) -> dict:
        """Run one tool. A bad request becomes an error message, never an exception or a stack trace."""
        tool = {
            "query_metrics": self.query_metrics,
            "get_forecast": self.get_forecast,
            "explain_forecast": self.explain_forecast,
            "get_definition": self.get_definition,
        }.get(name)
        if tool is None:
            return {"tool": name, "error": "That tool does not exist."}
        if not isinstance(args, dict):
            return {"tool": name, "error": "Arguments must be an object."}
        try:
            return tool(args).to_dict()
        except ToolError as error:
            return {"tool": name, "error": str(error)}
        except Exception:  # never show the user a raw database error
            return {"tool": name, "error": "The data could not be read. Please try again."}


def tool_specs() -> list[dict]:
    """What the model is told about each tool: name, purpose and the allowed values of each argument."""
    region = {"type": "string", "enum": list(REGIONS)}
    day = {"type": "string", "description": "A local date, YYYY-MM-DD"}
    return [
        {
            "name": "query_metrics",
            "description": "History, rankings and growth. Use compare_years=[first, second] for growth"
            "between two "
         "years (it returns both values, change_abs and change_pct per group). Use group_by region with "
         "order_by for rankings, and group_by year for a trend. Metrics: "
            + "; ".join(f"{k} ({v['unit']})" for k, v in METRICS.items()),
            "parameters": {
                "type": "object",
                "properties": {
                    "metrics": {
                        "type": "array",
                        "items": {"type": "string", "enum": list(METRICS)},
                        "minItems": 1,
                        "maxItems": 4,
                    },
                    "group_by": {
                        "type": "array",
                        "items": {
                            "type": "string",
                            "enum": ["region", "year", "month", "day", "fuel", "source"],
                        },
                    },
                    "regions": {"type": "array", "items": region},
                    "fuels": {"type": "array", "items": {"type": "string", "enum": FUELS}},
                    "sources": {"type": "array", "items": {"type": "string", "enum": SOURCES}},
                    "start": day,
                    "end": day,
                    "compare_years": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "minItems": 2,
                        "maxItems": 2,
                    },
                    "order_by": {"type": "string"},
                    "descending": {"type": "boolean"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": MAX_ROWS},
                },
                "required": ["metrics"],
            },
        },
        {
            "name": "get_forecast",
            "description": "Next-day forecast for one region and local date: hourly P10, P50 and P90, plus a "
            "summary "
         "with the peak P50 and its P10 and P90, the peak hour, the average of the hourly P50 values, the "
         "time "
         "it was issued, and whether it is a fallback. Use it for any question about expected demand.",
            "parameters": {
                "type": "object",
                "properties": {"region": region, "local_date": day},
                "required": ["region", "local_date"],
            },
        },
        {
            "name": "explain_forecast",
            "description": "What moved the forecast for one region and date, in MWh per driver.",
            "parameters": {
                "type": "object",
                "properties": {"region": region, "local_date": day},
                "required": ["region", "local_date"],
            },
        },
        {
            "name": "get_definition",
            "description": "The approved definition, unit and source of a term.",
            "parameters": {
                "type": "object",
                "properties": {"term": {"type": "string", "enum": list(METRICS) + list(SPEC["glossary"])}},
                "required": ["term"],
            },
        },
    ]
