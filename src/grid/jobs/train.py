"""Databricks job: fit the demand model, save it in Unity Catalog and mark it champion if it is good enough.

The bar for champion is the first-release rule on the last three 30-day blocks the model had not seen.
Comparing a new model with the current champion is not built yet.
"""

import sys

if __name__ == "__main__":
    sys.path.insert(0, f"{sys.argv[sys.argv.index('--root') + 1]}/src")

import mlflow
import pandas as pd
from mlflow.models import infer_signature

from grid.features.build import WEATHER, build_features
from grid.jobs.common import arguments, calendar, read, session
from grid.models.backtest import scores
from grid.models.forecast import INPUTS, Bundle, beats_naive, train


class DemandModel(mlflow.pyfunc.PythonModel):
    def __init__(self, bundle: Bundle):
        self.bundle = bundle

    def predict(self, context, model_input, params=None):
        return self.bundle.predict(model_input)


def main() -> None:
    parser = arguments(__doc__.splitlines()[0])
    parser.add_argument("--experiment", required=True)
    args = parser.parse_args()
    spark = session()
    gold = f"{args.catalog}.{args.schema_prefix}gold"
    name = f"{args.catalog}.{args.schema_prefix}ml.demand_forecast"

    columns = ["region_code", "ts_utc", "demand_mwh", "quality_flag", "operator_forecast_mwh", *WEATHER]
    history = read(spark, f"{gold}.fact_demand_hourly", columns, "2023-11-01")
    zones, holidays = calendar(args.root)
    features = build_features(history, zones, holidays).merge(
        history[["region_code", "ts_utc", "operator_forecast_mwh"]], on=["region_code", "ts_utc"]
    )
    as_of = pd.Timestamp.now(tz="UTC")
    bundle, unseen = train(features, as_of)
    table = scores(unseen)
    passed = beats_naive(table)
    print(table.round(2).to_string())

    mlflow.set_registry_uri("databricks-uc")
    mlflow.set_experiment(args.experiment)
    example = features[list(INPUTS)].dropna().tail(5)
    with mlflow.start_run():
        mlflow.log_params({"trained_as_of": as_of.isoformat(), "rows": len(features),
                           "gold_table": f"{gold}.fact_demand_hourly", "passed": passed})
        for region, row in table.iterrows():
            mlflow.log_metrics({f"wape_{region}": row["model"], f"naive_48h_wape_{region}": row["naive_48h"]})
        logged = mlflow.pyfunc.log_model(
            name="model", python_model=DemandModel(bundle), code_paths=[f"{args.root}/src/grid"],
            signature=infer_signature(example, bundle.predict(example)), registered_model_name=name,
            pip_requirements=["mlflow", "scikit-learn==1.9.0", "pandas", "numpy"],
        )
    version = logged.registered_model_version
    if passed:
        mlflow.MlflowClient().set_registered_model_alias(name, "champion", version)
    print(f"saved {name} version {version}; champion: {passed}")


if __name__ == "__main__":
    main()
