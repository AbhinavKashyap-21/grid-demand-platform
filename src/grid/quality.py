"""The data quality rules. Shared by the pipeline, the gate job and the tests.

The demand rules use only plain operators, so the same lines work on numbers, pandas Series and Spark
columns. Nothing here imports Spark.
"""

# Times the usual demand: the median for that hour of the day over the 28 days before.
FAR_BELOW, FAR_ABOVE = 0.5, 1.6
# Times each of the two neighbouring hours. In 2019-2026 no hour in Texas, the Midcontinent or New York
# stuck out past both neighbours by more than 8 percent, so 10 leaves real peaks alone.
SPIKE_BELOW, SPIKE_ABOVE = 0.9, 1.1

METRICS = ("D", "DF", "NG", "TI")  # demand, operator's day-ahead forecast, net generation, interchange
COUNT_TOLERANCE = 0.2  # how far a day's row count may sit from the 7-day average before a warning

# Hours in a row's local calendar day: 24, or 23 and 25 when the clocks change. SQL over a row that has
# local_date and timezone.
DAY_LENGTH_SQL = (
    "timestampdiff(HOUR, to_utc_timestamp(CAST(local_date AS TIMESTAMP), timezone), "
    "to_utc_timestamp(CAST(date_add(local_date, 1) AS TIMESTAMP), timezone))"
)

# For each rule: what happens to the rows that fail it, and whether a failure stops the gate passing.
RULES = {
    "key is present and valid": ("quarantined", False),
    "value is a number": ("quarantined", False),
    "one row per key": ("update fails", True),
    "demand is above zero": ("quarantined", False),
    "demand is near its usual level": ("flagged suspect", False),
    "operator forecast is present": ("kept as null", False),
    "local day has all its hours": ("accuracy scoring blocked", False),
    "demand is recent enough": ("naive fallback", True),
    "weather covers every target hour": ("naive fallback", True),
    "row count is near the 7-day average": ("warning", False),
}


def far_from_usual(demand, usual):
    return (demand < FAR_BELOW * usual) | (demand > FAR_ABOVE * usual)


def single_hour_glitch(demand, before, after, gap, gap_before, gap_after):
    """One hour that jumps away from both neighbours and is the odd one out.

    A `gap` is how far an hour is from its own usual demand, as a share of it. Asking for the largest
    gap of the three keeps a good hour that sits between two bad ones and so only looks like a spike.
    With a neighbour missing the answer is not true (Spark gives null, which counts as false).
    """
    jumps_up = (demand > SPIKE_ABOVE * before) & (demand > SPIKE_ABOVE * after)
    jumps_down = (demand < SPIKE_BELOW * before) & (demand < SPIKE_BELOW * after)
    return (jumps_up | jumps_down) & (gap > gap_before) & (gap > gap_after)


def result(rule: str, table: str, checked: int, failed: int) -> dict:
    """One row of ops.dq_result."""
    action = RULES[rule][0] if failed else "none"
    return {"rule_name": rule, "table_name": table, "rows_checked": int(checked), "rows_failed": int(failed),
            "action_taken": action}


def gate_passed(results: list[dict]) -> bool:
    return not any(RULES[r["rule_name"]][1] and r["rows_failed"] for r in results)


def count_drifted(latest: int, earlier: list[int]) -> bool:
    """Whether `latest` is more than the tolerance away from the average of `earlier`."""
    usual = sum(earlier) / len(earlier)
    return abs(latest - usual) > COUNT_TOLERANCE * usual
