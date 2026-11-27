
from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "StockIQ Backend",
        "version": "1.0.0",
    }
