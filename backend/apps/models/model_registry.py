from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base


class ModelRegistry(Base):
    __tablename__ = "model_registry"
    __table_args__ = (
        UniqueConstraint("stock_id", "version", name="uq_model_stock_version"),
        CheckConstraint("is_active = 0 OR validation_status = 'approved'", name="ck_active_model_approved"),
        CheckConstraint("validation_status IN ('candidate', 'approved', 'rejected')", name="ck_model_validation_status"),
        CheckConstraint("substr(artifact_path, 1, 1) NOT IN ('/', char(92)) AND instr(artifact_path, '..') = 0 AND instr(artifact_path, ':') = 0", name="ck_model_artifact_relative"),
        CheckConstraint("substr(metadata_path, 1, 1) NOT IN ('/', char(92)) AND instr(metadata_path, '..') = 0 AND instr(metadata_path, ':') = 0", name="ck_model_metadata_relative"),
        Index("uq_one_active_model_per_stock", "stock_id", unique=True, sqlite_where=text("is_active = 1")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    stock_id: Mapped[int] = mapped_column(ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(80), nullable=False)
    algorithm: Mapped[str] = mapped_column(String(80), nullable=False)
    artifact_path: Mapped[str] = mapped_column(String(300), nullable=False)
    metadata_path: Mapped[str] = mapped_column(String(300), nullable=False)
    feature_schema: Mapped[list] = mapped_column(JSON, nullable=False)
    training_started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    trained_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    validation_status: Mapped[str] = mapped_column(String(24), nullable=False, default="candidate", index=True)
    selection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
