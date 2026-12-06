"""Leakage-aware, per-stock next-observed-session close models."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib

import numpy as np
import pandas as pd
import sklearn
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import TimeSeriesSplit

from ml_engine.data_loader import FEATURE_COLUMNS, validate_stock_data
from ml_engine.model_registry import build_model_candidates, model_configurations


PIPELINE_VERSION = "stockiq_multistock_v1"
TARGET_DEFINITION = "next_observed_trading_session_close"
MINIMUM_TRAINING_SAMPLES = 250
REQUIRED_WALK_FORWARD_WIN_FRACTION = 0.8


def prepare_stock_data(frame: pd.DataFrame, symbol: str | None = None) -> pd.DataFrame:
    """Validate and order a single stock's daily OHLCV rows."""
    required = ["Date", "Open", "High", "Low", "Close", "Volume", "Symbol"]
    missing = set(required) - set(frame.columns)
    if missing:
        raise ValueError(f"Stock data is missing required columns: {sorted(missing)}")
    data = frame[required].copy()
    data["Date"] = pd.to_datetime(data["Date"], errors="coerce")
    if data["Date"].dt.tz is not None:
        data["Date"] = data["Date"].dt.tz_localize(None)
    data["Symbol"] = data["Symbol"].astype(str).str.strip().str.upper()
    if symbol and set(data["Symbol"].unique()) - {symbol.strip().upper()}:
        raise ValueError("Input contains a symbol other than the requested stock")
    if data["Symbol"].nunique() != 1:
        raise ValueError("Prepare one stock at a time")
    # Reuse the established OHLCV checks in the legacy pipeline.
    return validate_stock_data(data).sort_values("Date").reset_index(drop=True)


def engineer_features(frame: pd.DataFrame, symbol: str | None = None) -> pd.DataFrame:
    """Compute causal trailing features and the next observed-session target.

    Every row's features use data at or before its Date. Target and Target_Date
    are shifted from the next actual row; no calendar date is synthesized.
    """
    data = prepare_stock_data(frame, symbol=symbol)
    close = data["Close"]
    data["Daily_Return"] = close.pct_change() * 100.0
    data["SMA_5"] = close.rolling(window=5, min_periods=5).mean()
    data["SMA_10"] = close.rolling(window=10, min_periods=10).mean()
    data["Target"] = close.shift(-1)
    data["Target_Date"] = data["Date"].shift(-1)
    return data


def _metric_set(actual, predicted) -> dict:
    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    if len(actual) == 0:
        raise ValueError("Cannot evaluate an empty sample")
    mse = float(mean_squared_error(actual, predicted))
    return {
        "mae": float(mean_absolute_error(actual, predicted)),
        "rmse": float(np.sqrt(mse)),
        "r2": float(r2_score(actual, predicted)) if len(actual) > 1 else None,
    }


def _improvement(model_mae: float, baseline_mae: float) -> float:
    return float((baseline_mae - model_mae) / baseline_mae * 100.0) if baseline_mae else 0.0


def _date_range(index, targets) -> dict:
    return {
        "feature_dates": [str(index.min().date()), str(index.max().date())],
        "target_dates": [str(targets.min().date()), str(targets.max().date())],
    }


def evaluate_stock(frame: pd.DataFrame, *, n_splits: int = 5,
                   minimum_samples: int = MINIMUM_TRAINING_SAMPLES) -> tuple[dict, object | None]:
    """Train/evaluate candidates independently and return report plus selected estimator.

    Selection uses expanding walk-forward folds over the development period.
    A candidate is approved only if it beats persistence on at least 80% of
    folds, fixed validation, and the untouched chronological test set.
    """
    started_at = datetime.now(timezone.utc).isoformat()
    if frame.empty:
        return ({"status": "insufficient_data", "reason": "no persisted candles available",
                 "sample_count": 0, "pipeline_version": PIPELINE_VERSION,
                 "feature_schema": FEATURE_COLUMNS, "target": TARGET_DEFINITION}, None)
    features = engineer_features(frame)
    usable = features.dropna(subset=FEATURE_COLUMNS + ["Target", "Target_Date"]).copy()
    if usable.empty:
        return ({"status": "insufficient_data", "reason": "no complete feature/target rows",
                 "sample_count": 0, "pipeline_version": PIPELINE_VERSION,
                 "feature_schema": FEATURE_COLUMNS, "target": TARGET_DEFINITION}, None)
    usable = usable.set_index("Date", drop=False)
    X = usable[FEATURE_COLUMNS].astype(float)
    y = usable["Target"].astype(float)
    target_dates = usable["Target_Date"]
    n = len(X)
    if n < minimum_samples or n < 6 * (n_splits + 1):
        return ({"status": "insufficient_data",
                 "reason": f"need at least {max(minimum_samples, 6 * (n_splits + 1))} complete rows; found {n}",
                 "sample_count": n, "feature_date_range": _date_range(X.index, target_dates),
                 "pipeline_version": PIPELINE_VERSION, "feature_schema": FEATURE_COLUMNS,
                 "target": TARGET_DEFINITION}, None)

    train_stop = int(n * 0.60)
    validation_start = train_stop + 1  # purge the feature whose target is validation's first close
    validation_stop = int(n * 0.80)
    test_start = validation_stop + 1  # purge the feature whose target is test's first close
    if train_stop < 2 or validation_start >= validation_stop or test_start >= n:
        return ({"status": "insufficient_data", "reason": "chronological splits are too small",
                 "sample_count": n, "pipeline_version": PIPELINE_VERSION,
                 "feature_schema": FEATURE_COLUMNS, "target": TARGET_DEFINITION}, None)

    X_train, y_train = X.iloc[:train_stop], y.iloc[:train_stop]
    X_validation, y_validation = X.iloc[validation_start:validation_stop], y.iloc[validation_start:validation_stop]
    X_development, y_development = X.iloc[:validation_stop], y.iloc[:validation_stop]
    X_test, y_test = X.iloc[test_start:], y.iloc[test_start:]
    validation_baseline = _metric_set(y_validation, X_validation["Close"])
    test_baseline = _metric_set(y_test, X_test["Close"])

    candidate_names = list(build_model_candidates())
    evaluation = {name: {"validation": None, "walk_forward_folds": [], "test": None}
                  for name in candidate_names}
    for name, estimator in build_model_candidates().items():
        estimator.fit(X_train, y_train)
        evaluation[name]["validation"] = _metric_set(y_validation, estimator.predict(X_validation))

    splitter = TimeSeriesSplit(n_splits=n_splits, gap=1)
    aggregate = {name: [] for name in candidate_names}
    fold_reports = []
    for fold_no, (train_indices, test_indices) in enumerate(splitter.split(X_development), start=1):
        X_fold_train, X_fold_test = X_development.iloc[train_indices], X_development.iloc[test_indices]
        y_fold_train, y_fold_test = y_development.iloc[train_indices], y_development.iloc[test_indices]
        fold_train_targets = target_dates.iloc[train_indices]
        fold_test_targets = target_dates.iloc[test_indices]
        if fold_train_targets.max() >= X_fold_test.index.min():
            raise ValueError("Walk-forward target dates overlap the next fold's feature dates")
        baseline = _metric_set(y_fold_test, X_fold_test["Close"])
        fold = {"fold": fold_no, "train_sample_count": len(X_fold_train),
                "test_sample_count": len(X_fold_test), "purge_gap_samples": 1,
                "train": _date_range(X_fold_train.index, fold_train_targets),
                "test": _date_range(X_fold_test.index, fold_test_targets),
                "baseline": baseline, "models": {}}
        for name, estimator in build_model_candidates().items():
            estimator.fit(X_fold_train, y_fold_train)
            metrics = _metric_set(y_fold_test, estimator.predict(X_fold_test))
            fold["models"][name] = metrics
            evaluation[name]["walk_forward_folds"].append(metrics)
            aggregate[name].append(metrics["mae"])
        fold_reports.append(fold)

    # The test set is kept out of selection. All algorithms are reported on it
    # for transparent comparison after candidate ranking has been determined.
    test_metrics = {}
    for name, estimator in build_model_candidates().items():
        estimator.fit(X_development, y_development)
        metrics = _metric_set(y_test, estimator.predict(X_test))
        evaluation[name]["test"] = metrics
        test_metrics[name] = metrics

    baseline_fold_maes = [fold["baseline"]["mae"] for fold in fold_reports]
    eligible = []
    required_wins = int(np.ceil(n_splits * REQUIRED_WALK_FORWARD_WIN_FRACTION))
    for name in candidate_names:
        fold_maes = aggregate[name]
        wins = sum(model_mae < fold["baseline"]["mae"]
                   for model_mae, fold in zip(fold_maes, fold_reports))
        mean_mae = float(np.mean(fold_maes))
        fixed_val = evaluation[name]["validation"]["mae"] < validation_baseline["mae"]
        holdout = evaluation[name]["test"]["mae"] < test_baseline["mae"]
        evaluation[name]["walk_forward_summary"] = {
            "mean_mae": mean_mae,
            "mean_rmse": float(np.mean([f["rmse"] for f in evaluation[name]["walk_forward_folds"]])),
            "mean_r2": float(np.mean([f["r2"] for f in evaluation[name]["walk_forward_folds"] if f["r2"] is not None])),
            "folds_beating_baseline": wins,
            "fold_count": n_splits,
            "required_wins": required_wins,
            "beats_fixed_validation_baseline": fixed_val,
            "beats_test_baseline": holdout,
            "improvement_over_baseline_percent": _improvement(mean_mae, float(np.mean(baseline_fold_maes))),
        }
        evaluation[name]["validation_improvement_over_baseline_percent"] = _improvement(
            evaluation[name]["validation"]["mae"], validation_baseline["mae"])
        evaluation[name]["test_improvement_over_baseline_percent"] = _improvement(
            evaluation[name]["test"]["mae"], test_baseline["mae"])
        if wins >= required_wins and mean_mae < float(np.mean(baseline_fold_maes)) and fixed_val and holdout:
            eligible.append(name)
    ranking = sorted(candidate_names, key=lambda name: evaluation[name]["walk_forward_summary"]["mean_mae"])
    selected = min(eligible, key=lambda name: evaluation[name]["walk_forward_summary"]["mean_mae"]) if eligible else ranking[0]
    approved = selected in eligible
    final_estimator = build_model_candidates()[selected]
    final_estimator.fit(X_development, y_development)
    improvement = _improvement(evaluation[selected]["walk_forward_summary"]["mean_mae"],
                               float(np.mean(baseline_fold_maes)))
    reason = (f"approved: beats persistence across {evaluation[selected]['walk_forward_summary']['folds_beating_baseline']}/{n_splits} "
              "walk-forward folds, fixed validation, and holdout test"
              if approved else
              f"rejected: no candidate met the baseline rule; best observed candidate {selected} "
              f"improved walk-forward MAE by {improvement:.2f}% and beat baseline on "
              f"{evaluation[selected]['walk_forward_summary']['folds_beating_baseline']}/{n_splits} folds")
    payload = X.copy()
    payload["Target"] = y
    payload["Target_Date"] = target_dates.astype(str)
    fingerprint = hashlib.sha256(pd.util.hash_pandas_object(payload, index=True).values.tobytes()).hexdigest()
    report = {
        "status": "approved" if approved else "rejected",
        "selection_reason": reason,
        "selected_model": selected,
        "approved": approved,
        "target": TARGET_DEFINITION,
        "pipeline_version": PIPELINE_VERSION,
        "feature_schema": list(FEATURE_COLUMNS),
        "sample_count": n,
        "dataset_sha256": fingerprint,
        "runtime_versions": {"pandas": pd.__version__, "scikit_learn": sklearn.__version__},
        "model_configurations": model_configurations(),
        "split": {
            "method": "chronological 60/20/20 with one purged sample at each boundary",
            "train": _date_range(X_train.index, target_dates.iloc[:train_stop]),
            "validation": _date_range(X_validation.index, target_dates.iloc[validation_start:validation_stop]),
            "test": _date_range(X_test.index, target_dates.iloc[test_start:]),
            "train_sample_count": len(X_train), "validation_sample_count": len(X_validation),
            "test_sample_count": len(X_test), "purged_samples": 2,
        },
        "baseline": {"prediction": "current_close", "validation": validation_baseline,
                     "test": test_baseline,
                     "walk_forward_mean_mae": float(np.mean(baseline_fold_maes))},
        "models": evaluation,
        "walk_forward_folds": fold_reports,
        "training_started_at_utc": started_at,
    }
    return report, final_estimator
