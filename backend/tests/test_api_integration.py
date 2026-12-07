from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from apps.db.base import Base
from apps.db.database import get_db
from apps.models import MarketCandle, Stock  # noqa: F401
from apps.services.stock_registry import register_stock
from main import app


@pytest.fixture
def api_client(monkeypatch):
    # Isolated in-memory SQLite; this fixture never connects to backend/stockiq.db.
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = factory()
    for symbol, company, key in (
        ("RELIANCE", "Reliance Industries Limited", "NSE_EQ|INE002A01018"),
        ("TCS", "Tata Consultancy Services Limited", "NSE_EQ|INE467B01029"),
        ("INFY", "Infosys Limited", "NSE_EQ|INE009A01021"),
        ("HDFCBANK", "HDFC Bank Limited", "NSE_EQ|INE040A01034"),
        ("ICICIBANK", "ICICI Bank Limited", "NSE_EQ|INE090A01021"),
    ):
        register_stock(session, symbol=symbol, company_name=company, exchange="NSE", instrument_key=key)
    session.commit()
    import apps.services.market_data as market_data

    class PresentArtifact:
        def is_file(self):
            return True

    monkeypatch.setattr(market_data, "MODEL_PATH", PresentArtifact())
    monkeypatch.setattr(market_data, "METADATA_PATH", PresentArtifact())
    app.dependency_overrides[get_db] = lambda: session
    try:
        with TestClient(app) as client:
            yield client, session
    finally:
        app.dependency_overrides.pop(get_db, None)
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_live_api_contracts_for_all_supported_stocks(api_client):
    client, _ = api_client
    listing = client.get("/api/v1/stocks")
    assert listing.status_code == 200
    assert {row["symbol"] for row in listing.json()} == {"RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK"}
    for symbol in ("RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK"):
        detail = client.get(f"/api/v1/stocks/{symbol}")
        assert detail.status_code == 200
        assert detail.json()["symbol"] == symbol
        assert detail.json()["prediction_available"] is (symbol == "RELIANCE")
        assert client.get(f"/api/v1/stocks/{symbol}/data-status").status_code == 200
        assert client.get(f"/api/v1/stocks/{symbol}/history").json()["candles"] == []
        assert client.get(f"/api/v1/stocks/{symbol}/indicators").json() == []
        assert client.get(f"/api/v1/stocks/{symbol}/performance").status_code == 200
        assert client.get(f"/api/v1/stocks/{symbol}/predictions/history").json() == []
    assert client.get("/api/v1/health").json()["status"] == "healthy"
    assert client.get("/api/v1/ready").status_code == 200
    assert client.get("/api/v1/performance").status_code == 200
    assert client.get("/api/v1/predictions/history").json() == []


def test_history_indicators_empty_optional_fields_and_input_errors(api_client):
    client, session = api_client
    assert client.get("/api/v1/stocks/UNKNOWN").status_code == 404
    assert client.get("/api/v1/stocks/TCS/history?from_date=2026-12-05&to_date=2026-12-01").status_code == 422
    assert client.get("/api/v1/stocks/TCS/indicators?rsi_period=1").status_code == 422
    info = client.get("/api/v1/stocks/TCS").json()
    assert info["latest_close"] is None and info["active_model_version"] is None
    stock = session.query(Stock).filter_by(symbol="TCS").one()
    latest = date.today()
    session.add(MarketCandle(stock_id=stock.id, market_date=latest, open=100, high=105, low=98, close=102.5, volume=1000))
    session.commit()
    history = client.get(f"/api/v1/stocks/TCS/history?from_date={latest}&to_date={latest}").json()
    assert history["count"] == 1 and history["candles"][0]["close"] == 102.5


def test_model_unavailable_and_prediction_history_query_validation(api_client):
    client, _ = api_client
    prediction = client.post("/api/v1/stocks/TCS/prediction")
    assert prediction.status_code == 503
    assert prediction.json()["detail"]["code"] == "model_unavailable"
    retrieved = client.get("/api/v1/stocks/TCS/prediction")
    assert retrieved.status_code == 404
    assert client.get("/api/v1/predictions/history").json() == []
    assert client.get("/api/v1/predictions/history?limit=0").status_code == 422


def test_readiness_reports_database_failure_without_leaking_details(api_client):
    client, _ = api_client
    original_dependency = app.dependency_overrides[get_db]

    class FailedSession:
        def execute(self, _statement):
            raise RuntimeError("private database connection string")

    app.dependency_overrides[get_db] = lambda: FailedSession()
    try:
        response = client.get("/api/v1/ready")
        assert response.status_code == 503
        assert response.json() == {
            "detail": {"status": "not_ready", "dependencies": {"database": "unavailable"}},
        }
        assert "private database connection string" not in response.text
    finally:
        app.dependency_overrides[get_db] = original_dependency

