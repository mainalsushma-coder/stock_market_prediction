
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base


class Stock(Base):

    __tablename__ = "stocks"
    __table_args__ = (
        UniqueConstraint("instrument_key", name="uq_stocks_instrument_key"),
        CheckConstraint("availability_status IN ('pending', 'available', 'unavailable')", name="ck_stock_availability_status"),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True
    )

    symbol: Mapped[str] = mapped_column(
        String(20),
        unique=True,
        nullable=False
    )

    company_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False
    )

    exchange: Mapped[str] = mapped_column(
        String(10),
        nullable=False
    )
    instrument_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    availability_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    availability_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
