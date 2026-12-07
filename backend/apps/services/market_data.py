"""Validated Upstox market data fetching and transactional candle updates."""

from datetime import date, datetime, timedelta
import logging
import numpy as np
import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from ml_engine.data_loader import get_upstox_stock_data
from ml_engine.prediction import METADATA_PATH, MODEL_PATH

from ..models.market_candle import MarketCandle
from ..models.market_data_update import MarketDataUpdate
from ..models.model_registry import ModelRegistry
from ..models.stock import Stock
from .stock_registry import get_stock_by_symbol

logger = logging.getLogger(__name__)


class StockUnresolvedError(ValueError):
    """The registry entry does not have a verified, usable instrument key."""


def stock_info(db: Session, symbol: str) -> dict:
    stock = get_stock_by_symbol(db, symbol)
    active_model = db.execute(select(ModelRegistry).where(
        ModelRegistry.stock_id == stock.id,
        ModelRegistry.validation_status == "approved",
        ModelRegistry.is_active.is_(True),
    )).scalar_one_or_none()
    legacy_available = (stock.symbol == "RELIANCE" and MODEL_PATH.is_file() and METADATA_PATH.is_file())
    latest_candle = db.execute(select(MarketCandle).where(
        MarketCandle.stock_id == stock.id,
    ).order_by(MarketCandle.market_date.desc()).limit(1)).scalar_one_or_none()
    candle_count = db.execute(select(func.count(MarketCandle.id)).where(
        MarketCandle.stock_id == stock.id,
    )).scalar_one()
    latest_date = latest_candle.market_date if latest_candle else None
    freshness = classify_data_freshness(latest_date)
    return {
        "symbol": stock.symbol,
        "company_name": stock.company_name,
        "exchange": stock.exchange,
        "instrument_key": stock.instrument_key,
        "availability_status": stock.availability_status,
        "availability_reason": stock.availability_reason,
        "model_available": bool(active_model or legacy_available),
        "prediction_available": bool(active_model or legacy_available),
        "active_model_version": active_model.version if active_model else ("legacy" if legacy_available else None),
        "latest_close": float(latest_candle.close) if latest_candle else None,
        "latest_candle_date": latest_date,
        "historical_data_available": candle_count > 0,
        "historical_candle_count": candle_count,
        "data_freshness": freshness,
    }


def classify_data_freshness(latest_date: date | None, *, today: date | None = None) -> str:
    """Classify stored daily history by calendar age (weekends/holidays included).

    `recent` allows four calendar days for weekends and short exchange closures;
    this describes persisted history only and never denotes a live quote.
    """
    if latest_date is None:
        return "unavailable"
    age_days = ((today or date.today()) - latest_date).days
    if age_days < 0:
        return "unknown"
    return "recent" if age_days <= 4 else "stale"


def stock_data_status(db: Session, symbol: str, *, today: date | None = None) -> dict:
    """Return stored candle/update metadata without contacting the market-data provider."""
    stock = get_stock_by_symbol(db, symbol)
    aggregates = db.execute(select(
        func.min(MarketCandle.market_date), func.max(MarketCandle.market_date), func.count(MarketCandle.id),
    ).where(MarketCandle.stock_id == stock.id)).one()
    first_date, latest_date, count = aggregates
    latest_candle = None
    if latest_date is not None:
        latest_candle = db.execute(select(MarketCandle).where(
            MarketCandle.stock_id == stock.id, MarketCandle.market_date == latest_date,
        )).scalar_one_or_none()
    attempt = db.execute(select(MarketDataUpdate).where(
        MarketDataUpdate.stock_id == stock.id,
    ).order_by(MarketDataUpdate.started_at.desc(), MarketDataUpdate.id.desc()).limit(1)).scalar_one_or_none()
    successful = db.execute(select(MarketDataUpdate).where(
        MarketDataUpdate.stock_id == stock.id,
        MarketDataUpdate.status == "success",
        MarketDataUpdate.completed_at.is_not(None),
    ).order_by(MarketDataUpdate.completed_at.desc(), MarketDataUpdate.id.desc()).limit(1)).scalar_one_or_none()
    return {
        "symbol": stock.symbol,
        "latest_close": float(latest_candle.close) if latest_candle else None,
        "latest_candle_date": latest_date,
        "total_candle_count": int(count or 0),
        "historical_coverage_start": first_date,
        "historical_coverage_end": latest_date,
        "historical_data_available": count > 0,
        "data_freshness": classify_data_freshness(latest_date, today=today),
        "last_update_status": attempt.status if attempt else None,
        "last_update_attempt_at": attempt.started_at if attempt else None,
        "last_update_completed_at": attempt.completed_at if attempt else None,
        "last_update_attempt": ({
            "status": attempt.status,
            "started_at": attempt.started_at,
            "completed_at": attempt.completed_at,
            "error_summary": ("Update failed; provider and server details are omitted."
                              if attempt.status == "failed" and attempt.error_message else None),
        } if attempt else None),
        "last_successful_update_at": successful.completed_at if successful else None,
        "error_summary": ("Update failed; provider and server details are omitted."
                          if attempt and attempt.status == "failed" and attempt.error_message else None),
        "data_source_type": "persisted_historical_candles",
        "live_quote_available": False,
    }


def search_stocks(db: Session, query: str = "") -> list[dict]:
    normalized = query.strip().upper()
    return [
        {key: value for key, value in stock_info(db, stock.symbol).items() if key != "instrument_key"}
        for stock in get_all_active_stocks(db)
        if not normalized or normalized in stock.symbol or normalized in stock.company_name.upper()
    ]


def get_all_active_stocks(db: Session) -> list[Stock]:
    from .stock_registry import get_all_active_stocks as registry_list
    return registry_list(db)


def normalize_and_validate_candles(candles, symbol: str, from_date: date, to_date: date) -> pd.DataFrame:
    """Convert Upstox's seven-field candle rows to validated daily OHLCV."""
    if from_date > to_date:
        raise ValueError("from_date must be on or before to_date")
    if isinstance(candles, pd.DataFrame):
        if candles.empty:
            raise ValueError("Upstox returned no historical candles")
        if not {"Date", "Open", "High", "Low", "Close", "Volume"}.issubset(candles.columns):
            raise ValueError("Upstox DataFrame is missing OHLCV fields")
        frame = candles.copy()
    elif not isinstance(candles, list) or not candles:
        raise ValueError("Upstox returned no historical candles")
    else:
        required = ("Date", "Open", "High", "Low", "Close", "Volume", "Open_Interest")
        if any(not isinstance(row, (list, tuple)) or len(row) != 7 for row in candles):
            raise ValueError("Upstox candle must contain timestamp, OHLC, volume, and open interest")
        frame = pd.DataFrame(candles, columns=required)
    dates = pd.to_datetime(frame["Date"], errors="coerce")
    if dates.isna().any():
        raise ValueError("Upstox candles contain invalid timestamps")
    # Upstox daily candles are exchange-local midnight; retain that displayed date.
    if dates.dt.tz is not None:
        dates = dates.dt.tz_localize(None)
    frame["Date"] = dates.dt.normalize()
    for col in ("Open", "High", "Low", "Close", "Volume"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    values = frame[["Open", "High", "Low", "Close", "Volume"]].to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("Upstox candles contain invalid numeric values")
    if frame["Date"].duplicated().any():
        raise ValueError("Upstox candles contain duplicate dates")
    if ((frame["Date"].dt.date < from_date) | (frame["Date"].dt.date > to_date)).any():
        raise ValueError("Upstox returned candles outside the requested date range")
    prices = frame[["Open", "High", "Low", "Close"]]
    if (prices <= 0).any().any() or (frame["Volume"] < 0).any():
        raise ValueError("OHLC prices must be positive and volume cannot be negative")
    if (frame["Volume"] % 1 != 0).any():
        raise ValueError("Trading volume must be a whole number")
    invalid_ohlc = ((frame["High"] < prices[["Open", "Close", "Low"]].max(axis=1)) |
                    (frame["Low"] > prices[["Open", "Close", "High"]].min(axis=1)))
    if invalid_ohlc.any():
        raise ValueError("Upstox candle has invalid OHLC relationships")
    frame["Symbol"] = symbol.strip().upper()
    return frame.sort_values("Date").reset_index(drop=True)


def fetch_stock_history(db: Session, symbol: str, from_date: date, to_date: date) -> pd.DataFrame:
    stock = get_stock_by_symbol(db, symbol)
    if not stock.instrument_key:
        raise StockUnresolvedError(stock.availability_reason or f"No verified instrument key for {stock.symbol}")
    if from_date > to_date:
        raise ValueError("from_date must be on or before to_date")
    candles = get_upstox_stock_data(
        instrument_key=stock.instrument_key,
        symbol=stock.symbol,
        from_date=from_date.isoformat(),
        to_date=to_date.isoformat(),
    )
    return normalize_and_validate_candles(candles, stock.symbol, from_date, to_date)


def persist_candles(db: Session, stock: Stock, candles: pd.DataFrame) -> int:
    """Atomic upsert. Provider corrections replace OHLCV for the same stock/date."""
    if candles.empty:
        return 0
    try:
        candles = normalize_and_validate_candles(
            candles, stock.symbol, min(pd.Timestamp(value).date() for value in candles["Date"]),
            max(pd.Timestamp(value).date() for value in candles["Date"]),
        )
    except Exception:
        db.rollback()
        raise
    records = []
    for row in candles.itertuples(index=False):
        market_date = row.Date.date() if isinstance(row.Date, datetime) else pd.Timestamp(row.Date).date()
        records.append({"stock_id": stock.id, "market_date": market_date, "open": float(row.Open),
                        "high": float(row.High), "low": float(row.Low), "close": float(row.Close),
                        "volume": int(row.Volume)})
    if not records:
        return 0
    dates = [record["market_date"] for record in records]
    existing = set(db.execute(select(MarketCandle.market_date).where(
        MarketCandle.stock_id == stock.id, MarketCandle.market_date.in_(dates))).scalars())
    statement = sqlite_insert(MarketCandle).values(records)
    statement = statement.on_conflict_do_update(
        index_elements=["stock_id", "market_date"],
        set_={"open": statement.excluded.open, "high": statement.excluded.high,
              "low": statement.excluded.low, "close": statement.excluded.close,
              "volume": statement.excluded.volume, "updated_at": datetime.utcnow()},
    )
    try:
        db.execute(statement)
        return sum(record["market_date"] not in existing for record in records)
    except Exception:
        db.rollback()
        raise


def update_stock_history(db: Session, symbol: str, *, to_date: date | None = None,
                         initial_from: date = date(2020, 1, 1)) -> MarketDataUpdate:
    stock = get_stock_by_symbol(db, symbol)
    end = to_date or date.today()
    latest = db.execute(select(func.max(MarketCandle.market_date)).where(MarketCandle.stock_id == stock.id)).scalar_one()
    start = initial_from if latest is None else latest + timedelta(days=1)
    attempt = MarketDataUpdate(stock_id=stock.id, requested_from=start, requested_to=end,
                               status="running", records_received=0, records_inserted=0)
    db.add(attempt)
    db.commit()
    db.refresh(attempt)
    received = 0
    try:
        if start > end:
            attempt.status = "no_data_needed"
            attempt.completed_at = datetime.utcnow()
            db.commit()
            return attempt
        candles = fetch_stock_history(db, stock.symbol, start, end)
        received = len(candles)
        attempt.records_received = received
        inserted = persist_candles(db, stock, candles)
        attempt.records_inserted = inserted
        attempt.status = "success"
        attempt.completed_at = datetime.utcnow()
        db.commit()
        db.refresh(attempt)
        return attempt
    except Exception as exc:
        logger.error("Market data update failed for %s (%s)", stock.symbol, type(exc).__name__)
        db.rollback()
        attempt = db.get(MarketDataUpdate, attempt.id)
        attempt.status = "failed"
        attempt.records_received = received
        attempt.records_inserted = 0
        attempt.error_message = "Market data provider request failed; details are available in server diagnostics."
        attempt.completed_at = datetime.utcnow()
        db.commit()
        raise


def backfill_stock_history(db: Session, symbol: str, *, from_date: date = date(2020, 1, 1),
                           to_date: date | None = None, max_request_days: int = 3652) -> list[MarketDataUpdate]:
    """Fetch older daily history without changing any candle already stored.

    Upstox V3 permits up to a decade per daily request. Requests are chunked
    below that ceiling and stop before the earliest existing market date.
    """
    stock = get_stock_by_symbol(db, symbol)
    end = to_date or date.today()
    if from_date > end:
        raise ValueError("from_date must be on or before to_date")
    if max_request_days <= 0 or max_request_days >= 3653:
        raise ValueError("max_request_days must be between 1 and 3652")
    earliest = db.execute(select(func.min(MarketCandle.market_date)).where(
        MarketCandle.stock_id == stock.id)).scalar_one()
    end_before_existing = min(end, earliest - timedelta(days=1)) if earliest else end
    if from_date > end_before_existing:
        attempt = MarketDataUpdate(stock_id=stock.id, requested_from=from_date,
                                   requested_to=end_before_existing, status="no_data_needed",
                                   records_received=0, records_inserted=0,
                                   completed_at=datetime.utcnow())
        db.add(attempt)
        db.commit()
        db.refresh(attempt)
        return [attempt]

    attempts = []
    cursor = from_date
    while cursor <= end_before_existing:
        chunk_end = min(end_before_existing, cursor + timedelta(days=max_request_days))
        attempt = MarketDataUpdate(stock_id=stock.id, requested_from=cursor, requested_to=chunk_end,
                                   status="running", records_received=0, records_inserted=0)
        db.add(attempt)
        db.commit()
        db.refresh(attempt)
        received = 0
        try:
            frame = fetch_stock_history(db, stock.symbol, cursor, chunk_end)
            received = len(frame)
            # A sparse older history can have holes before its first date.
            # Keep those existing values authoritative even in a race.
            present = set(db.execute(select(MarketCandle.market_date).where(
                MarketCandle.stock_id == stock.id,
                MarketCandle.market_date.in_([pd.Timestamp(value).date() for value in frame["Date"]]),
            )).scalars()) if not frame.empty else set()
            new_frame = frame.loc[~frame["Date"].dt.date.isin(present)].copy()
            attempt.records_received = received
            attempt.records_inserted = persist_candles(db, stock, new_frame)
            attempt.status = "success"
            attempt.completed_at = datetime.utcnow()
            db.commit()
            db.refresh(attempt)
            attempts.append(attempt)
        except Exception as exc:
            logger.error("Market data backfill failed for %s (%s)", stock.symbol, type(exc).__name__)
            db.rollback()
            attempt = db.get(MarketDataUpdate, attempt.id)
            attempt.status = "failed"
            attempt.records_received = received
            attempt.records_inserted = 0
            attempt.error_message = "Market data provider request failed; details are available in server diagnostics."
            attempt.completed_at = datetime.utcnow()
            db.commit()
            raise
        cursor = chunk_end + timedelta(days=1)
    return attempts


def backfill_active_stocks(db: Session, *, from_date: date = date(2020, 1, 1),
                           to_date: date | None = None) -> list[dict]:
    outcomes = []
    for stock in get_all_active_stocks(db):
        try:
            attempts = backfill_stock_history(db, stock.symbol, from_date=from_date, to_date=to_date)
            outcomes.append({"symbol": stock.symbol,
                             "status": attempts[-1].status if attempts else "no_data_needed",
                             "records_received": sum(item.records_received for item in attempts),
                             "records_inserted": sum(item.records_inserted for item in attempts)})
        except Exception as exc:
            logger.error("Market data backfill failed for %s (%s)", stock.symbol, type(exc).__name__)
            outcomes.append({"symbol": stock.symbol, "status": "failed", "error": "Market data update failed."})
    return outcomes


def update_active_stocks(db: Session, *, to_date: date | None = None,
                         initial_from: date = date(2020, 1, 1)) -> list[dict]:
    outcomes = []
    for stock in get_all_active_stocks(db):
        try:
            attempt = update_stock_history(db, stock.symbol, to_date=to_date, initial_from=initial_from)
            outcomes.append({"symbol": stock.symbol, "status": attempt.status,
                             "records_received": attempt.records_received,
                             "records_inserted": attempt.records_inserted})
        except Exception as exc:  # keep other stock updates independent
            logger.error("Market data update failed for %s (%s)", stock.symbol, type(exc).__name__)
            outcomes.append({"symbol": stock.symbol, "status": "failed", "error": "Market data update failed."})
    return outcomes


def fetch_history(symbol: str, from_date: date, to_date: date, db: Session | None = None):
    """Compatibility wrapper retained for the legacy RELIANCE prediction route."""
    if db is None:
        from ..db.database import SessionLocal
        with SessionLocal() as session:
            return fetch_stock_history(session, symbol, from_date, to_date)
    return fetch_stock_history(db, symbol, from_date, to_date)
