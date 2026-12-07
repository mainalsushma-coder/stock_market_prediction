from datetime import date, datetime, timedelta, timezone
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from requests.exceptions import RequestException
from requests.exceptions import Timeout as RequestTimeout
from ml_engine.providers.upstox_client import UpstoxAuthenticationError, UpstoxRateLimitError
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ....db.database import get_db
from ....models.prediction import PredictionHistory
from ....models.market_candle import MarketCandle
from ....models.model_registry import ModelRegistry
from ....schemas.stocks import (
    HistoryResponse,
    PredictionHistoryItem,
    PredictionResponse,
    StockInfo,
    StockSearchResult,
    PerformanceMetrics,
    IndicatorHistoryItem,
    StockDataStatus,
)
from ....services.market_data import StockUnresolvedError, fetch_history, search_stocks, stock_data_status, stock_info
from ....services.stock_registry import get_all_active_stocks, get_stock_by_symbol
from ....services.predictions import save_prediction
from ....services.intelligence import indicator_history, prediction_history, realized_performance
from ml_engine.multistock_inference import ModelUnavailableError, get_active_model, predict_stock as predict_registered_stock
from ml_engine.prediction import predict_next_close


router = APIRouter()
logger = logging.getLogger(__name__)


def _raise_provider_error(exc: RequestException):
    if isinstance(exc, RequestTimeout):
        raise HTTPException(status_code=504, detail="Upstox history request timed out") from exc
    if isinstance(exc, UpstoxRateLimitError):
        raise HTTPException(status_code=503, detail="Upstox is temporarily rate limiting market data") from exc
    if isinstance(exc, UpstoxAuthenticationError):
        raise HTTPException(status_code=502, detail="Upstox authentication is unavailable") from exc
    raise HTTPException(status_code=502, detail="Upstox history request failed") from exc


def _unsupported_symbol(symbol):
    raise HTTPException(status_code=404, detail=f"Unsupported stock symbol: {symbol}")


@router.get("/stocks/search", response_model=list[StockSearchResult])
def search_stock_symbols(query: str = Query(default="", max_length=80), db: Session = Depends(get_db)):
    return search_stocks(db, query)


@router.get("/stocks", response_model=list[StockInfo])
def list_stocks(db: Session = Depends(get_db)):
    return [stock_info(db, item.symbol) for item in get_all_active_stocks(db)]


@router.get("/stocks/{symbol}", response_model=StockInfo)
def get_stock_information(symbol: str, db: Session = Depends(get_db)):
    try:
        result = stock_info(db, symbol)
    except KeyError:
        _unsupported_symbol(symbol)
    return result


@router.get("/stocks/{symbol}/data-status", response_model=StockDataStatus)
def get_stock_data_status(symbol: str, db: Session = Depends(get_db)):
    try:
        return stock_data_status(db, symbol)
    except KeyError:
        _unsupported_symbol(symbol)


@router.get("/stocks/{symbol}/history", response_model=HistoryResponse)
def get_stock_history(
    symbol: str,
    from_date: date | None = None,
    to_date: date | None = None,
    db: Session = Depends(get_db),
):
    end_date = to_date or date.today()
    start_date = from_date or end_date - timedelta(days=365)
    if start_date > end_date:
        raise HTTPException(status_code=422, detail="from_date must be on or before to_date")
    try:
        stock = get_stock_by_symbol(db, symbol)
        if not stock.instrument_key:
            raise StockUnresolvedError(stock.availability_reason or "Stock instrument is unresolved")
        frame = db.query(MarketCandle).filter(
            MarketCandle.stock_id == stock.id,
            MarketCandle.market_date >= start_date,
            MarketCandle.market_date <= end_date,
        ).order_by(MarketCandle.market_date).all()
    except StockUnresolvedError as exc:
        raise HTTPException(status_code=503, detail=f"Stock data is unresolved: {exc}") from exc
    except KeyError:
        _unsupported_symbol(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=f"Stock data unavailable: {exc}") from exc
    except RequestException as exc:
        _raise_provider_error(exc)

    candles = [{"date": row.market_date, "open": float(row.open), "high": float(row.high),
                "low": float(row.low), "close": float(row.close), "volume": int(row.volume)} for row in frame]
    return {
        "symbol": symbol.strip().upper(),
        "from_date": start_date,
        "to_date": end_date,
        "count": len(candles),
        "candles": candles,
    }


@router.get("/stocks/{symbol}/prediction", response_model=PredictionHistoryItem)
def get_latest_stock_prediction(symbol: str, db: Session = Depends(get_db)):
    """Return the latest persisted forecast without running inference."""
    try:
        stock = get_stock_by_symbol(db, symbol)
    except KeyError:
        _unsupported_symbol(symbol)
    record = db.execute(select(PredictionHistory).where(
        PredictionHistory.stock_id == stock.id,
    ).order_by(desc(PredictionHistory.created_at)).limit(1)).scalar_one_or_none()
    if record is None:
        raise HTTPException(status_code=404, detail="No saved prediction is available for this stock")
    return record


@router.post("/stocks/{symbol}/prediction", response_model=PredictionResponse)
def generate_stock_prediction(symbol: str, db: Session = Depends(get_db)):
    """Generate and persist one forecast for the current stock/model/as-of date."""
    try:
        stock = get_stock_by_symbol(db, symbol)
    except KeyError:
        _unsupported_symbol(symbol)
    model_row = db.execute(select(ModelRegistry).where(
        ModelRegistry.stock_id == stock.id, ModelRegistry.is_active.is_(True),
        ModelRegistry.validation_status == "approved",
    )).scalar_one_or_none()
    try:
        if model_row is not None:
            prediction = predict_registered_stock(db, stock.symbol)
        elif stock.symbol == "RELIANCE" and stock_info(db, stock.symbol)["model_available"]:
            # Compatibility path for the existing RELIANCE artifact only.
            # It is explicitly labelled legacy and is never selected for other stocks.
            history = fetch_history(stock.symbol, date(2023, 1, 1), date.today(), db=db)
            legacy = predict_next_close(history, symbol=stock.symbol)
            prediction = {
                **legacy,
                "company_name": stock.company_name,
                "model_version": "legacy",
                "model_registry_id": None,
                "prediction_date": date.fromisoformat(legacy["as_of_date"]),
                "forecast_created_at": datetime.now(timezone.utc),
                "target_market_date": None,
                "stock_id": stock.id,
                "status": "legacy_experimental",
            }
        else:
            reason = "No approved active model is registered for this stock"
            raise ModelUnavailableError(stock.symbol, reason)
        prediction["stock_id"] = stock.id
        if isinstance(prediction.get("as_of_date"), str):
            prediction["as_of_date"] = date.fromisoformat(prediction["as_of_date"])
        saved = save_prediction(db, prediction)
        prediction["id"] = saved.id
    except ValueError as exc:
        if isinstance(exc, ModelUnavailableError):
            raise HTTPException(status_code=503, detail={
                "code": "model_unavailable", "symbol": stock.symbol, "reason": exc.reason,
            }) from exc
        logger.error("Prediction generation failed for %s (%s)", stock.symbol, type(exc).__name__)
        raise HTTPException(status_code=502, detail="Prediction could not be generated") from exc
    except RequestException as exc:
        _raise_provider_error(exc)
    except Exception as exc:
        logger.error("Prediction generation or persistence failed for %s (%s)", stock.symbol, type(exc).__name__)
        db.rollback()
        raise HTTPException(status_code=500, detail="Prediction could not be saved or generated") from exc

    return prediction


@router.get("/predictions/history", response_model=list[PredictionHistoryItem])
def get_prediction_history(
    symbol: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    query = db.query(PredictionHistory)
    if symbol:
        query = query.filter(PredictionHistory.symbol == symbol.strip().upper())
    return query.order_by(desc(PredictionHistory.created_at)).limit(limit).all()


@router.get("/stocks/{symbol}/indicators", response_model=list[IndicatorHistoryItem])
def get_stock_indicators(
    symbol: str,
    from_date: date | None = None,
    to_date: date | None = None,
    rsi_period: int = Query(default=14, ge=2, le=100),
    macd_fast: int = Query(default=12, ge=2, le=100),
    macd_slow: int = Query(default=26, ge=3, le=200),
    macd_signal: int = Query(default=9, ge=2, le=100),
    bollinger_period: int = Query(default=20, ge=2, le=200),
    bollinger_std: float = Query(default=2.0, ge=0.5, le=4.0),
    volume_period: int = Query(default=20, ge=2, le=200),
    db: Session = Depends(get_db),
):
    end = to_date or date.today()
    start = from_date or end - timedelta(days=365)
    if start > end:
        raise HTTPException(status_code=422, detail="from_date must be on or before to_date")
    try:
        return indicator_history(db, symbol, start, end, rsi_period=rsi_period,
                                 macd_fast=macd_fast, macd_slow=macd_slow, macd_signal=macd_signal,
                                 bollinger_period=bollinger_period, bollinger_std=bollinger_std,
                                 volume_period=volume_period)
    except KeyError:
        _unsupported_symbol(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/stocks/{symbol}/performance", response_model=PerformanceMetrics)
def get_stock_performance(symbol: str, model_version: str | None = None, db: Session = Depends(get_db)):
    try:
        get_stock_by_symbol(db, symbol)
    except KeyError:
        _unsupported_symbol(symbol)
    return realized_performance(db, symbol=symbol, model_version=model_version)


@router.get("/performance", response_model=PerformanceMetrics)
def get_global_performance(model_version: str | None = None, db: Session = Depends(get_db)):
    return realized_performance(db, model_version=model_version)


@router.get("/stocks/{symbol}/predictions/history", response_model=list[PredictionHistoryItem])
def get_stock_prediction_history(
    symbol: str, limit: int = Query(default=50, ge=1, le=200), db: Session = Depends(get_db),
):
    try:
        return prediction_history(db, symbol, limit)
    except KeyError:
        _unsupported_symbol(symbol)
