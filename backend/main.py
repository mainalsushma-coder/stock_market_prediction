
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

if __package__:
    from .apps.api.v1.router import api_router
    from .apps.db.base import Base
    from .apps.db.database import engine
    from .apps.models import prediction as _prediction_model
    from .apps.models import stock as _stock_model
else:
    from apps.api.v1.router import api_router
    from apps.db.base import Base
    from apps.db.database import engine
    from apps.models import prediction as _prediction_model
    from apps.models import stock as _stock_model


@asynccontextmanager
async def lifespan(_app):
    Base.metadata.create_all(bind=engine)
    yield

app = FastAPI(
    title="StockIQ API",
    description="Stock Market Prediction and Intelligence Platform",
    version="1.0.0",
    lifespan=lifespan,
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=['http://localhost:5173', 'http://127.0.0.1:5173'],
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
