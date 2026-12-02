from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from requests.exceptions import RequestException
from sqlalchemy import desc
from sqlalchemy.orm import Session

from ....db.database import get_db
from ....models.prediction import PredictionHistory
from ....schemas.stocks import (
    HistoryResponse,
    PredictionHistoryItem,
    PredictionResponse,
    StockInfo,
    StockSearchResult,
)
from ....services.market_data import fetch_history, search_stocks, stock_info
from ml_engine.prediction import predict_next_close


router = APIRouter()


def _unsupported_symbol(symbol):
    raise HTTPException(status_code=404, detail=f"Unsupported stock symbol: {symbol}")


@router.get("/stocks/search", response_model=list[StockSearchResult])
def search_stock_symbols(query: str = Query(default="", max_length=80)):
    return search_stocks(query)


@router.get("/stocks/{symbol}", response_model=StockInfo)
def get_stock_information(symbol: str):
    try:
        return stock_info(symbol)
    except KeyError:
        _unsupported_symbol(symbol)


@router.get("/stocks/{symbol}/history", response_model=HistoryResponse)
def get_stock_history(
    symbol: str,
    from_date: date | None = None,
    to_date: date | None = None,
):
    end_date = to_date or date.today()
    start_date = from_date or end_date - timedelta(days=365)
    if start_date > end_date:
        raise HTTPException(status_code=422, detail="from_date must be on or before to_date")
    try:
        frame = fetch_history(symbol, start_date, end_date)
    except KeyError:
        _unsupported_symbol(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=f"Stock data unavailable: {exc}") from exc
    except RequestException as exc:
        raise HTTPException(status_code=502, detail="Upstox history request failed") from exc

    candles = [
        {
            "date": row.Date.date(),
            "open": float(row.Open),
            "high": float(row.High),
            "low": float(row.Low),
            "close": float(row.Close),
            "volume": int(row.Volume),
        }
        for row in frame.itertuples(index=False)
    ]
    return {
        "symbol": symbol.strip().upper(),
        "from_date": start_date,
        "to_date": end_date,
        "count": len(candles),
        "candles": candles,
    }


@router.get("/stocks/{symbol}/prediction", response_model=PredictionResponse)
def predict_stock_close(symbol: str, db: Session = Depends(get_db)):
    try:
        info = stock_info(symbol)
    except KeyError:
        _unsupported_symbol(symbol)
    if not info["model_available"]:
        raise HTTPException(status_code=503, detail="Trained model is not available")

    end_date = date.today()
    try:
        history = fetch_history(symbol, date(2023, 1, 1), end_date)
        prediction = predict_next_close(history, symbol=info["symbol"])
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=f"Prediction could not be generated: {exc}") from exc
    except RequestException as exc:
        raise HTTPException(status_code=502, detail="Upstox history request failed") from exc

    validation = prediction["validation"]
    record_values = {
        "latest_close": prediction["latest_close"],
        "predicted_close": prediction["predicted_next_close"],
        "predicted_change_percent": prediction["predicted_change_percent"],
        "model_beats_baseline": prediction["model_beats_baseline"],
        "model_validation_mae": validation["model_mean_mae"],
        "baseline_validation_mae": validation["baseline_mean_mae"],
    }
    try:
        record = db.query(PredictionHistory).filter_by(
            symbol=prediction["symbol"],
            as_of_date=date.fromisoformat(prediction["as_of_date"]),
            model_name=prediction["model_name"],
        ).one_or_none()
        if record is None:
            record = PredictionHistory(
                symbol=prediction["symbol"],
                as_of_date=date.fromisoformat(prediction["as_of_date"]),
                model_name=prediction["model_name"],
                **record_values,
            )
            db.add(record)
        else:
            for field, value in record_values.items():
                setattr(record, field, value)
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Prediction history could not be saved") from exc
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
