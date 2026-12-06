from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Lasso, LinearRegression, Ridge

import ml_engine.multistock as pipeline
from apps.models.market_candle import MarketCandle
from apps.models.model_registry import ModelRegistry
from apps.models.stock import Stock
from apps.services.predictions import save_prediction
from ml_engine.multistock import FEATURE_COLUMNS, evaluate_stock, engineer_features
from ml_engine.multistock_inference import ModelUnavailableError, predict_stock
from ml_engine.multistock_registry import ModelArtifactError, load_registered_model, register_model_version


def synthetic_stock(symbol="TCS", count=260):
    """Deterministic synthetic fixture for unit tests only; never market data."""
    dates = pd.bdate_range("2022-01-03", periods=count)
    close = 100 + np.arange(count) * 0.12 + 2 * np.sin(np.arange(count) / 8)
    return pd.DataFrame({
        "Date": dates, "Open": close - 0.3, "High": close + 1.2,
        "Low": close - 1.1, "Close": close, "Volume": 100000 + np.arange(count),
        "Symbol": symbol,
    })


def test_features_are_causal_sorted_and_target_next_observed_day():
    source = synthetic_stock(count=16).drop(index=[4, 5]).reset_index(drop=True)
    source = source.sample(frac=1, random_state=2).reset_index(drop=True)
    engineered = engineer_features(source, symbol="TCS")
    assert engineered["Date"].is_monotonic_increasing
    assert engineered.loc[0, "Daily_Return"] != engineered.loc[0, "Daily_Return"]
    assert engineered.loc[:8, "SMA_10"].isna().all()
    assert pd.isna(engineered.iloc[-1]["Target"])
    assert engineered.iloc[0]["Target_Date"] == engineered.iloc[1]["Date"]

    changed = source.copy()
    future_date = pd.Timestamp(engineered.iloc[10]["Date"])
    changed.loc[changed["Date"] == future_date, ["Open", "High", "Low", "Close", "Volume"]] = [
        500, 520, 480, 510, 900000,
    ]
    altered = engineer_features(changed, symbol="TCS")
    previous_date = engineered.iloc[9]["Date"]
    before = engineered.loc[engineered.Date == previous_date, FEATURE_COLUMNS].reset_index(drop=True)
    after = altered.loc[altered.Date == previous_date, FEATURE_COLUMNS].reset_index(drop=True)
    pd.testing.assert_frame_equal(before, after)
    target_row = altered.loc[altered.Date == previous_date].iloc[0]
    assert target_row["Target"] == 510
    assert target_row["Target_Date"] == future_date


def test_feature_pipeline_rejects_mixed_symbols():
    frame = synthetic_stock(count=15)
    frame.loc[0, "Symbol"] = "INFY"
    with pytest.raises(ValueError, match="one stock"):
        engineer_features(frame)


def test_chronological_training_reports_all_models_baseline_and_purged_ranges(monkeypatch):
    monkeypatch.setattr(pipeline, "build_model_candidates", lambda: {
        "Linear Regression": LinearRegression(),
        "Ridge Regression": Ridge(alpha=1.0),
        "Lasso Regression": Lasso(alpha=0.1, max_iter=10000),
        "Random Forest": RandomForestRegressor(n_estimators=8, max_depth=3, random_state=7, n_jobs=1),
    })
    report, estimator = evaluate_stock(synthetic_stock(), n_splits=3, minimum_samples=100)
    assert report["status"] in {"approved", "rejected"}
    assert set(report["models"]) == {"Linear Regression", "Ridge Regression", "Lasso Regression", "Random Forest"}
    assert "mae" in report["baseline"]["validation"] and "r2" in report["baseline"]["test"]
    assert len(report["walk_forward_folds"]) == 3
    train = report["split"]["train"]["feature_dates"]
    validation = report["split"]["validation"]["feature_dates"]
    test = report["split"]["test"]["feature_dates"]
    assert train[1] < validation[0] < test[0]
    assert report["split"]["purged_samples"] == 2
    assert estimator is not None


def test_insufficient_history_is_never_trained():
    report, estimator = evaluate_stock(synthetic_stock(count=20))
    assert report["status"] == "insufficient_data"
    assert estimator is None


def _registry_report(approved=True):
    return {
        "approved": approved,
        "selected_model": "Linear Regression",
        "selection_reason": "unit test approval decision",
        "target": "next_observed_trading_session_close",
        "training_started_at_utc": "2026-01-01T00:00:00+00:00",
        "baseline": {"validation": {"mae": 2.0, "rmse": 3.0}, "walk_forward_mean_mae": 2.0},
        "models": {"Linear Regression": {
            "validation": {"mae": 1.0, "rmse": 2.0, "r2": 0.5},
            "walk_forward_summary": {"mean_mae": 1.0, "mean_rmse": 2.0},
            "test": {"mae": 1.0, "rmse": 2.0, "r2": 0.5},
        }},
    }


def test_versioned_artifacts_active_selection_and_safe_loading(seeded_db, tmp_path):
    stock = seeded_db.query(Stock).filter_by(symbol="TCS").one()
    estimator = LinearRegression().fit(pd.DataFrame([[0] * 8, [1] * 8], columns=FEATURE_COLUMNS), [10, 11])
    first = register_model_version(seeded_db, stock, estimator, _registry_report(), artifact_root=tmp_path)
    old_artifact = tmp_path / first.artifact_path
    assert old_artifact.is_file() and first.is_active and first.validation_status == "approved"
    loaded, metadata = load_registered_model(first, artifact_root=tmp_path)
    assert metadata["symbol"] == "TCS" and metadata["feature_schema"] == FEATURE_COLUMNS
    assert loaded.predict(pd.DataFrame([[0] * 8], columns=FEATURE_COLUMNS))[0] == pytest.approx(10)

    second = register_model_version(seeded_db, stock, estimator, _registry_report(), artifact_root=tmp_path)
    assert second.version != first.version and second.is_active
    assert not seeded_db.get(ModelRegistry, first.id).is_active
    assert old_artifact.is_file()

    rejected = register_model_version(seeded_db, stock, estimator, _registry_report(False), artifact_root=tmp_path)
    assert rejected.validation_status == "rejected" and not rejected.is_active
    assert seeded_db.get(ModelRegistry, second.id).is_active


def test_model_loader_rejects_missing_corrupt_and_incompatible_artifacts(seeded_db, tmp_path):
    stock = seeded_db.query(Stock).filter_by(symbol="INFY").one()
    estimator = LinearRegression().fit(pd.DataFrame([[0] * 8, [1] * 8], columns=FEATURE_COLUMNS), [10, 11])
    row = register_model_version(seeded_db, stock, estimator, _registry_report(), artifact_root=tmp_path)
    (tmp_path / row.artifact_path).write_bytes(b"corrupt")
    with pytest.raises(ModelArtifactError, match="corrupted"):
        load_registered_model(row, artifact_root=tmp_path)

    row.artifact_path = "../outside.joblib"
    with pytest.raises(ModelArtifactError, match="safe relative"):
        load_registered_model(row, artifact_root=tmp_path)


def test_registry_inference_is_stock_specific_and_persistence_idempotent(seeded_db, tmp_path, monkeypatch):
    import ml_engine.multistock_inference as inference
    monkeypatch.setattr(inference, "load_registered_model",
                        lambda row: load_registered_model(row, artifact_root=tmp_path))
    stock = seeded_db.query(Stock).filter_by(symbol="TCS").one()
    candles = synthetic_stock("TCS", 18)
    for row in candles.itertuples(index=False):
        day = row.Date.date()
        close = float(row.Close)
        seeded_db.add(MarketCandle(stock_id=stock.id, market_date=day, open=float(row.Open),
                                   high=float(row.High), low=float(row.Low), close=close, volume=int(row.Volume)))
    seeded_db.commit()
    estimator = LinearRegression().fit(pd.DataFrame([[0] * 8, [1] * 8], columns=FEATURE_COLUMNS), [100, 101])
    registry = register_model_version(seeded_db, stock, estimator, _registry_report(), artifact_root=tmp_path)
    prediction = predict_stock(seeded_db, "tcs")
    assert prediction["symbol"] == "TCS" and prediction["model_version"] == registry.version
    assert prediction["as_of_date"] == candles.iloc[-1].Date.date()
    saved = save_prediction(seeded_db, prediction)
    again = save_prediction(seeded_db, prediction)
    assert saved.id == again.id
    assert seeded_db.query(__import__("apps.models.prediction", fromlist=["PredictionHistory"]).PredictionHistory).filter_by(
        stock_id=stock.id, as_of_date=prediction["as_of_date"], model_version=registry.version).count() == 1
    with pytest.raises(ModelUnavailableError):
        predict_stock(seeded_db, "INFY")
