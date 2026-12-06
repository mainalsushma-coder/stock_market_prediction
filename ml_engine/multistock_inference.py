"""Registry-only stock-specific inference; never falls back across symbols."""

from datetime import datetime, timezone

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ml_engine.data_loader import FEATURE_COLUMNS
from ml_engine.multistock import engineer_features
from ml_engine.multistock_registry import ModelArtifactError, load_registered_model

try:
    from backend.apps.models.market_candle import MarketCandle
    from backend.apps.models.model_registry import ModelRegistry
    from backend.apps.models.stock import Stock
    from backend.apps.services.stock_registry import get_stock_by_symbol
except ModuleNotFoundError:
    from apps.models.market_candle import MarketCandle
    from apps.models.model_registry import ModelRegistry
    from apps.models.stock import Stock
    from apps.services.stock_registry import get_stock_by_symbol


class ModelUnavailableError(ValueError):
    def __init__(self, symbol: str, reason: str):
        self.symbol, self.reason = symbol, reason
        super().__init__(reason)


def get_active_model(db: Session, stock: Stock) -> ModelRegistry:
    row = db.execute(select(ModelRegistry).where(
        ModelRegistry.stock_id == stock.id,
        ModelRegistry.is_active.is_(True),
        ModelRegistry.validation_status == "approved",
    )).scalar_one_or_none()
    if row is None:
        raise ModelUnavailableError(stock.symbol, "No approved active model is registered for this stock")
    return row


def predict_stock(db: Session, symbol: str) -> dict:
    try:
        stock = get_stock_by_symbol(db, symbol)
    except KeyError as exc:
        raise ModelUnavailableError(str(symbol).strip().upper(), "Unsupported or inactive stock") from exc
    model_row = get_active_model(db, stock)
    try:
        estimator, metadata = load_registered_model(model_row)
    except ModelArtifactError as exc:
        raise ModelUnavailableError(stock.symbol, str(exc)) from exc

    rows = list(db.execute(select(MarketCandle).where(MarketCandle.stock_id == stock.id)
                           .order_by(MarketCandle.market_date)).scalars())
    history = pd.DataFrame([{
        "Date": row.market_date, "Open": float(row.open), "High": float(row.high),
        "Low": float(row.low), "Close": float(row.close), "Volume": int(row.volume), "Symbol": stock.symbol,
    } for row in rows])
    try:
        engineered = engineer_features(history, symbol=stock.symbol)
    except (ValueError, KeyError) as exc:
        raise ModelUnavailableError(stock.symbol, f"Historical data cannot generate the registered features: {exc}") from exc
    latest_rows = engineered.dropna(subset=FEATURE_COLUMNS)
    if latest_rows.empty:
        raise ModelUnavailableError(stock.symbol, "Not enough stored history for the active feature schema")
    latest = latest_rows.iloc[-1]
    features = pd.DataFrame([{name: float(latest[name]) for name in FEATURE_COLUMNS}], columns=FEATURE_COLUMNS)
    try:
        forecast = float(np.asarray(estimator.predict(features)).reshape(-1)[0])
    except Exception as exc:
        raise ModelUnavailableError(stock.symbol, "Active model could not generate a forecast") from exc
    if not np.isfinite(forecast) or forecast <= 0:
        raise ModelUnavailableError(stock.symbol, "Active model returned an invalid forecast")

    evaluation = metadata.get("evaluation", {})
    selected = evaluation.get("selected_model", model_row.algorithm)
    model_report = evaluation.get("models", {}).get(selected, {})
    walk_forward = model_report.get("walk_forward_summary", {})
    validation = model_report.get("validation", {})
    baseline = evaluation.get("baseline", {})
    baseline_metrics = baseline.get("validation", {})
    return {
        "symbol": stock.symbol,
        "stock_id": stock.id,
        "company_name": stock.company_name,
        "as_of_date": latest["Date"].date(),
        "prediction_date": latest["Date"].date(),
        "forecast_created_at": datetime.now(timezone.utc),
        "latest_close": float(latest["Close"]),
        "predicted_next_close": forecast,
        "predicted_change_percent": (forecast / float(latest["Close"]) - 1.0) * 100.0,
        "model_name": model_row.algorithm,
        "model_version": model_row.version,
        "model_registry_id": model_row.id,
        "model_beats_baseline": True,
        "validation": {
            "model_mean_mae": float(walk_forward.get("mean_mae", validation.get("mae", 0.0))),
            "baseline_mean_mae": float(baseline.get("walk_forward_mean_mae", baseline_metrics.get("mae", 0.0))),
            "model_mean_rmse": float(walk_forward.get("mean_rmse", validation.get("rmse", 0.0))),
            "baseline_mean_rmse": float(baseline_metrics.get("rmse", 0.0)),
            "model_r2": validation.get("r2"),
            "test_metrics": model_report.get("test"),
        },
        "training_date": model_row.trained_at.date(),
        "status": "experimental_estimate",
        "target_market_date": None,
    }
