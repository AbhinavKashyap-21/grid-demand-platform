# The model's error is up, or its range no longer holds 80%

**Alert:** `Watchdog: The model's error is above its backtest` or `Watchdog: The forecast range no longer holds 80%`.
It names the regions and the figures. A note in the check's log, `Not enough scored days to judge the model yet`,
is not an alert: a region needs 7 scored days before its error is judged and 14 before its coverage is.

**What people see:** the forecast is still published, with its range. The Accuracy page shows the same figures
the alert used. Nothing is broken; the forecast is worse than it was.

## Check

The two queries use the same days and the same rows (`model`, days with all their hours) as the alert:

    python scripts/sql.py "SELECT region_code, count(DISTINCT local_date) AS days, round(100 * sum(abs_error_mwh) / sum(actual_mwh), 2) AS wape_pct FROM grid_dev.gold.fact_accuracy_daily WHERE source = 'model' AND local_date > date_sub(current_date(), 14) GROUP BY region_code ORDER BY region_code"
    python scripts/sql.py "SELECT region_code, count(DISTINCT local_date) AS days, round(100 * sum(hours_in_range) / sum(hours), 1) AS inside_pct FROM grid_dev.gold.fact_accuracy_daily WHERE source = 'model' AND local_date > date_sub(current_date(), 30) GROUP BY region_code ORDER BY region_code"

- **Error:** the alert fires when the first query is above 1.5 times the backtest figure for the region. The backtest
  figures are in `src/grid/ops/backtest_reference.json` (CISO 5.02, ERCO 3.79, MISO 3.63, NYIS 4.48, PJM 4.15).
- **Coverage:** the second query should be between 70 and 90. The target is 80.

Then find out whether it is the model or the week:

1. Take the `model` filter out and group by `source` as well. If the operator's own forecast and `naive_48h` are
   just as far off, the week was hard (a heat wave, a storm, a holiday) and the model did no worse than anyone.
2. Group by `local_date`. One bad day that dominates usually means a data fault or an event, not drift. Check
   [quality-gate-blocked](quality-gate-blocked.md) for that day, and whether the source revised its numbers.
3. A steady rise over many days, in one or more regions, is drift. Retrain.

## Fix

The document says: for error, alert and retrain; for coverage, alert and recalibrate; and "if still poor, return to
the previous champion". Retraining also recalibrates, because the range is widened from the folds the new model has
not seen.

1. Retrain:

       databricks bundle run -t dev train

   The last line says `saved ... version N; champion: True` or `False`.
2. **Compare before you trust it.** The training job promotes a model that passes the first-release rule (it beats
   the better naive baseline in every region on the last three 30-day blocks). It does not yet compare the new model
   with the current champion, which the document's gate does. Look at the printed table, and at the old and new
   versions on the same recent days, before you leave the new one as champion.
3. If the new model is no better, go back to the previous version ([release-and-rollback](release-and-rollback.md#roll-back-a-model)).
4. Run the forecast again so that tomorrow uses the model you chose, then publish the snapshot:

       databricks bundle run -t dev forecast
       python scripts/snapshot.py
       python scripts/publish_snapshot.py

## Confirm

The error and coverage queries move back inside their limits over the next days. They are computed over a window, so
a fix shows only gradually: the alert closes when the window is clean, not the day after the retrain.

## Not built yet

- **Weekly retraining** is by hand (`train` has no schedule).
- **Input drift** (population stability index above 0.2 on temperature or recent demand) has no report and no alert.
- **Champion against challenger** comparison, as above.
