from datetime import UTC, datetime

from grid.checks import hours_behind, missing_hours, newest_hour_by_region


def test_newest_hour_ignores_empty_values():
    rows = [
        {"respondent": "ERCO", "period": "2026-12-21T04", "value": "50000"},
        {"respondent": "ERCO", "period": "2026-12-21T05", "value": None},
        {"respondent": "PJM", "period": "2026-12-21T03", "value": "90000"},
    ]
    assert newest_hour_by_region(rows) == {"ERCO": "2026-12-21T04", "PJM": "2026-12-21T03"}


def test_hours_behind():
    assert hours_behind("2026-12-21T04", datetime(2026, 12, 21, 10, 30, tzinfo=UTC)) == 6.5


def test_missing_hours_counts_nulls_and_other_days():
    times = ["2026-12-22T00:00", "2026-12-22T01:00", "2026-12-23T00:00"]
    assert missing_hours(times, [1.0, None, 2.0], "2026-12-22") == 23
