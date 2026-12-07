
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

if __package__:
    from .apps.api.v1.router import api_router
else:
    from apps.api.v1.router import api_router

app = FastAPI(
    title="StockIQ API",
    description="Stock Market Prediction and Intelligence Platform",
    version="1.0.0",
)


cors_origins = [origin.strip() for origin in os.getenv(
    "STOCKIQ_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
).split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=['*'],
    allow_headers=['*'],
)

@app.get("/")
async def root():
    return {
        "message": "Welcome to StockIQ API",
        "status": "running",
    }


app.include_router(
    api_router,
    prefix="/api/v1",
)
