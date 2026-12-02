from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base


class PredictionHistory(Base):
    __tablename__ = "prediction_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    symbol: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    latest_close: Mapped[float] = mapped_column(Float, nullable=False)
    predicted_close: Mapped[float] = mapped_column(Float, nullable=False)
    predicted_change_percent: Mapped[float] = mapped_column(Float, nullable=False)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    model_beats_baseline: Mapped[bool] = mapped_column(Boolean, nullable=False)
    model_validation_mae: Mapped[float] = mapped_column(Float, nullable=False)
    baseline_validation_mae: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
