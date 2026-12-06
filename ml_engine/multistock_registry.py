"""Safe versioned persistence and loading for multi-stock model artifacts."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import uuid

import joblib
from sqlalchemy import select
from sqlalchemy.orm import Session

from ml_engine.multistock import FEATURE_COLUMNS, PIPELINE_VERSION

try:
    from backend.apps.models.model_registry import ModelRegistry
    from backend.apps.models.stock import Stock
except ModuleNotFoundError:
    from apps.models.model_registry import ModelRegistry
    from apps.models.stock import Stock


ARTIFACT_ROOT = Path(__file__).resolve().parent / "models"
VERSION_ROOT = ARTIFACT_ROOT / "stock_versions"


class ModelArtifactError(ValueError):
    """A registered model artifact is missing, unsafe, or incompatible."""


def _safe_artifact_path(root: Path, relative: str) -> Path:
    candidate = Path(relative)
    if candidate.is_absolute() or ".." in candidate.parts or ":" in relative:
        raise ModelArtifactError("Model artifact path is not a safe relative path")
    resolved_root = root.resolve()
    resolved = (resolved_root / candidate).resolve()
    if not resolved.is_relative_to(resolved_root):
        raise ModelArtifactError("Model artifact path escapes the model root")
    return resolved


def register_model_version(db: Session, stock: Stock, estimator, report: dict, *,
                           artifact_root: Path | None = None) -> ModelRegistry:
    """Write a new immutable version, then register it transactionally."""
    root = Path(artifact_root or ARTIFACT_ROOT).resolve()
    symbol = stock.symbol.strip().upper()
    if not re.fullmatch(r"[A-Z0-9]+", symbol):
        raise ValueError("Stock symbol contains characters unsafe for an artifact directory")
    version = datetime.now(timezone.utc).strftime("v1-%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
    relative_dir = Path("stock_versions") / symbol / version
    version_dir = root / relative_dir
    version_dir.mkdir(parents=True, exist_ok=False)
    artifact_rel = (relative_dir / "model.joblib").as_posix()
    metadata_rel = (relative_dir / "metadata.json").as_posix()
    artifact_path = _safe_artifact_path(root, artifact_rel)
    metadata_path = _safe_artifact_path(root, metadata_rel)
    artifact_tmp = artifact_path.with_suffix(".joblib.tmp")
    metadata_tmp = metadata_path.with_suffix(".json.tmp")

    status = "approved" if report.get("approved") else "rejected"
    algorithm = report["selected_model"]
    training_started = datetime.fromisoformat(report["training_started_at_utc"]).astimezone(timezone.utc).replace(tzinfo=None)
    trained_at = datetime.now(timezone.utc).replace(tzinfo=None)
    metadata = {
        "symbol": symbol,
        "company_name": stock.company_name,
        "version": version,
        "algorithm": algorithm,
        "pipeline_version": PIPELINE_VERSION,
        "feature_schema": list(FEATURE_COLUMNS),
        "target": report["target"],
        "validation_status": status,
        "selection_reason": report["selection_reason"],
        "artifact_path": artifact_rel,
        "training_started_at_utc": report["training_started_at_utc"],
        "trained_at_utc": trained_at.replace(tzinfo=timezone.utc).isoformat(),
        "evaluation": report,
    }
    try:
        joblib.dump(estimator, artifact_tmp)
        artifact_tmp.replace(artifact_path)
        metadata_tmp.write_text(json.dumps(metadata, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
        metadata_tmp.replace(metadata_path)
    except Exception:
        # Leave no half-written files in this new, uniquely versioned directory.
        for path in (artifact_tmp, metadata_tmp, artifact_path, metadata_path):
            path.unlink(missing_ok=True)
        raise

    model = ModelRegistry(
        stock_id=stock.id,
        version=version,
        algorithm=algorithm,
        artifact_path=artifact_rel,
        metadata_path=metadata_rel,
        feature_schema=list(FEATURE_COLUMNS),
        training_started_at=training_started,
        trained_at=trained_at,
        validation_status=status,
        selection_reason=report["selection_reason"],
        is_active=False,
    )
    try:
        if status == "approved":
            for active in db.execute(select(ModelRegistry).where(
                ModelRegistry.stock_id == stock.id, ModelRegistry.is_active.is_(True))).scalars():
                active.is_active = False
            db.flush()
            model.is_active = True
        db.add(model)
        db.commit()
        db.refresh(model)
        return model
    except Exception:
        db.rollback()
        # The unique artifact remains as an orphan for audit/recovery; it is
        # never used unless a registry row references it.
        raise


def load_registered_model(registry_row: ModelRegistry, *, artifact_root: Path | None = None):
    root = Path(artifact_root or ARTIFACT_ROOT).resolve()
    model_path = _safe_artifact_path(root, registry_row.artifact_path)
    metadata_path = _safe_artifact_path(root, registry_row.metadata_path)
    if not model_path.is_file() or not metadata_path.is_file():
        raise ModelArtifactError("Registered model artifact or metadata file is missing")
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        estimator = joblib.load(model_path)
    except Exception as exc:
        raise ModelArtifactError("Registered model artifact is corrupted or unreadable") from exc
    if metadata.get("version") != registry_row.version:
        raise ModelArtifactError("Model metadata version does not match the registry")
    if metadata.get("symbol") is None or metadata.get("algorithm") != registry_row.algorithm:
        raise ModelArtifactError("Model metadata does not match its registry record")
    if metadata.get("feature_schema") != registry_row.feature_schema or registry_row.feature_schema != FEATURE_COLUMNS:
        raise ModelArtifactError("Model feature schema is incompatible with this inference pipeline")
    if metadata.get("pipeline_version") != PIPELINE_VERSION:
        raise ModelArtifactError("Model pipeline version is incompatible with this inference pipeline")
    return estimator, metadata
