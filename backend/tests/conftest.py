import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from apps.db.base import Base
from apps.models import MarketCandle, MarketDataUpdate, ModelRegistry, PredictionHistory, Stock, WatchlistEntry  # noqa: F401
from apps.services.stock_registry import register_stock


@pytest.fixture
def db_session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = factory()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def seeded_db(db_session):
    rows = (
        ("RELIANCE", "Reliance Industries Limited", "NSE_EQ|INE002A01018"),
        ("TCS", "Tata Consultancy Services Limited", "NSE_EQ|INE467B01029"),
        ("INFY", "Infosys Limited", "NSE_EQ|INE009A01021"),
        ("HDFCBANK", "HDFC Bank Limited", "NSE_EQ|INE040A01034"),
        ("ICICIBANK", "ICICI Bank Limited", "NSE_EQ|INE090A01021"),
    )
    for symbol, company, key in rows:
        register_stock(db_session, symbol=symbol, company_name=company, exchange="NSE", instrument_key=key)
    db_session.commit()
    return db_session
