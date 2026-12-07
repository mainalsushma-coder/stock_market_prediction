
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from ....db.database import get_db

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "StockIQ Backend",
        "version": "1.0.0",
    }


@router.get("/ready")
def readiness_check(db: Session = Depends(get_db)):
    """Report whether the API can serve requests that depend on its database."""
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        logger.error("Database readiness check failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail={"status": "not_ready", "dependencies": {"database": "unavailable"}},
        ) from exc
    return {"status": "ready", "dependencies": {"database": "available"}}
