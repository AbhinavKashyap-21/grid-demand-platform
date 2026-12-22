"""Run one read-only SQL statement on the workspace warehouse and print the rows.

    python scripts/sql.py "SELECT * FROM grid_dev.ops.pipeline_run ORDER BY started_at DESC LIMIT 10"

For looking at the ops tables and the gold tables from a runbook. It uses the Databricks CLI you are signed in
with (or the DATABRICKS_* variables) and refuses anything that could change data.
"""

import re
import sys

from warehouse import query

READ_ONLY = re.compile(r"\s*(select|show|describe|with)\b", re.IGNORECASE)


def run(sql: str, ask=query):
    if not READ_ONLY.match(sql) or ";" in sql.strip().rstrip(";"):
        raise SystemExit("only a single SELECT, SHOW, DESCRIBE or WITH statement is allowed here")
    return ask(sql)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__.strip().splitlines()[0], file=sys.stderr)
        return 2
    print(run(sys.argv[1]).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
