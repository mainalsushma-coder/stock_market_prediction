from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, Numeric, String, text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base


class PredictionHistory(Base):
    __tablename__ = "prediction_history"
    __table_args__ = (Index(
        "uq_prediction_stock_date_version",
        "stock_id", "as_of_date", "model_version", unique=True,
        sqlite_where=text("stock_id IS NOT NULL AND model_version IS NOT NULL"),
    ),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    symbol: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    latest_close: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False)
    predicted_close: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False)
    predicted_change_percent: Mapped[float] = mapped_column(Float, nullable=False)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    model_beats_baseline: Mapped[bool] = mapped_column(Boolean, nullable=False)
    model_validation_mae: Mapped[float] = mapped_column(Float, nullable=False)
    baseline_validation_mae: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    stock_id: Mapped[int | None] = mapped_column(ForeignKey("stocks.id", name="fk_prediction_stock"), nullable=True, index=True)
    model_registry_id: Mapped[int | None] = mapped_column(ForeignKey("model_registry.id", name="fk_prediction_model"), nullable=True, index=True)
    model_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    target_market_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    actual_close: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    signed_error: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    absolute_error: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    percentage_error: Mapped[float | None] = mapped_column(Numeric(12, 6), nullable=True)
    actual_return_percent: Mapped[float | None] = mapped_column(Numeric(12, 6), nullable=True)
    predicted_return_percent: Mapped[float | None] = mapped_column(Numeric(12, 6), nullable=True)
    direction_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    reconciliation_status: Mapped[str] = mapped_column(String(24), nullable=False, default="legacy_unlinked", index=True)
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
