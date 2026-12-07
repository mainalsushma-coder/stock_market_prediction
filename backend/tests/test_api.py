from datetime import date, datetime

from fastapi import HTTPException

from apps.models.market_candle import MarketCandle
from apps.models.prediction import PredictionHistory
from apps.models.model_registry import ModelRegistry
from apps.models.stock import Stock
from apps.api.v1.endpoints.stocks import (generate_stock_prediction, get_latest_stock_prediction,
                                          get_stock_history, get_stock_information, list_stocks)
from apps.services.stock_registry import update_stock_metadata


def test_stock_api_registry_history_and_errors(seeded_db):
    stock = seeded_db.query(Stock).filter_by(symbol="TCS").one()
    seeded_db.add(MarketCandle(stock_id=stock.id, market_date=date(2025, 1, 2), open=100,
                               high=110, low=90, close=105, volume=1000))
    seeded_db.commit()
    update_stock_metadata(seeded_db, "INFY", instrument_key=None, availability_status="pending", availability_reason="not verified")
    seeded_db.commit()
    listed = list_stocks(seeded_db)
    assert {row["symbol"] for row in listed} == {"RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK"}
    assert get_stock_information("tcs", seeded_db)["instrument_key"] == "NSE_EQ|INE467B01029"
    history = get_stock_history("TCS", date(2025, 1, 1), date(2025, 1, 3), seeded_db)
    assert history["count"] == 1 and history["candles"][0]["date"] == date(2025, 1, 2)
    try:
        get_stock_information("UNKNOWN", seeded_db)
        assert False, "unsupported symbol should fail"
    except HTTPException as exc:
        assert exc.status_code == 404
    try:
        get_stock_history("INFY", date(2025, 1, 1), date(2025, 1, 3), seeded_db)
        assert False, "unresolved stock should fail"
    except HTTPException as exc:
        assert exc.status_code == 503


def test_prediction_api_rejects_missing_model_for_non_reliance(seeded_db):
    try:
        generate_stock_prediction("TCS", seeded_db)
        assert False, "stock without an approved model must be unavailable"
    except HTTPException as exc:
        assert exc.status_code == 503
        assert exc.detail["code"] == "model_unavailable"
        assert exc.detail["symbol"] == "TCS"


def test_reliance_legacy_prediction_contract_and_idempotent_save(seeded_db, monkeypatch):
    import apps.api.v1.endpoints.stocks as endpoint
    monkeypatch.setattr(endpoint, "fetch_history", lambda *_a, **_kw: object())
    monkeypatch.setattr(endpoint, "predict_next_close", lambda *_a, **_kw: {
        "symbol": "RELIANCE", "as_of_date": "2025-01-03", "latest_close": 100.0,
        "predicted_next_close": 101.0, "predicted_change_percent": 1.0,
        "model_name": "Lasso Regression", "model_beats_baseline": False,
        "validation": {"model_mean_mae": 2.0, "baseline_mean_mae": 1.0,
                       "model_mean_rmse": 3.0, "baseline_mean_rmse": 2.0},
        "training_date": "2024-12-01", "status": "experimental_estimate",
    })
    try:
        get_latest_stock_prediction("RELIANCE", seeded_db)
        assert False, "GET must not generate predictions"
    except HTTPException as exc:
        assert exc.status_code == 404
    assert seeded_db.query(PredictionHistory).filter_by(symbol="RELIANCE").count() == 0
    first = generate_stock_prediction("RELIANCE", seeded_db)
    second = generate_stock_prediction("RELIANCE", seeded_db)
    assert first["model_version"] == "legacy"
    assert first["status"] == "legacy_experimental"
    assert first["id"] == second["id"]
    stored = get_latest_stock_prediction("RELIANCE", seeded_db)
    assert stored.id == first["id"]
    rows = seeded_db.query(PredictionHistory).filter_by(symbol="RELIANCE", model_version="legacy").all()
    assert len(rows) == 1 and rows[0].stock_id is not None


def test_registered_prediction_api_uses_stock_model_version_and_saves_once(seeded_db, monkeypatch):
    import apps.api.v1.endpoints.stocks as endpoint
    stock = seeded_db.query(Stock).filter_by(symbol="TCS").one()
    registry = ModelRegistry(
        stock_id=stock.id, version="v-test-tcs", algorithm="Lasso Regression",
        artifact_path="stock_versions/TCS/v-test-tcs/model.joblib",
        metadata_path="stock_versions/TCS/v-test-tcs/metadata.json",
        feature_schema=["Open", "High", "Low", "Close", "Volume", "Daily_Return", "SMA_5", "SMA_10"],
        training_started_at=datetime(2026, 1, 1), trained_at=datetime(2026, 1, 2),
        validation_status="approved", selection_reason="test fixture", is_active=True,
    )
    seeded_db.add(registry)
    seeded_db.commit()
    monkeypatch.setattr(endpoint, "predict_registered_stock", lambda *_a, **_kw: {
        "symbol": "TCS", "company_name": stock.company_name, "stock_id": stock.id,
        "as_of_date": date(2025, 1, 3), "prediction_date": date(2025, 1, 3),
        "forecast_created_at": datetime(2025, 1, 3), "latest_close": 100.0,
        "predicted_next_close": 102.0, "predicted_change_percent": 2.0,
        "model_name": registry.algorithm, "model_version": registry.version,
        "model_registry_id": registry.id, "model_beats_baseline": True,
        "validation": {"model_mean_mae": 1.0, "baseline_mean_mae": 2.0,
                       "model_mean_rmse": 2.0, "baseline_mean_rmse": 3.0},
        "training_date": date(2026, 1, 2), "target_market_date": None,
        "status": "experimental_estimate",
    })
    first = generate_stock_prediction("TCS", seeded_db)
    second = generate_stock_prediction("TCS", seeded_db)
    assert first["model_version"] == "v-test-tcs" and first["id"] == second["id"]
    row = seeded_db.query(PredictionHistory).filter_by(stock_id=stock.id, model_version="v-test-tcs").one()
    assert row.model_registry_id == registry.id


def test_failed_registered_inference_leaves_no_prediction_history(seeded_db, monkeypatch):
    import apps.api.v1.endpoints.stocks as endpoint
    stock = seeded_db.query(Stock).filter_by(symbol="TCS").one()
    seeded_db.add(ModelRegistry(
        stock_id=stock.id, version="v-failing-tcs", algorithm="Lasso Regression",
        artifact_path="stock_versions/TCS/v-failing-tcs/model.joblib",
        metadata_path="stock_versions/TCS/v-failing-tcs/metadata.json",
        feature_schema=["Close"], training_started_at=datetime(2026, 1, 1),
        trained_at=datetime(2026, 1, 2), validation_status="approved",
        selection_reason="test fixture", is_active=True,
    ))
    seeded_db.commit()
    monkeypatch.setattr(endpoint, "predict_registered_stock", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("private failure details")))
    try:
        generate_stock_prediction("TCS", seeded_db)
        assert False, "inference failure must be reported"
    except HTTPException as exc:
        assert exc.status_code == 500
        assert "private failure details" not in str(exc.detail)
    assert seeded_db.query(PredictionHistory).filter_by(stock_id=stock.id).count() == 0
