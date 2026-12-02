from datetime import date
from pathlib import Path

from ml_engine.data_loader import get_upstox_stock_data
from ml_engine.prediction import METADATA_PATH, MODEL_PATH


SUPPORTED_STOCKS = {
    "RELIANCE": {
        "symbol": "RELIANCE",
        "company_name": "Reliance Industries Limited",
        "exchange": "NSE",
        "instrument_key": "NSE_EQ|INE002A01018",
    },
}


def stock_info(symbol):
    normalized = str(symbol).strip().upper()
    if normalized not in SUPPORTED_STOCKS:
        raise KeyError(normalized)
    item = dict(SUPPORTED_STOCKS[normalized])
    item["model_available"] = Path(MODEL_PATH).is_file() and Path(METADATA_PATH).is_file()
    return item


def search_stocks(query):
    normalized = query.strip().upper()
    return [
        {key: value for key, value in item.items() if key != "instrument_key"}
        for symbol, item in SUPPORTED_STOCKS.items()
        if not normalized or normalized in symbol or normalized in item["company_name"].upper()
    ]


def fetch_history(symbol, from_date: date, to_date: date):
    item = stock_info(symbol)
    if from_date > to_date:
        raise ValueError("from_date must be on or before to_date")
    return get_upstox_stock_data(
        instrument_key=item["instrument_key"],
        symbol=item["symbol"],
        from_date=from_date.isoformat(),
        to_date=to_date.isoformat(),
    )
