"""Walk-forward comparison of candidate regressors and persistence."""

from datetime import date

from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.model_selection import TimeSeriesSplit

from ml_engine.data_loader import (
    FEATURE_COLUMNS,
    get_upstox_stock_data,
    prepare_ml_data,
    preprocess_stock_data,
)
from ml_engine.evaluation import (
    dataset_fingerprint,
    runtime_versions,
    target_dates_for_samples,
    write_report,
)
from ml_engine.model_registry import build_model_candidates, model_configurations


def evaluate_walk_forward(processed_data, n_splits=5):
    X, y = prepare_ml_data(processed_data)
    target_dates = target_dates_for_samples(processed_data, X.index)
    splitter = TimeSeriesSplit(n_splits=n_splits, gap=1)
    candidate_names = list(build_model_candidates())
    fold_results = []
    aggregate = {
        name: {"mae": [], "rmse": []}
        for name in candidate_names + ["Persistence baseline"]
    }

    for fold_number, (train_index, test_index) in enumerate(splitter.split(X), start=1):
        X_train, X_test = X.iloc[train_index], X.iloc[test_index]
        y_train, y_test = y.iloc[train_index], y.iloc[test_index]
        train_targets = target_dates.iloc[train_index]
        test_targets = target_dates.iloc[test_index]
        if train_targets.max() >= X_test.index.min():
            raise ValueError("Walk-forward fold contains a target-date boundary overlap")

        fold = {
            "fold": fold_number,
            "train_sample_count": len(X_train),
            "test_sample_count": len(X_test),
            "purged_sample_count": 1,
            "train_feature_date_range": [str(X_train.index.min().date()), str(X_train.index.max().date())],
            "train_target_date_range": [str(train_targets.min().date()), str(train_targets.max().date())],
            "test_feature_date_range": [str(X_test.index.min().date()), str(X_test.index.max().date())],
            "test_target_date_range": [str(test_targets.min().date()), str(test_targets.max().date())],
            "metrics": {},
        }

        for name, model in build_model_candidates().items():
            model.fit(X_train, y_train)
            predictions = model.predict(X_test)
            mae = float(mean_absolute_error(y_test, predictions))
            rmse = float(mean_squared_error(y_test, predictions) ** 0.5)
            fold["metrics"][name] = {"mae": mae, "rmse": rmse}
            aggregate[name]["mae"].append(mae)
            aggregate[name]["rmse"].append(rmse)

        baseline = X_test["Close"]
        baseline_mae = float(mean_absolute_error(y_test, baseline))
        baseline_rmse = float(mean_squared_error(y_test, baseline) ** 0.5)
        fold["metrics"]["Persistence baseline"] = {
            "mae": baseline_mae,
            "rmse": baseline_rmse,
        }
        aggregate["Persistence baseline"]["mae"].append(baseline_mae)
        aggregate["Persistence baseline"]["rmse"].append(baseline_rmse)
        fold_results.append(fold)

    summary = [
        {
            "model": name,
            "mean_mae": sum(values["mae"]) / len(values["mae"]),
            "mean_rmse": sum(values["rmse"]) / len(values["rmse"]),
        }
        for name, values in aggregate.items()
    ]
    report = {
        "experiment": "walk_forward_next_close_model_comparison",
        "target": "next_trading_day_close",
        "features": FEATURE_COLUMNS,
        "runtime_versions": runtime_versions(),
        "model_configurations": model_configurations(),
        "baseline_configuration": {"prediction": "current_close"},
        "splitter": "sklearn.TimeSeriesSplit",
        "fold_count": n_splits,
        "purge_gap_samples": 1,
        "sample_count": len(X),
        "feature_date_range": [str(X.index.min().date()), str(X.index.max().date())],
        "target_date_range": [str(target_dates.min().date()), str(target_dates.max().date())],
        "dataset_sha256": dataset_fingerprint(X, y, target_dates),
        "candidate_summary": summary,
        "folds": fold_results,
    }
    return report


def run_walk_forward(df=None, n_splits=5):
    if df is None:
        df = get_upstox_stock_data(
            instrument_key="NSE_EQ|INE002A01018",
            symbol="RELIANCE",
            from_date="2023-01-01",
            to_date=date.today().isoformat(),
        )
    report = evaluate_walk_forward(preprocess_stock_data(df), n_splits=n_splits)
    path = write_report(report, "walk_forward_report.json")
    print("\n========== WALK-FORWARD MODEL COMPARISON ==========")
    print("\n".join(str(result) for result in report["candidate_summary"]))
    print("Report:", path)
    return report


if __name__ == "__main__":
    run_walk_forward()
