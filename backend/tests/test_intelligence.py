from datetime import date, datetime
import math

import pytest
from fastapi import HTTPException

from apps.api.v1.endpoints.stocks import (
    get_global_performance, get_stock_indicators, get_stock_performance,
    get_stock_prediction_history,
)
from apps.models.market_candle import MarketCandle
from apps.models.prediction import PredictionHistory
from apps.models.stock import Stock
from apps.services.intelligence import indicator_history, realized_performance, reconcile_predictions
from apps.schemas.stocks import IndicatorHistoryItem, PerformanceMetrics, PredictionHistoryItem


def add_candle(db, stock, day, close, volume=100):
    db.add(MarketCandle(stock_id=stock.id, market_date=day, open=close, high=close + 1,
                        low=close - 1, close=close, volume=volume))
    db.flush()


def add_prediction(db, stock, *, asof, predicted, version="v1", target=None, latest=100, status="pending_target"):
    row = PredictionHistory(symbol=stock.symbol, stock_id=stock.id, as_of_date=asof, latest_close=latest,
        predicted_close=predicted, predicted_change_percent=(predicted/latest-1)*100,
        model_name="test", model_beats_baseline=False, model_validation_mae=1,
        baseline_validation_mae=1, created_at=datetime(2025, 1, 1), model_version=version,
        target_market_date=target, reconciliation_status=status)
    db.add(row)
    db.flush()
    return row


def test_reconcile_observed_weekend_holiday_session_and_idempotency(seeded_db):
    tcs = seeded_db.query(Stock).filter_by(symbol="TCS").one()
    reliance = seeded_db.query(Stock).filter_by(symbol="RELIANCE").one()
    # Friday Jan 3 to Monday Jan 6; holiday-like missing Jan 7 does not shift a fixed target.
    add_candle(seeded_db, tcs, date(2025, 1, 3), 100)
    add_candle(seeded_db, tcs, date(2025, 1, 6), 103)
    add_candle(seeded_db, reliance, date(2025, 1, 6), 80)
    first = add_prediction(seeded_db, tcs, asof=date(2025, 1, 3), predicted=102, version="v1")
    second = add_prediction(seeded_db, tcs, asof=date(2025, 1, 3), predicted=104, version="v2")
    legacy = add_prediction(seeded_db, reliance, asof=date(2025, 1, 3), predicted=81, version="legacy")
    seeded_db.commit()
    result = reconcile_predictions(seeded_db, as_of=date(2025, 1, 8))
    assert result["reconciled"] == 3
    assert first.target_market_date == date(2025, 1, 6)
    assert first.actual_close == 103
    assert first.signed_error == -1
    assert first.absolute_error == 1
    assert first.percentage_error == pytest.approx(100/103)
    assert first.direction_correct is True
    PredictionHistoryItem.model_validate(first)
    assert second.model_version == "v2" and second.actual_close == 103
    assert legacy.symbol == "RELIANCE" and legacy.actual_close == 80
    old_timestamp, old_actual = first.reconciled_at, first.actual_close
    # Provider correction after reconciliation must not rewrite a stored historical outcome.
    candle = seeded_db.query(MarketCandle).filter_by(stock_id=tcs.id, market_date=date(2025, 1, 6)).one()
    candle.close = 110
    seeded_db.commit()
    reconcile_predictions(seeded_db, as_of=date(2025, 1, 8))
    assert first.actual_close == old_actual and first.reconciled_at == old_timestamp


def test_reconcile_missing_candle_future_invalid_and_explicit_target(seeded_db):
    tcs = seeded_db.query(Stock).filter_by(symbol="TCS").one()
    infy = seeded_db.query(Stock).filter_by(symbol="INFY").one()
    add_candle(seeded_db, infy, date(2025, 1, 6), 50)  # session exists, TCS candle missing
    add_candle(seeded_db, tcs, date(2025, 1, 9), 104)  # persisted future data must not be used yet
    missing = add_prediction(seeded_db, tcs, asof=date(2025, 1, 3), predicted=101)
    future = add_prediction(seeded_db, tcs, asof=date(2025, 1, 7), predicted=101)
    future_target = add_prediction(seeded_db, tcs, asof=date(2025, 1, 3), predicted=101,
                                   version="future-target", target=date(2025, 1, 9))
    bad = add_prediction(seeded_db, tcs, asof=date(2025, 1, 3), predicted=101, version="bad", target=date(2025, 1, 2))
    seeded_db.commit()
    result = reconcile_predictions(seeded_db, as_of=date(2025, 1, 8))
    assert missing.reconciliation_status == "missing_target_candle"
    assert missing.actual_close is None
    assert future.reconciliation_status == "pending_target"
    assert future_target.reconciliation_status == "pending_target"
    assert bad.reconciliation_status == "invalid_record"
    assert result["pending"] == 3 and result["invalid"] == 1


def test_reconciliation_pending_when_no_sessions_and_invalid_incomplete(seeded_db):
    tcs = seeded_db.query(Stock).filter_by(symbol="TCS").one()
    no_session = add_prediction(seeded_db, tcs, asof=date(2025, 1, 3), predicted=101)
    incomplete = add_prediction(seeded_db, tcs, asof=date(2025, 1, 3), predicted=101, version="incomplete")
    incomplete.stock_id = None
    seeded_db.commit()
    reconcile_predictions(seeded_db, as_of=date(2025, 1, 8))
    assert no_session.reconciliation_status == "pending_target"
    assert incomplete.reconciliation_status == "invalid_record"


def test_realized_metrics_and_version_breakdown_exclude_pending(seeded_db):
    tcs = seeded_db.query(Stock).filter_by(symbol="TCS").one()
    first = add_prediction(seeded_db, tcs, asof=date(2025, 1, 3), predicted=110, version="v1")
    second = add_prediction(seeded_db, tcs, asof=date(2025, 1, 6), predicted=90, version="v2")
    pending = add_prediction(seeded_db, tcs, asof=date(2025, 1, 7), predicted=110, version="v1")
    for row, err, pct, direction in ((first, 10, 10, True), (second, -10, 10, False)):
        row.reconciliation_status = "reconciled"
        row.actual_close = 100
        row.signed_error = err
        row.absolute_error = 10
        row.percentage_error = pct
        row.direction_correct = direction
    seeded_db.commit()
    metrics = realized_performance(seeded_db)
    assert metrics["count"] == 2 and metrics["pending_count"] == 1
    assert metrics["mae"] == 10 and metrics["rmse"] == 10
    assert metrics["mean_absolute_percentage_error"] == 10
    assert metrics["directional_accuracy"] == 0.5
    assert set(metrics["by_model_version"]) == {"v1", "v2"}
    assert realized_performance(seeded_db, model_version="v1")["count"] == 1
    assert realized_performance(seeded_db, symbol="INFY")["mae"] is None


def test_indicators_values_warmup_order_and_gaps(seeded_db):
    stock = seeded_db.query(Stock).filter_by(symbol="TCS").one()
    dates = [date(2025, 1, d) for d in (1, 2, 3, 6, 7, 8, 9, 10, 13, 14, 15, 16, 17, 20, 21, 22, 23, 24, 27, 28, 29, 30)]
    for i, day in enumerate(dates):
        add_candle(seeded_db, stock, day, 100 + i, 100 + i * 10)
    seeded_db.commit()
    result = indicator_history(seeded_db, "TCS", dates[0], dates[-1], rsi_period=3, macd_fast=2,
                               macd_slow=4, macd_signal=2, bollinger_period=3, volume_period=3)
    assert [x["date"] for x in result] == dates
    assert result[0]["rsi"] is None
    assert result[4]["rsi"] == 100
    assert result[2]["bollinger_middle"] == pytest.approx(101)
    assert result[2]["bollinger_upper"] > result[2]["bollinger_middle"]
    assert result[3]["macd_line"] is not None and result[4]["macd_signal"] is not None
    assert result[3]["macd_line"] == pytest.approx(0.6945185)
    assert result[2]["volume_moving_average"] == pytest.approx(110)
    assert result[2]["relative_volume"] == pytest.approx(120/110)
    IndicatorHistoryItem.model_validate(result[2])
    assert all(math.isfinite(row["rsi"]) for row in result if row["rsi"] is not None)


def test_api_intelligence_empty_valid_invalid_and_schema(seeded_db):
    metrics = get_global_performance(None, seeded_db)
    assert metrics["count"] == 0 and metrics["mae"] is None
    PerformanceMetrics.model_validate(metrics)
    assert get_stock_performance("TCS", None, seeded_db)["count"] == 0
    bars = get_stock_indicators("TCS", date(2025, 1, 1), date(2025, 1, 2),
                                rsi_period=14, macd_fast=12, macd_slow=26, macd_signal=9,
                                bollinger_period=20, bollinger_std=2.0, volume_period=20, db=seeded_db)
    assert bars == []
    assert get_stock_prediction_history("TCS", limit=50, db=seeded_db) == []
    with pytest.raises(HTTPException) as error:
        get_stock_performance("UNKNOWN", None, seeded_db)
    assert error.value.status_code == 404
