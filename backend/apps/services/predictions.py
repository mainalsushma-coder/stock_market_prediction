"""Idempotent persistence for registry-versioned forecasts."""

from sqlalchemy import select, text
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from ..models.prediction import PredictionHistory


def save_prediction(db: Session, prediction: dict) -> PredictionHistory:
    values = {
        "symbol": prediction["symbol"],
        "as_of_date": prediction["as_of_date"],
        "latest_close": prediction["latest_close"],
        "predicted_close": prediction["predicted_next_close"],
        "predicted_change_percent": prediction["predicted_change_percent"],
        "model_name": prediction["model_name"],
        "model_beats_baseline": prediction["model_beats_baseline"],
        "model_validation_mae": prediction["validation"]["model_mean_mae"],
        "baseline_validation_mae": prediction["validation"]["baseline_mean_mae"],
        "stock_id": prediction["stock_id"],
        "model_registry_id": prediction.get("model_registry_id"),
        "model_version": prediction["model_version"],
        "target_market_date": prediction.get("target_market_date"),
        "reconciliation_status": "pending_target",
    }
    try:
        statement = sqlite_insert(PredictionHistory).values(**values).on_conflict_do_nothing(
            index_elements=["stock_id", "as_of_date", "model_version"],
            index_where=text("stock_id IS NOT NULL AND model_version IS NOT NULL"),
        )
        db.execute(statement)
        record = db.execute(select(PredictionHistory).where(
            PredictionHistory.stock_id == prediction["stock_id"],
            PredictionHistory.as_of_date == prediction["as_of_date"],
            PredictionHistory.model_version == prediction["model_version"],
        )).scalar_one()
        db.commit()
        db.refresh(record)
        return record
    except Exception:
        db.rollback()
        raise
