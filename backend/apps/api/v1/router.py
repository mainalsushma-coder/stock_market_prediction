
from fastapi import APIRouter

from .endpoints import health, stocks

api_router = APIRouter()

api_router.include_router(
    health.router,
    tags=["Health"],
)

api_router.include_router(
    stocks.router,
    tags=["Stocks and Predictions"],
)
