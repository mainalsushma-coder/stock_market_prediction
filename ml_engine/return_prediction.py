"""Walk-forward next-day return experiment evaluated as closing prices."""

from sklearn.linear_model import LinearRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import TimeSeriesSplit
from sklearn.metrics import mean_absolute_error, mean_squared_error

from ml_engine.data_loader import (
    FEATURE_COLUMNS,
    get_upstox_stock_data,
    preprocess_stock_data,
    prepare_ml_data,
)
from ml_engine.evaluation import (
    dataset_fingerprint,
    runtime_versions,
    target_dates_for_samples,
    write_report,
)


def evaluate_return_prediction(processed_data, n_splits=5):
    X, next_close = prepare_ml_data(processed_data)
    target_dates = target_dates_for_samples(processed_data, X.index)
    current_close = X["Close"]
    y = ((next_close / current_close) - 1) * 100
    if not X.index.equals(y.index) or not X.index.equals(target_dates.index):
        raise ValueError("Feature, return target, and target dates are not aligned")

    splitter = TimeSeriesSplit(n_splits=n_splits, gap=1)
    model = Pipeline([
        ("scaler", StandardScaler()),
        ("model", LinearRegression()),
    ])
    folds = []
    for fold_number, (train_index, test_index) in enumerate(splitter.split(X), start=1):
        X_train, X_test = X.iloc[train_index], X.iloc[test_index]
        y_train, y_test = y.iloc[train_index], y.iloc[test_index]
        train_targets = target_dates.iloc[train_index]
        test_targets = target_dates.iloc[test_index]
        if train_targets.max() >= X_test.index.min():
            raise ValueError("Return fold contains a target-date boundary overlap")

        model.fit(X_train, y_train)
        predicted_returns = model.predict(X_test)
        predicted_prices = X_test["Close"].to_numpy() * (1 + predicted_returns / 100)
        actual_prices = next_close.iloc[test_index].to_numpy()
        baseline_prices = X_test["Close"].to_numpy()
        folds.append({
            "fold": fold_number,
            "train_sample_count": len(X_train),
            "test_sample_count": len(X_test),
            "purged_sample_count": 1,
            "train_feature_date_range": [str(X_train.index.min().date()), str(X_train.index.max().date())],
            "train_target_date_range": [str(train_targets.min().date()), str(train_targets.max().date())],
            "test_feature_date_range": [str(X_test.index.min().date()), str(X_test.index.max().date())],
            "test_target_date_range": [str(test_targets.min().date()), str(test_targets.max().date())],
            "model_mae": float(mean_absolute_error(actual_prices, predicted_prices)),
            "baseline_mae": float(mean_absolute_error(actual_prices, baseline_prices)),
            "model_rmse": float(mean_squared_error(actual_prices, predicted_prices) ** 0.5),
            "baseline_rmse": float(mean_squared_error(actual_prices, baseline_prices) ** 0.5),
        })

    report = {
        "experiment": "walk_forward_next_day_return_to_price",
        "target": "next_trading_day_return_percent",
        "evaluation_unit": "closing_price",
        "features": FEATURE_COLUMNS,
        "runtime_versions": runtime_versions(),
        "model_configuration": {
            "estimator": "LinearRegression",
            "scaler": "StandardScaler",
            "baseline": "current_close",
        },
        "fold_count": n_splits,
        "purge_gap_samples": 1,
        "sample_count": len(X),
        "feature_date_range": [str(X.index.min().date()), str(X.index.max().date())],
        "target_date_range": [str(target_dates.min().date()), str(target_dates.max().date())],
        "dataset_sha256": dataset_fingerprint(X, y, target_dates),
        "folds": folds,
        "mean_model_mae": sum(f["model_mae"] for f in folds) / len(folds),
        "mean_baseline_mae": sum(f["baseline_mae"] for f in folds) / len(folds),
        "mean_model_rmse": sum(f["model_rmse"] for f in folds) / len(folds),
        "mean_baseline_rmse": sum(f["baseline_rmse"] for f in folds) / len(folds),
    }
    return report


def run_return_prediction(df=None, n_splits=5):
    if df is None:
        df = get_upstox_stock_data(
            instrument_key="NSE_EQ|INE002A01018",
            symbol="RELIANCE",
            from_date="2023-01-01",
            to_date="2025-12-31",
        )
    report = evaluate_return_prediction(preprocess_stock_data(df), n_splits=n_splits)
    path = write_report(report, "return_prediction_report.json")
    print("\n========== RETURN PREDICTION WALK-FORWARD RESULTS ==========")
    for fold in report["folds"]:
        print(fold)
    print("\nMean model MAE:", report["mean_model_mae"])
    print("Mean baseline MAE:", report["mean_baseline_mae"])
    print("Report:", path)
    return report


if __name__ == "__main__":
    run_return_prediction()
