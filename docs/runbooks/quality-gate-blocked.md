# Too many rows were set aside

**Alert:** `Watchdog: Too many rows were set aside`. Quarantine is over 1% of demand rows. The alert lists the most
common reasons.

**What people see:** nothing at first. The rows that failed a rule are kept out of silver and gold, so a region can
show gaps. The Data health page lists them by reason.

## Check

    python scripts/sql.py "SELECT region_code, reason, count(*) AS rows FROM grid_dev.silver.quarantine GROUP BY ALL ORDER BY rows DESC"
    python scripts/sql.py "SELECT rule_name, rows_checked, rows_failed, action_taken FROM grid_dev.ops.dq_result WHERE rows_failed > 0 ORDER BY run_id DESC LIMIT 20"

Look at a few of the set-aside rows themselves in the workspace (`grid_dev.silver.quarantine`, then the matching
file in the landing volume) before deciding whether the rule or the data is wrong.

| Reason in `silver.quarantine` | Likely cause |
|---|---|
| `value is not a number`, `fuel value is not a number` | the source sent text where a number should be (a blank, a revision notice) |
| `demand is not above zero` | a zero or negative demand hour from the source |
| `missing key`, `unknown region`, `unknown metric` | a new region or metric code, or a changed format |

## Fix

- **The source is wrong for a few hours.** Nothing to do: the next 14-day pull often corrects it. The count falls
  and the alert closes.
- **The rule or the parser is wrong** (a new format, a new code): fix it in `src/grid/pipeline/` or
  `src/grid/quality.py`, add a test with the saved response, then replay from bronze (run the `ingest` pipeline with a
  full refresh: `databricks bundle run -t dev ingest --full-refresh-all`).
- **Do not raise the 1% limit** to make the alert go away. Change the cause.

## Confirm

The first query shows the reasons falling; after the next snapshot the share is under 1%.

The 1% is the number of quarantined rows against the number of demand rows in the published snapshot. Nothing is
blocked at 1%: quarantined rows are simply left out of silver and gold, so the alert is a sign that the source or a
rule has changed. The rules that do block a forecast are listed in [fallback-used](fallback-used.md), and they have
their own alert.
