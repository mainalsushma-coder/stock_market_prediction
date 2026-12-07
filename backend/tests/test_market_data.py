from datetime import date

import pandas as pd
import pytest
import requests

from apps.models.market_candle import MarketCandle
from apps.models.market_data_update import MarketDataUpdate
from apps.models.stock import Stock
from apps.services.market_data import (
    backfill_stock_history, fetch_stock_history, normalize_and_validate_candles, persist_candles,
    update_stock_history,
)
from ml_engine.providers import upstox_client


def bars():
    return [
        ["2025-01-02T00:00:00+05:30", 100, 112, 98, 108, 1000, 0],
        ["2025-01-01T00:00:00+05:30", 95, 105, 90, 100, 900, 0],
    ]


def test_provider_success_empty_malformed_http_and_missing_token(monkeypatch):
    monkeypatch.setattr(upstox_client, "ENV_PATH", "missing-test-env")
    monkeypatch.setattr(upstox_client, "load_dotenv", lambda *_a, **_k: False)
    monkeypatch.delenv("UPSTOX_ACCESS_TOKEN", raising=False)
    with pytest.raises(ValueError, match="token"):
        upstox_client.fetch_historical_data("NSE_EQ|key", "2025-01-01", "2025-01-02")

    monkeypatch.setenv("UPSTOX_ACCESS_TOKEN", "test-token")

    class Response:
        def __init__(self, payload=None, error=None):
            self.payload, self.error = payload, error
            self.status_code = 200
        def raise_for_status(self):
            if self.error:
                raise self.error
        def json(self):
            return self.payload

    monkeypatch.setattr(upstox_client.requests, "get", lambda *a, **k: Response({"data": {"candles": bars()}}))
    assert len(upstox_client.fetch_historical_data("NSE_EQ|key", "2025-01-01", "2025-01-02")) == 2
    monkeypatch.setattr(upstox_client.requests, "get", lambda *a, **k: Response({"data": {"candles": []}}))
    with pytest.raises(ValueError, match="no historical"):
        upstox_client.fetch_historical_data("NSE_EQ|key", "2025-01-01", "2025-01-02")
    monkeypatch.setattr(upstox_client.requests, "get", lambda *a, **k: Response([]))
    with pytest.raises(ValueError, match="JSON object"):
        upstox_client.fetch_historical_data("NSE_EQ|key", "2025-01-01", "2025-01-02")
    from ml_engine.providers.upstox_client import UpstoxAuthenticationError, UpstoxRateLimitError
    monkeypatch.setattr(upstox_client.requests, "get", lambda *a, **k: type("Limited", (), {"status_code": 429})())
    with pytest.raises(UpstoxRateLimitError):
        upstox_client.fetch_historical_data("NSE_EQ|key", "2025-01-01", "2025-01-02")
    monkeypatch.setattr(upstox_client.requests, "get", lambda *a, **k: type("Unauthorized", (), {"status_code": 401})())
    with pytest.raises(UpstoxAuthenticationError):
        upstox_client.fetch_historical_data("NSE_EQ|key", "2025-01-01", "2025-01-02")
    monkeypatch.setattr(upstox_client.requests, "get", lambda *a, **k: Response(error=requests.HTTPError("offline")))
    with pytest.raises(requests.HTTPError):
        upstox_client.fetch_historical_data("NSE_EQ|key", "2025-01-01", "2025-01-02")


def test_validation_order_timezone_and_invalid_data():
    frame = normalize_and_validate_candles(bars(), "tcs", date(2025, 1, 1), date(2025, 1, 2))
    assert list(frame.Date.dt.date) == [date(2025, 1, 1), date(2025, 1, 2)]
    assert list(frame.Symbol.unique()) == ["TCS"]
    with pytest.raises(ValueError, match="OHLC"):
        normalize_and_validate_candles([["2025-01-01", 100, 90, 95, 98, 4, 0]], "TCS", date(2025, 1, 1), date(2025, 1, 1))
    with pytest.raises(ValueError, match="negative"):
        normalize_and_validate_candles([["2025-01-01", 100, 110, 90, 105, -1, 0]], "TCS", date(2025, 1, 1), date(2025, 1, 1))
    dup = bars() + [bars()[0]]
    with pytest.raises(ValueError, match="duplicate"):
        normalize_and_validate_candles(dup, "TCS", date(2025, 1, 1), date(2025, 1, 2))
    with pytest.raises(ValueError, match="outside"):
        normalize_and_validate_candles(bars(), "TCS", date(2025, 1, 2), date(2025, 1, 2))
    with pytest.raises(ValueError, match="no historical"):
        normalize_and_validate_candles([], "TCS", date(2025, 1, 1), date(2025, 1, 2))


def test_persistence_duplicate_upsert_correction_and_rollback(seeded_db):
    stock = seeded_db.query(__import__("apps.models.stock", fromlist=["Stock"]).Stock).filter_by(symbol="TCS").one()
    first = normalize_and_validate_candles(bars(), "TCS", date(2025, 1, 1), date(2025, 1, 2))
    assert persist_candles(seeded_db, stock, first) == 2
    seeded_db.commit()
    assert persist_candles(seeded_db, stock, first) == 0
    corrected = first.copy()
    corrected.loc[corrected.Date.dt.date == date(2025, 1, 1), "Close"] = 101
    assert persist_candles(seeded_db, stock, corrected) == 0
    seeded_db.commit()
    stored = seeded_db.query(MarketCandle).filter_by(stock_id=stock.id, market_date=date(2025, 1, 1)).one()
    assert float(stored.close) == 101
    invalid = corrected.copy()
    invalid.loc[0, "Volume"] = -2
    with pytest.raises(ValueError):
        persist_candles(seeded_db, stock, invalid)
    assert seeded_db.query(MarketCandle).count() == 2


def test_incremental_update_and_provider_failure_tracking(seeded_db, monkeypatch):
    import apps.services.market_data as service
    monkeypatch.setattr(service, "get_upstox_stock_data", lambda **kw: normalize_and_validate_candles(
        [[f"{kw['from_date']}T00:00:00+05:30", 100, 110, 90, 105, 100, 0]],
        "TCS", date.fromisoformat(kw["from_date"]), date.fromisoformat(kw["to_date"])))
    one = update_stock_history(seeded_db, "TCS", to_date=date(2025, 1, 1), initial_from=date(2025, 1, 1))
    assert one.status == "success" and one.records_received == 1 and one.records_inserted == 1
    second = update_stock_history(seeded_db, "TCS", to_date=date(2025, 1, 2), initial_from=date(2025, 1, 1))
    assert second.requested_from == date(2025, 1, 2) and second.records_inserted == 1
    noop = update_stock_history(seeded_db, "TCS", to_date=date(2025, 1, 2), initial_from=date(2025, 1, 1))
    assert noop.status == "no_data_needed"
    monkeypatch.setattr(service, "get_upstox_stock_data", lambda **_kw: (_ for _ in ()).throw(RuntimeError("provider offline")))
    with pytest.raises(RuntimeError):
        update_stock_history(seeded_db, "TCS", to_date=date(2025, 1, 5), initial_from=date(2025, 1, 1))
    failed = seeded_db.query(MarketDataUpdate).filter_by(stock_id=one.stock_id, status="failed").one()
    assert failed.completed_at is not None and "offline" not in failed.error_message


def test_active_stock_batch_isolates_failure_and_reports_per_stock_data(seeded_db, monkeypatch):
    import apps.services.market_data as service
    def provider(**kw):
        if kw["symbol"] == "INFY":
            raise RuntimeError("isolated provider error")
        day = kw["from_date"]
        return normalize_and_validate_candles(
            [[f"{day}T00:00:00+05:30", 100, 110, 90, 105, 100, 0]],
            kw["symbol"], date.fromisoformat(kw["from_date"]), date.fromisoformat(kw["to_date"]),
        )
    monkeypatch.setattr(service, "get_upstox_stock_data", provider)
    results = service.update_active_stocks(seeded_db, to_date=date(2025, 1, 2), initial_from=date(2025, 1, 1))
    assert {row["symbol"] for row in results} == {"RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK"}
    assert next(row for row in results if row["symbol"] == "INFY")["status"] == "failed"
    stocks = seeded_db.query(Stock).all()
    counts = {stock.symbol: seeded_db.query(MarketCandle).filter_by(stock_id=stock.id).count() for stock in stocks}
    assert counts == {"RELIANCE": 1, "TCS": 1, "INFY": 0, "HDFCBANK": 1, "ICICIBANK": 1}
    ranges = {stock.symbol: (seeded_db.query(MarketCandle).filter_by(stock_id=stock.id).order_by(MarketCandle.market_date).first().market_date
                             if counts[stock.symbol] else None,
                             seeded_db.query(MarketCandle).filter_by(stock_id=stock.id).order_by(MarketCandle.market_date.desc()).first().market_date
                             if counts[stock.symbol] else None)
              for stock in stocks}
    assert ranges == {"RELIANCE": (date(2025, 1, 1), date(2025, 1, 1)), "TCS": (date(2025, 1, 1), date(2025, 1, 1)),
                      "INFY": (None, None), "HDFCBANK": (date(2025, 1, 1), date(2025, 1, 1)),
                      "ICICIBANK": (date(2025, 1, 1), date(2025, 1, 1))}


def test_unresolved_and_provider_call_uses_registry_key(seeded_db, monkeypatch):
    import apps.services.market_data as service
    from apps.services.stock_registry import update_stock_metadata
    update_stock_metadata(seeded_db, "INFY", instrument_key=None, availability_status="pending", availability_reason="key pending")
    seeded_db.commit()
    with pytest.raises(ValueError, match="key pending"):
        fetch_stock_history(seeded_db, "INFY", date(2025, 1, 1), date(2025, 1, 2))
    seen = {}
    monkeypatch.setattr(service, "get_upstox_stock_data", lambda **kw: (seen.update(kw) or normalize_and_validate_candles(bars(), "TCS", date(2025, 1, 1), date(2025, 1, 2))))
    fetch_stock_history(seeded_db, " tcs ", date(2025, 1, 1), date(2025, 1, 2))
    assert seen["instrument_key"] == "NSE_EQ|INE467B01029"


def test_backward_backfill_stops_before_existing_and_does_not_overwrite(seeded_db, monkeypatch):
    import apps.services.market_data as service
    stock = seeded_db.query(Stock).filter_by(symbol="TCS").one()
    seeded_db.add(MarketCandle(stock_id=stock.id, market_date=date(2025, 1, 2), open=100,
                               high=110, low=90, close=105, volume=1000))
    seeded_db.commit()
    calls = []
    def provider(**kw):
        calls.append(kw)
        return normalize_and_validate_candles(
            [[f"{kw['from_date']}T00:00:00+05:30", 90, 105, 88, 100, 500, 0]],
            "TCS", date.fromisoformat(kw["from_date"]), date.fromisoformat(kw["to_date"]),
        )
    monkeypatch.setattr(service, "get_upstox_stock_data", provider)
    attempts = backfill_stock_history(seeded_db, "TCS", from_date=date(2025, 1, 1), to_date=date(2025, 1, 3))
    assert len(attempts) == 1 and attempts[0].status == "success"
    assert calls[0]["to_date"] == "2025-01-01"
    stored = seeded_db.query(MarketCandle).filter_by(stock_id=stock.id).order_by(MarketCandle.market_date).all()
    assert [row.market_date for row in stored] == [date(2025, 1, 1), date(2025, 1, 2)]
    assert float(stored[1].close) == 105
    repeated = backfill_stock_history(seeded_db, "TCS", from_date=date(2025, 1, 1), to_date=date(2025, 1, 3))
    assert repeated[0].status == "no_data_needed"
    assert seeded_db.query(MarketCandle).filter_by(stock_id=stock.id).count() == 2
