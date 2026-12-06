"""Train and register independent stock models from persisted market candles."""

from __future__ import annotations

import argparse
import json
import pandas as pd
from sqlalchemy import select

from ml_engine.multistock import evaluate_stock
from ml_engine.multistock_registry import register_model_version

try:
    from backend.apps.db.database import SessionLocal
    from backend.apps.models.market_candle import MarketCandle
    from backend.apps.models.stock import Stock
except ModuleNotFoundError:
    from apps.db.database import SessionLocal
    from apps.models.market_candle import MarketCandle
    from apps.models.stock import Stock


TARGET_SYMBOLS = ("RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK")


def train_registered_stocks(symbols: tuple[str, ...] | list[str] = TARGET_SYMBOLS) -> list[dict]:
    results = []
    with SessionLocal() as db:
        for raw_symbol in symbols:
            symbol = raw_symbol.strip().upper()
            try:
                stock = db.execute(select(Stock).where(Stock.symbol == symbol, Stock.is_enabled.is_(True))).scalar_one_or_none()
                if stock is None:
                    results.append({"symbol": symbol, "status": "unavailable", "reason": "not in active stock registry"})
                    continue
                candles = list(db.execute(select(MarketCandle).where(MarketCandle.stock_id == stock.id)
                                          .order_by(MarketCandle.market_date)).scalars())
                if len(candles) >= 1:
                    source_range = [str(candles[0].market_date), str(candles[-1].market_date)]
                else:
                    source_range = None
                frame = pd.DataFrame([{
                    "Date": candle.market_date, "Open": float(candle.open), "High": float(candle.high),
                    "Low": float(candle.low), "Close": float(candle.close), "Volume": int(candle.volume),
                    "Symbol": stock.symbol,
                } for candle in candles])
                report, estimator = evaluate_stock(frame)
                report["persisted_candle_count"] = len(candles)
                report["persisted_candle_date_range"] = source_range
                if estimator is None:
                    results.append({"symbol": symbol, **report, "candle_count": len(candles)})
                    continue
                model_row = register_model_version(db, stock, estimator, report)
                results.append({"symbol": symbol, "status": model_row.validation_status,
                                "version": model_row.version, "active": model_row.is_active,
                                "artifact_path": model_row.artifact_path,
                                "metadata_path": model_row.metadata_path,
                                "candle_count": len(candles), "report": report})
            except Exception as exc:
                db.rollback()
                results.append({"symbol": symbol, "status": "failed", "reason": str(exc)[:1000]})
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", nargs="+", default=list(TARGET_SYMBOLS), choices=TARGET_SYMBOLS)
    args = parser.parse_args()
    results = train_registered_stocks(args.symbols)
    summary = [{key: row.get(key) for key in ("symbol", "status", "version", "active", "artifact_path", "metadata_path", "candle_count", "reason")}
               for row in results]
    print(json.dumps(summary, indent=2))
    return int(any(row["status"] == "failed" for row in results))


if __name__ == "__main__":
    raise SystemExit(main())
