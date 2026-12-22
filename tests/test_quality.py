"""Cases taken from the loaded history, with each hour's usual demand beside it."""

import pandas as pd

from grid.quality import count_drifted, far_from_usual, gate_passed, result, single_hour_glitch


def glitches(demand, usual):
    """Run the rule over consecutive hours, taking neighbours the way the pipeline does."""
    d = pd.Series(demand, dtype=float)
    gap = (d / pd.Series(usual, dtype=float) - 1).abs()
    return single_hour_glitch(d, d.shift(1), d.shift(-1), gap, gap.shift(1), gap.shift(-1)).tolist()


def test_a_single_hour_spike_too_small_for_the_median_rule_is_caught():
    # PJM, 28 July 2020, 15:00 to 17:00 UTC: 192,229 is 1.57 times usual, under the 1.6 limit.
    demand, usual = [127489, 192229, 136631], [117489, 122515, 126955]
    assert not far_from_usual(demand[1], usual[1])
    assert glitches(demand, usual) == [False, True, False]


def test_a_good_hour_between_two_drops_is_kept():
    # CAISO, 11 April 2019: 22,887 towers over both neighbours only because they are wrong.
    demand = [24142, 12224, 22887, 12693, 22805]
    usual = [21019, 20742, 20398, 20444, 20514]
    assert glitches(demand, usual) == [False, True, False, True, False]


def test_a_real_record_peak_is_kept():
    # CAISO, 7 September 2022: 27 percent above usual, but its neighbours are just as high.
    assert glitches([50609, 51104, 50378], [38912, 40151, 40993]) == [False, False, False]


def test_an_hour_with_a_neighbour_missing_is_left_to_the_median_rule():
    assert glitches([100, 150], [100, 100]) == [False, False]
    assert glitches([100, 150, None], [100, 100, 100]) == [False, False, False]
    assert far_from_usual(161, 100) and far_from_usual(49, 100) and not far_from_usual(150, 100)


def test_only_blocking_rules_stop_the_gate():
    warned = [result("value is a number", "silver", 100, 3),
              result("row count is near the 7-day average", "silver", 3, 1),
              result("demand is recent enough", "gold.fact_demand_hourly", 5, 0)]
    assert gate_passed(warned)
    assert [r["action_taken"] for r in warned] == ["quarantined", "warning", "none"]
    assert not gate_passed([*warned, result("weather covers every target hour", "gold", 5, 1)])
    assert not gate_passed([result("one row per key", "silver", 100, 1)])


def test_row_count_warns_beyond_a_fifth_of_the_week():
    week = [480] * 7
    assert not count_drifted(384, week) and not count_drifted(576, week)
    assert count_drifted(383, week) and count_drifted(577, week)
    assert count_drifted(0, week)
