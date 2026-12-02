"""Chronological price-model evaluation against persistence baseline."""

import json
from datetime import date, datetime, timezone
from pathlib import Path

import joblib
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

from ml_engine.data_loader import (
    FEATURE_COLUMNS,
    get_upstox_stock_data,
    preprocess_stock_data,
    prepare_ml_data,
    split_time_series,
)
from ml_engine.evaluation import (
    dataset_fingerprint,
    runtime_versions,
    target_dates_for_samples,
    write_report,
)
from ml_engine.model_registry import build_model_candidates, model_configurations
from ml_engine.prediction import load_model_bundle, predict_next_close
from ml_engine.walk_forward import evaluate_walk_forward


MODEL_DIR = Path(__file__).resolve().parent / "models"
MODEL_PATH = MODEL_DIR / "stock_model.joblib"
METADATA_PATH = MODEL_DIR / "model_metadata.json"


def evaluate_models(processed_data):
    """Fit the existing model candidates and return metrics without choosing a winner."""
    X, y = prepare_ml_data(processed_data)
    target_dates = target_dates_for_samples(processed_data, X.index)
    X_train, X_test, y_train, y_test = split_time_series(X, y, gap=1)
    train_target_dates = target_dates.reindex(X_train.index)
    test_target_dates = target_dates.reindex(X_test.index)

    results = []
    for name, model in build_model_candidates().items():
        model.fit(X_train, y_train)
        predictions = model.predict(X_test)
        mse = mean_squared_error(y_test, predictions)
        results.append({
            "model": name,
            "mae": float(mean_absolute_error(y_test, predictions)),
            "mse": float(mse),
            "rmse": float(mse ** 0.5),
            "r2": float(r2_score(y_test, predictions)),
        })

    baseline_predictions = X_test["Close"]
    baseline_mse = mean_squared_error(y_test, baseline_predictions)
    results.append({
        "model": "Persistence baseline",
        "mae": float(mean_absolute_error(y_test, baseline_predictions)),
        "mse": float(baseline_mse),
        "rmse": float(baseline_mse ** 0.5),
        "r2": float(r2_score(y_test, baseline_predictions)),
    })

    report = {
        "experiment": "chronological_next_close_holdout",
        "target": "next_trading_day_close",
        "features": FEATURE_COLUMNS,
        "runtime_versions": runtime_versions(),
        "model_configurations": model_configurations(),
        "split_fraction": 0.8,
        "purge_gap_samples": 1,
        "sample_count": len(X),
        "train_sample_count": len(X_train),
        "purged_sample_count": len(X) - len(X_train) - len(X_test),
        "test_sample_count": len(X_test),
        "feature_date_range": {
            "start": str(X.index.min().date()),
            "end": str(X.index.max().date()),
        },
        "target_date_range": {
            "start": str(target_dates.min().date()),
            "end": str(target_dates.max().date()),
        },
        "train_feature_date_range": {
            "start": str(X_train.index.min().date()),
            "end": str(X_train.index.max().date()),
        },
        "train_target_date_range": {
            "start": str(train_target_dates.min().date()),
            "end": str(train_target_dates.max().date()),
        },
        "test_feature_date_range": {
            "start": str(X_test.index.min().date()),
            "end": str(X_test.index.max().date()),
        },
        "test_target_date_range": {
            "start": str(test_target_dates.min().date()),
            "end": str(test_target_dates.max().date()),
        },
        "dataset_sha256": dataset_fingerprint(X, y, target_dates),
        "metrics": results,
    }
    return pd.DataFrame(results), report


def train_selected_model(processed_data, walk_forward_report, holdout_report):
    """Choose the lowest walk-forward MAE candidate and persist model metadata."""
    X, y = prepare_ml_data(processed_data)
    target_dates = target_dates_for_samples(processed_data, X.index)
    candidate_results = [
        row for row in walk_forward_report["candidate_summary"]
        if row["model"] != "Persistence baseline"
    ]
    if not candidate_results:
        raise ValueError("Walk-forward evaluation produced no model candidates")
    selected = min(candidate_results, key=lambda row: row["mean_mae"])
    model_name = selected["model"]
    model = build_model_candidates()[model_name]
    model.fit(X, y)

    baseline = next(
        row for row in walk_forward_report["candidate_summary"]
        if row["model"] == "Persistence baseline"
    )
    local_now = datetime.now().astimezone()
    metadata = {
        "symbol": str(processed_data["Symbol"].iloc[0]),
        "selected_model": model_name,
        "selection_metric": "lowest mean walk-forward MAE among regression candidates",
        "model_configuration": model_configurations()[model_name],
        "features": FEATURE_COLUMNS,
        "target": "next_trading_day_close",
        "training_date": local_now.date().isoformat(),
        "training_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "training_sample_count": len(X),
        "feature_date_range": [str(X.index.min().date()), str(X.index.max().date())],
        "target_date_range": [str(target_dates.min().date()), str(target_dates.max().date())],
        "model_validation_mean_mae": selected["mean_mae"],
        "model_validation_mean_rmse": selected["mean_rmse"],
        "baseline_validation_mean_mae": baseline["mean_mae"],
        "baseline_validation_mean_rmse": baseline["mean_rmse"],
        "model_beats_baseline_on_mean_mae": selected["mean_mae"] < baseline["mean_mae"],
        "holdout_metrics": next(
            row for row in holdout_report["metrics"] if row["model"] == model_name
        ),
        "dataset_sha256": dataset_fingerprint(X, y, target_dates),
        "runtime_versions": runtime_versions(),
        "artifact": MODEL_PATH.name,
    }

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    temporary_model_path = MODEL_PATH.with_suffix(MODEL_PATH.suffix + ".tmp")
    temporary_metadata_path = METADATA_PATH.with_suffix(".json.tmp")
    joblib.dump(model, temporary_model_path)
    temporary_model_path.replace(MODEL_PATH)
    temporary_metadata_path.write_text(
        json.dumps(metadata, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    temporary_metadata_path.replace(METADATA_PATH)
    load_model_bundle.cache_clear()
    return metadata


def run_training_evaluation(df=None):
    """Fetch, compare, validate, select, train, and save the chosen model."""
    if df is None:
        df = get_upstox_stock_data(
            instrument_key="NSE_EQ|INE002A01018",
            symbol="RELIANCE",
            from_date="2023-01-01",
            to_date=date.today().isoformat(),
        )
    processed = preprocess_stock_data(df)
    results, holdout_report = evaluate_models(processed)
    walk_report = evaluate_walk_forward(processed)
    metadata = train_selected_model(processed, walk_report, holdout_report)
    latest_prediction = predict_next_close(df, symbol=metadata["symbol"])
    holdout_report["walk_forward_candidate_summary"] = walk_report["candidate_summary"]
    holdout_report["selected_model"] = metadata["selected_model"]
    holdout_report["model_beats_baseline_on_mean_mae"] = metadata[
        "model_beats_baseline_on_mean_mae"
    ]
    holdout_report["latest_prediction_smoke_test"] = latest_prediction
    train_report_path = write_report(holdout_report, "train_model_report.json")
    walk_report_path = write_report(walk_report, "walk_forward_report.json")
    print("\n========== DATASET INFORMATION ==========")
    print(f"Samples: {holdout_report['sample_count']} (train {holdout_report['train_sample_count']}, "
          f"purged {holdout_report['purged_sample_count']}, test {holdout_report['test_sample_count']})")
    print("Feature dates:", holdout_report["feature_date_range"])
    print("Target dates:", holdout_report["target_date_range"])
    print("\n========== MODEL COMPARISON ==========")
    print(results.to_string(index=False))
    print("\n========== WALK-FORWARD COMPARISON ==========")
    print(pd.DataFrame(walk_report["candidate_summary"]).to_string(index=False))
    print("\nSelected model:", metadata["selected_model"])
    print("Beats persistence on mean walk-forward MAE:", metadata["model_beats_baseline_on_mean_mae"])
    print("Latest inference:", latest_prediction)
    print("Model:", MODEL_PATH)
    print("Metadata:", METADATA_PATH)
    print("Reports:", train_report_path, walk_report_path)
    return results, holdout_report, metadata


if __name__ == "__main__":
    run_training_evaluation()
