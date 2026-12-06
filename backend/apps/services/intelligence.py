"""Prediction reconciliation, realized performance, and candle indicators."""
from __future__ import annotations

from datetime import date, datetime
import math

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.market_candle import MarketCandle
from ..models.prediction import PredictionHistory
from ..models.stock import Stock
from .stock_registry import get_stock_by_symbol


def reconcile_predictions(db: Session, *, as_of: date | None = None,
                          symbols: list[str] | set[str] | tuple[str, ...] | None = None,
                          dry_run: bool = False) -> dict:
    """Reconcile eligible records using observed NSE sessions and exact stock/date candles.

    For records without an explicit target date, the next session is the earliest
    persisted market date after as_of_date (from any registered stock). A missing
    exact stock candle is never replaced with a later candle.
    """
    cutoff = as_of or date.today()
    sessions = set(db.execute(select(MarketCandle.market_date).where(
        MarketCandle.market_date <= cutoff,
    ).distinct()).scalars())
    query = select(PredictionHistory)
    normalized_symbols = sorted({str(value).strip().upper() for value in symbols}) if symbols is not None else None
    if normalized_symbols is not None:
        if not normalized_symbols:
            return {"reconciled": 0, "pending": 0, "invalid": 0, "skipped": 0,
                    "already_reconciled": 0, "dry_run": dry_run}
        query = query.where(PredictionHistory.symbol.in_(normalized_symbols))
    rows = db.execute(query.order_by(PredictionHistory.id)).scalars().all()
    counts = {"reconciled": 0, "pending": 0, "invalid": 0, "skipped": 0,
              "already_reconciled": 0}
    now = datetime.utcnow()
    for row in rows:
        if row.reconciliation_status == "reconciled":
            counts["skipped"] += 1
            counts["already_reconciled"] += 1
            continue
        if row.reconciliation_status == "invalid_record":
            counts["invalid"] += 1
            continue
        if row.reconciliation_status not in ("pending_target", "legacy_unlinked", "missing_target_candle"):
            counts["skipped"] += 1
            continue
        if row.as_of_date >= cutoff:
            counts["pending"] += 1
            continue
        try:
            values = (float(row.latest_close), float(row.predicted_close))
            if row.stock_id is None or not row.symbol or not all(math.isfinite(v) and v > 0 for v in values):
                row.reconciliation_status = "invalid_record"
                counts["invalid"] += 1
                continue
            linked_symbol = db.execute(select(Stock.symbol).where(Stock.id == row.stock_id)).scalar_one_or_none()
            if linked_symbol is None or linked_symbol.upper() != row.symbol.strip().upper():
                row.reconciliation_status = "invalid_record"
                counts["invalid"] += 1
                continue
            target = row.target_market_date
            if target is None:
                candidates = [session for session in sessions if session > row.as_of_date]
                if not candidates:
                    counts["pending"] += 1
                    continue
                target = min(candidates)
                row.target_market_date = target
            elif target <= row.as_of_date:
                row.reconciliation_status = "invalid_record"
                counts["invalid"] += 1
                continue
            if target > cutoff:
                counts["pending"] += 1
                continue
            candle = db.execute(select(MarketCandle).where(
                MarketCandle.stock_id == row.stock_id,
                MarketCandle.market_date == target,
            )).scalar_one_or_none()
            if candle is None:
                # The session is observable, but this symbol has no actual for it.
                row.reconciliation_status = "missing_target_candle" if target in sessions else "pending_target"
                counts["pending"] += 1
                continue
            actual = float(candle.close)
            if not math.isfinite(actual) or actual <= 0:
                row.reconciliation_status = "invalid_record"
                counts["invalid"] += 1
                continue
            pred, base = values[1], values[0]
            signed = pred - actual
            absolute = abs(signed)
            actual_return = (actual - base) / base * 100.0
            predicted_return = (pred - base) / base * 100.0
            row.actual_close = actual
            row.signed_error = signed
            row.absolute_error = absolute
            row.percentage_error = absolute / actual * 100.0 if actual != 0 else None
            row.actual_return_percent = actual_return
            row.predicted_return_percent = predicted_return
            row.direction_correct = (actual_return >= 0) == (predicted_return >= 0)
            row.reconciliation_status = "reconciled"
            row.reconciled_at = now
            counts["reconciled"] += 1
        except (TypeError, ValueError, OverflowError):
            row.reconciliation_status = "invalid_record"
            counts["invalid"] += 1
    if dry_run:
        db.rollback()
    else:
        db.commit()
    return {**counts, "dry_run": dry_run}


def _metrics(rows: list[PredictionHistory]) -> dict:
    if not rows:
        return {"count": 0, "mae": None, "rmse": None, "mean_absolute_percentage_error": None,
                "directional_accuracy": None, "direction_count": 0}
    errors = [float(row.signed_error) for row in rows if row.signed_error is not None and math.isfinite(float(row.signed_error))]
    if len(errors) != len(rows):
        rows = [r for r in rows if r.signed_error is not None and math.isfinite(float(r.signed_error))]
        errors = [float(r.signed_error) for r in rows]
    absolute = [abs(x) for x in errors]
    pct = [float(r.percentage_error) for r in rows if r.percentage_error is not None and math.isfinite(float(r.percentage_error))]
    directions = [r.direction_correct for r in rows if r.direction_correct is not None]
    return {
        "count": len(rows), "mae": float(np.mean(absolute)) if rows else None,
        "rmse": float(np.sqrt(np.mean(np.square(errors)))) if rows else None,
        "mean_absolute_percentage_error": float(np.mean(pct)) if pct else None,
        "directional_accuracy": float(np.mean(directions)) if directions else None,
        "direction_count": len(directions),
    }


def realized_performance(db: Session, *, symbol: str | None = None, model_version: str | None = None) -> dict:
    query = select(PredictionHistory).where(PredictionHistory.reconciliation_status == "reconciled")
    if symbol:
        query = query.where(PredictionHistory.symbol == symbol.strip().upper())
    if model_version:
        query = query.where(PredictionHistory.model_version == model_version)
    rows = db.execute(query.order_by(PredictionHistory.symbol, PredictionHistory.model_version, PredictionHistory.as_of_date)).scalars().all()
    eligible = [row for row in rows if row.actual_close is not None and row.signed_error is not None
                and math.isfinite(float(row.actual_close)) and float(row.actual_close) > 0
                and math.isfinite(float(row.signed_error))]
    pending_query = select(PredictionHistory).where(PredictionHistory.reconciliation_status.in_(
        ("pending_target", "missing_target_candle", "legacy_unlinked")))
    if symbol:
        pending_query = pending_query.where(PredictionHistory.symbol == symbol.strip().upper())
    if model_version:
        pending_query = pending_query.where(PredictionHistory.model_version == model_version)
    pending = len(db.execute(pending_query).scalars().all())
    by_stock, by_version = {}, {}
    for key, grouping in (("stock", lambda r: r.symbol), ("model_version", lambda r: r.model_version or "legacy_unversioned")):
        output = by_stock if key == "stock" else by_version
        for row in eligible:
            output.setdefault(grouping(row), []).append(row)
    return {**_metrics(eligible), "pending_count": pending,
            "by_stock": {k: _metrics(v) for k, v in by_stock.items()},
            "by_model_version": {k: _metrics(v) for k, v in by_version.items()},
            "performance_type": "realized_persisted_predictions"}


def prediction_history(db: Session, symbol: str, limit: int = 50) -> list[PredictionHistory]:
    stock = get_stock_by_symbol(db, symbol)
    return db.execute(select(PredictionHistory).where(PredictionHistory.stock_id == stock.id)
                      .order_by(PredictionHistory.created_at.desc()).limit(limit)).scalars().all()


def indicator_history(db: Session, symbol: str, start: date, end: date, *, rsi_period: int = 14,
                      macd_fast: int = 12, macd_slow: int = 26, macd_signal: int = 9,
                      bollinger_period: int = 20, bollinger_std: float = 2.0,
                      volume_period: int = 20) -> list[dict]:
    """Compute close-based indicators chronologically (EMA uses adjust=False)."""
    if start > end:
        raise ValueError("from_date must be on or before to_date")
    if not (2 <= rsi_period <= 100 and 2 <= macd_fast < macd_slow <= 200 and
            2 <= macd_signal <= 100 and 2 <= bollinger_period <= 200 and
            0.5 <= bollinger_std <= 4 and 2 <= volume_period <= 200):
        raise ValueError("Indicator periods are outside supported limits")
    stock = get_stock_by_symbol(db, symbol)
    # Include warm-up history before the requested range; emit only requested dates.
    rows = db.execute(select(MarketCandle).where(MarketCandle.stock_id == stock.id,
                         MarketCandle.market_date <= end).order_by(MarketCandle.market_date)).scalars().all()
    if not rows:
        return []
    frame = pd.DataFrame([{"date": r.market_date, "close": float(r.close), "volume": float(r.volume)} for r in rows])
    close, volume = frame.close, frame.volume
    delta = close.diff()
    gain, loss = delta.clip(lower=0), -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1/rsi_period, min_periods=rsi_period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1/rsi_period, min_periods=rsi_period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - 100 / (1 + rs)
    rsi = rsi.mask((avg_loss == 0) & (avg_gain > 0), 100).mask((avg_loss == 0) & (avg_gain == 0), 50)
    ema_fast = close.ewm(span=macd_fast, min_periods=macd_fast, adjust=False).mean()
    ema_slow = close.ewm(span=macd_slow, min_periods=macd_slow, adjust=False).mean()
    macd = ema_fast - ema_slow
    signal = macd.ewm(span=macd_signal, min_periods=macd_signal, adjust=False).mean()
    middle = close.rolling(bollinger_period, min_periods=bollinger_period).mean()
    deviation = close.rolling(bollinger_period, min_periods=bollinger_period).std(ddof=0)
    vol_ma = volume.rolling(volume_period, min_periods=volume_period).mean()
    frame["rsi"] = rsi
    frame["macd_line"], frame["macd_signal"], frame["macd_histogram"] = macd, signal, macd - signal
    frame["bollinger_middle"], frame["bollinger_upper"], frame["bollinger_lower"] = middle, middle + bollinger_std*deviation, middle - bollinger_std*deviation
    frame["volume_moving_average"] = vol_ma
    frame["relative_volume"] = volume / vol_ma.replace(0, np.nan)
    frame = frame[(frame.date >= start) & (frame.date <= end)].replace([np.inf, -np.inf], np.nan)
    return [{k: (None if pd.isna(v) else (v if k == "date" else float(v))) for k, v in row.items()}
            for row in frame.to_dict(orient="records")]
