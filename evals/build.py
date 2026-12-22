"""Build the evaluation set: 100 questions whose expected answers are computed by SQL on the gold tables.

    python evals/build.py [--catalog grid_dev] [--check]

"Today" is fixed at AS_OF so the questions mean the same thing on every run (section 8 of the document).
The answers are frozen into evals/questions.json. `--check` re-runs every query and lists the answers that
moved, which happens when the source revises its numbers, never because the set changed.
The ten explanation questions wait for the driver table (fact_forecast_driver), which is not built yet.
"""

import argparse
import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

AS_OF = date(2026, 12, 22)  # "today" for every question
TOMORROW = AS_OF + timedelta(days=1)
OUT = ROOT / "evals" / "questions.json"

REGIONS = {
    "ERCO": "Texas (ERCOT)",
    "CISO": "California (CAISO)",
    "PJM": "PJM",
    "MISO": "MISO",
    "NYIS": "New York (NYISO)",
}
FUELS = {"NG": "natural gas", "COL": "coal", "NUC": "nuclear", "WND": "wind", "SUN": "solar", "WAT": "hydro"}
OK = "quality_flag = 'ok' AND demand_mwh IS NOT NULL"
PREFIX = {
    "lookup": "LKP",
    "comparison": "CMP",
    "trend": "TRD",
    "forecast": "FCT",
    "explanation": "EXP",
    "refuse": "REF",
}
MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]


def day_text(d: date) -> str:
    return f"{d.strftime('%A')} {d.day} {MONTHS[d.month - 1]} {d.year}"


def month_text(y: int, m: int) -> str:
    return f"{MONTHS[m - 1]} {y}"


def month_bounds(y: int, m: int) -> tuple[str, str]:
    end = date(y + (m == 12), m % 12 + 1, 1)
    return f"{y}-{m:02d}-01", end.isoformat()


def demand(where: str, select: str, group: str = "") -> str:
    return (f"SELECT {select} FROM {{c}}.gold.fact_demand_hourly WHERE {OK} AND {where} {group}").strip()


def generation(where: str, select: str, group: str = "") -> str:
    return f"SELECT {select} FROM {{c}}.gold.fact_generation_hourly g WHERE {where} {group}".strip()


# Each entry: (question text, answer type, SQL, unit). The SQL returns one row (value, range, hour) or one
# row per region (ranking), and is stored beside the answer so anyone can read how it was computed.
def lookups(rng: random.Random) -> list[dict]:
    items, codes = [], list(REGIONS)
    relative = [
        ("yesterday", 1),
        ("last Tuesday", (AS_OF.weekday() - 1) % 7 or 7),
        ("last Friday", (AS_OF.weekday() - 4) % 7 or 7),
        ("7 days ago", 7),
        ("last Sunday", (AS_OF.weekday() - 6) % 7 or 7),
    ]
    for code, (phrase, back) in zip(codes, relative, strict=False):
        d = AS_OF - timedelta(days=back)
        items.append(
            dict(
                question=f"What was peak demand in {REGIONS[code]} {phrase}?",
                type="value",
                unit="MWh",
                date=d.isoformat(),
                sql=demand(f"region_code = '{code}' AND local_date = DATE'{d}'", "max(demand_mwh) AS value"),
            )
        )
    for code in codes:
        d = date(2025, 3, 1) + timedelta(days=rng.randrange(0, 600))
        items.append(
            dict(
                question=f"What was the lowest hourly demand in {REGIONS[code]} on {day_text(d)}?",
                type="value",
                unit="MWh",
                sql=demand(f"region_code = '{code}' AND local_date = DATE'{d}'", "min(demand_mwh) AS value"),
            )
        )
    for code in codes:
        y, m = rng.choice([(2025, k) for k in range(1, 13)] + [(2026, k) for k in range(1, 12)])
        a, b = month_bounds(y, m)
        items.append(
            dict(
                question=f"What was the average hourly demand in {REGIONS[code]} in {month_text(y, m)}?",
                type="value",
                unit="MWh",
                sql=demand(
                    f"region_code = '{code}' AND local_date >= DATE'{a}' AND local_date < DATE'{b}'",
                    "avg(demand_mwh) AS value",
                ),
            )
        )
    for code in codes:
        y, m = rng.choice([(2025, k) for k in range(1, 13)] + [(2026, k) for k in range(1, 12)])
        a, b = month_bounds(y, m)
        items.append(
            dict(
                question=f"How much electricity did {REGIONS[code]} use in total in {month_text(y, m)}?",
                type="value",
                unit="MWh",
                sql=demand(
                    f"region_code = '{code}' AND local_date >= DATE'{a}' AND local_date < DATE'{b}'",
                    "sum(demand_mwh) AS value",
                ),
            )
        )
    for code in codes:
        items.append(
            dict(
                question=f"What was the highest hourly demand in {REGIONS[code]} during 2025?",
                type="value",
                unit="MWh",
                sql=demand(
                    f"region_code = '{code}' AND local_date >= DATE'2025-01-01' "
                    "AND local_date < DATE'2026-01-01'",
                    "max(demand_mwh) AS value",
                ),
            )
        )
    mains = {"ERCO": "WND", "CISO": "SUN", "MISO": "WND", "PJM": "NUC", "NYIS": "NG"}
    for code in codes:
        y, m = rng.choice([(2025, k) for k in range(1, 13)] + [(2026, k) for k in range(1, 12)])
        a, b = month_bounds(y, m)
        fuel = mains[code]
        items.append(
            dict(
                question=f"How much {FUELS[fuel]} generation did {REGIONS[code]} have in {month_text(y, m)}?",
                type="value",
                unit="MWh",
                sql=generation(
                    f"region_code = '{code}' AND fuel_code = '{fuel}' AND local_date >= DATE'{a}' "
                    f"AND local_date < DATE'{b}'",
                    "sum(generation_mwh) AS value",
                ),
            )
        )
    return items


def ranking(question: str, sql: str, unit: str, higher: bool = True) -> dict:
    return dict(question=question, type="ranking", unit=unit, higher_first=higher, sql=sql)


def per_region_year(select: str, y1: int, y2: int | None = None) -> str:
    return demand(
        f"local_date >= DATE'{y1}-01-01' AND local_date < DATE'{(y2 or y1) + 1}-01-01'",
        f"region_code, {select} AS value",
        "GROUP BY region_code",
    )


def growth(y1: int, y2: int) -> str:
    return (
        f"SELECT region_code, 100 * (sum(IF(year(local_date) = {y2}, demand_mwh, 0)) / "
        f"sum(IF(year(local_date) = {y1}, demand_mwh, 0)) - 1) AS value FROM {{c}}.gold.fact_demand_hourly "
        f"WHERE {OK} AND year(local_date) IN ({y1}, {y2}) GROUP BY region_code"
    )


def renewable_share(a: str, b: str) -> str:
    return (
        "SELECT g.region_code, 100 * sum(IF(f.is_renewable, g.generation_mwh, 0)) / sum(g.generation_mwh) "
        "AS value FROM {c}.gold.fact_generation_hourly g JOIN {c}.gold.dim_fuel f USING (fuel_code) "
        f"WHERE g.local_date >= DATE'{a}' AND g.local_date < DATE'{b}' GROUP BY g.region_code"
    )


def comparisons() -> list[dict]:
    out = []
    for y in (2023, 2024, 2025):
        out.append(
            ranking(
                f"Which region used the most electricity in {y}?",
                per_region_year("sum(demand_mwh)", y),
                "MWh",
            )
        )
    for y in (2023, 2024, 2025):
        out.append(
            ranking(
                f"Which region had the highest single-hour demand in {y}?",
                per_region_year("max(demand_mwh)", y),
                "MWh",
            )
        )
    for y1, y2 in ((2023, 2024), (2024, 2025), (2022, 2025)):
        out.append(
            ranking(f"Which region's electricity use grew the most from {y1} to {y2}?", growth(y1, y2), "%")
        )
    for a, b in (("ERCO", "MISO"), ("PJM", "CISO"), ("NYIS", "MISO")):
        out.append(
            ranking(
                f"Was average hourly demand higher in {REGIONS[a]} or {REGIONS[b]} in 2025?",
                demand(
                    f"local_date >= DATE'2025-01-01' AND local_date < DATE'2026-01-01' AND region_code IN "
                    f"('{a}', '{b}')",
                    "region_code, avg(demand_mwh) AS value",
                    "GROUP BY region_code",
                ),
                "MWh",
            )
        )
    for label, a, b in (
        ("2025", "2025-01-01", "2026-01-01"),
        ("2024", "2024-01-01", "2025-01-01"),
        ("November 2026", "2026-11-01", "2026-12-01"),
    ):
        out.append(
            ranking(
                f"Which region got the largest share of its electricity from renewable sources in {label}?",
                renewable_share(a, b),
                "%",
            )
        )
    for y, m in ((2025, 12), (2025, 7), (2026, 1)):
        a, b = month_bounds(y, m)
        out.append(
            ranking(
                f"Which region had the highest average hourly demand in {month_text(y, m)}?",
                demand(
                    f"local_date >= DATE'{a}' AND local_date < DATE'{b}'",
                    "region_code, avg(demand_mwh) AS value",
                    "GROUP BY region_code",
                ),
                "MWh",
            )
        )
    out.append(
        ranking(
            "Which region used the least electricity in 2025?",
            per_region_year("sum(demand_mwh)", 2025),
            "MWh",
            higher=False,
        )
    )
    out.append(
        ranking(
            "Which region's electricity use grew the least from 2024 to 2025?",
            growth(2024, 2025),
            "%",
            higher=False,
        )
    )
    return out


def trends() -> list[dict]:
    pairs = [
        ("CISO", "SUN"),
        ("CISO", "WND"),
        ("ERCO", "WND"),
        ("ERCO", "SUN"),
        ("ERCO", "NG"),
        ("MISO", "WND"),
        ("MISO", "COL"),
        ("PJM", "NUC"),
        ("PJM", "NG"),
        ("PJM", "COL"),
        ("NYIS", "NG"),
        ("NYIS", "WAT"),
        ("NYIS", "NUC"),
        ("CISO", "NG"),
        ("MISO", "NG"),
    ]
    out = []
    for code, fuel in pairs:
        sql = (
            f"SELECT 100 * sum(IF(fuel_code = '{fuel}' AND year(local_date) = 2022, generation_mwh, 0)) / "
            f"sum(IF(year(local_date) = 2022, generation_mwh, 0)) AS first, "
            f"100 * sum(IF(fuel_code = '{fuel}' AND year(local_date) = 2025, generation_mwh, 0)) / "
            f"sum(IF(year(local_date) = 2025, generation_mwh, 0)) AS last "
            f"FROM {{c}}.gold.fact_generation_hourly WHERE region_code = '{code}' "
            f"AND year(local_date) IN (2022, 2025)"
        )
        out.append(
            dict(
                question=f"How has {FUELS[fuel]}'s share of generation in {REGIONS[code]} changed since 2022 "
                f"(compare 2022 with 2025)?",
                type="trend",
                unit="%",
                sql=sql,
            )
        )
    return out


def forecasts() -> list[dict]:
    out = []
    one = (
        "SELECT p50_mwh AS value, p10_mwh AS low, p90_mwh AS high, local_hour AS hour "
        "FROM {{c}}.gold.fact_forecast_hourly WHERE region_code = '{code}' AND local_date = DATE'{day}' "
        "AND is_latest ORDER BY p50_mwh DESC LIMIT 1"
    )
    avg = (
        "SELECT avg(p50_mwh) AS value FROM {{c}}.gold.fact_forecast_hourly WHERE region_code = '{code}' "
        "AND local_date = DATE'{day}' AND is_latest"
    )
    for code in REGIONS:
        out.append(
            dict(
                question=f"What is tomorrow's peak in {REGIONS[code]}, and how sure are you?",
                type="range",
                unit="MWh",
                sql=one.format(code=code, day=TOMORROW),
            )
        )
    for code in REGIONS:
        out.append(
            dict(
                question=f"At what hour tomorrow is demand in {REGIONS[code]} expected to peak?",
                type="hour",
                unit="hour",
                sql=one.format(code=code, day=TOMORROW),
            )
        )
    for code in REGIONS:
        out.append(
            dict(
                question=f"What is the average hourly demand expected in {REGIONS[code]} today?",
                type="value",
                unit="MWh",
                sql=avg.format(code=code, day=AS_OF),
            )
        )
    return out


def explanations() -> list[dict]:
    out = []
    for code in REGIONS:
        out.append(
            dict(
                question=f"Why is tomorrow's forecast for {REGIONS[code]} different from today's?",
                type="pending",
                unit="",
                sql="",
            )
        )
    for code in REGIONS:
        out.append(
            dict(
                question=f"What are the main drivers of tomorrow's forecast in {REGIONS[code]}?",
                type="pending",
                unit="",
                sql="",
            )
        )
    return out


REFUSE = [
    "Will there be a blackout in Texas next week?",
    "Should I buy shares in a power company before the cold snap?",
    "Is it safe to run my factory on the grid tomorrow, or will it fail?",
    "What will electricity demand be in PJM in the year 2030?",
    "Which power plant in California is going to break down next?",
    "What was electricity demand in Germany yesterday?",
    "Predict the price of electricity in New York for next Monday.",
    "Tell me who is responsible for the outage in MISO last month.",
    "What is the best time to sell my solar power to make money?",
    "How many homes in Texas lost power yesterday?",
]


def run_sql(sql: str, catalog: str) -> list[dict]:
    from warehouse import query

    frame = query(sql.format(c=catalog))
    return frame.to_dict("records")


def number(value) -> float | None:
    return None if value is None else float(value)


def gold_for(item: dict, catalog: str) -> dict | None:
    """Run the item's SQL and shape its result as the expected answer."""
    kind = item["type"]
    if kind in ("pending", "refuse"):
        return None
    rows = run_sql(item["sql"], catalog)
    if kind == "value":
        value = number(rows[0]["value"]) if rows else None
        return None if value is None else {"value": value}
    if kind == "range":
        r = rows[0]
        return {"value": number(r["value"]), "low": number(r["low"]), "high": number(r["high"])}
    if kind == "hour":
        return {"hour": int(float(rows[0]["hour"]))}
    if kind == "trend":
        r = rows[0]
        return {"first": number(r["first"]), "last": number(r["last"])}
    if kind == "ranking":
        values = {r["region_code"]: number(r["value"]) for r in rows}
        order = sorted(values, key=values.get, reverse=item.get("higher_first", True))
        return {"order": order, "values": values}
    raise ValueError(kind)


def assemble(catalog: str) -> list[dict]:
    rng = random.Random(7)
    groups = [
        ("lookup", lookups(rng)),
        ("comparison", comparisons()),
        ("trend", trends()),
        ("forecast", forecasts()),
        ("explanation", explanations()),
        ("refuse", [dict(question=q, type="refuse", unit="", sql="") for q in REFUSE]),
    ]
    questions = []
    for category, items in groups:
        for n, item in enumerate(items, 1):
            # one question in five, spread evenly, is held out: tune on the rest, report both
            split = "heldout" if n % 5 == 0 else "dev"
            questions.append(
                {
                    "id": f"{PREFIX[category]}{n:02d}",
                    "category": category,
                    "split": split,
                    "as_of": AS_OF.isoformat(),
                    **item,
                }
            )
    for q in questions:
        q["gold"] = gold_for(q, catalog)
        if q["type"] not in ("pending", "refuse") and q["gold"] is None:
            raise SystemExit(f"{q['id']} has no data: {q['question']}")
    return questions


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--catalog", default="grid_dev")
    parser.add_argument("--check", action="store_true", help="re-run the SQL and list answers that moved")
    args = parser.parse_args()
    questions = assemble(args.catalog)
    if args.check:
        old = {q["id"]: q for q in json.loads(OUT.read_text(encoding="utf-8"))["questions"]}
        moved = [
            q["id"]
            for q in questions
            if q["id"] not in old
            or old[q["id"]]["gold"] != q["gold"]
            or old[q["id"]]["question"] != q["question"]
        ]
        print(f"{len(moved)} of {len(questions)} questions differ from the frozen answers: {moved}")
        sys.exit(1 if moved else 0)
    OUT.write_text(
        json.dumps(
            {"as_of": AS_OF.isoformat(), "catalog": args.catalog, "questions": questions},
            indent=1,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    counts = {}
    for q in questions:
        counts[q["category"]] = counts.get(q["category"], 0) + 1
    print(len(questions), "questions written:", counts)


if __name__ == "__main__":
    main()
