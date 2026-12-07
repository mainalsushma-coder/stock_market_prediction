from datetime import date, datetime

import pytest
from fastapi import HTTPException

from apps.api.v1.endpoints.stocks import (
    generate_stock_prediction, get_stock_data_status, get_stock_information, list_stocks,
    search_stock_symbols,
)
from apps.models.market_candle import MarketCandle
from apps.models.market_data_update import MarketDataUpdate
from apps.models.model_registry import ModelRegistry
from apps.models.stock import Stock
from apps.schemas.stocks import StockDataStatus, StockInfo, StockSearchResult
from apps.services.intelligence import reconcile_predictions
from apps.services.market_data import classify_data_freshness, stock_info


class ArtifactFiles:
    def __init__(self, available):
        self.available = available

    def is_file(self):
        return self.available


def registry_row(stock, *, version, status, active):
    return ModelRegistry(
        stock_id=stock.id, version=version, algorithm="Lasso Regression",
        artifact_path=f"stock_versions/{stock.symbol}/{version}/model.joblib",
        metadata_path=f"stock_versions/{stock.symbol}/{version}/metadata.json",
        feature_schema=["Close"], training_started_at=datetime(2025, 1, 1),
        trained_at=datetime(2025, 1, 2), validation_status=status, is_active=active,
    )


def test_model_availability_consistent_and_registry_authoritative(seeded_db, monkeypatch, tmp_path):
    import apps.services.market_data as service

    monkeypatch.setattr(service, "MODEL_PATH", ArtifactFiles(False))
    monkeypatch.setattr(service, "METADATA_PATH", ArtifactFiles(False))
    rows = {row.symbol: row for row in seeded_db.query(Stock).all()}
    seeded_db.add(registry_row(rows["TCS"], version="v-tcs-approved", status="approved", active=True))
    seeded_db.add(registry_row(rows["INFY"], version="v-infy-rejected", status="rejected", active=False))
    seeded_db.commit()

    listed = {item["symbol"]: item for item in list_stocks(seeded_db)}
    searched = {item["symbol"]: item for item in search_stock_symbols("", seeded_db)}
    matching = search_stock_symbols("tcs", seeded_db)
    detail = get_stock_information("tcs", seeded_db)
    assert set(listed) == set(searched) == set(rows)
    for symbol in rows:
        assert listed[symbol]["model_available"] == searched[symbol]["model_available"]
        assert listed[symbol]["prediction_available"] == searched[symbol]["prediction_available"]
    assert detail["model_available"] is True
    assert detail["active_model_version"] == "v-tcs-approved"
    assert [item["symbol"] for item in matching] == ["TCS"]
    assert searched["INFY"]["model_available"] is False
    assert all(not listed[symbol]["model_available"] for symbol in ("RELIANCE", "HDFCBANK", "ICICIBANK"))

    monkeypatch.setattr(service, "MODEL_PATH", ArtifactFiles(True))
    monkeypatch.setattr(service, "METADATA_PATH", ArtifactFiles(True))
    reliance = stock_info(seeded_db, "RELIANCE")
    assert reliance["model_available"] and reliance["active_model_version"] == "legacy"
    assert stock_info(seeded_db, "TCS")["active_model_version"] == "v-tcs-approved"
    StockInfo.model_validate(detail)
    StockSearchResult.model_validate(searched["TCS"])


def test_stock_metadata_fields_and_unresolved_detail_is_readable(seeded_db):
    stock = seeded_db.query(Stock).filter_by(symbol="TCS").one()
    seeded_db.add(MarketCandle(stock_id=stock.id, market_date=date(2025, 1, 3), open=99,
                               high=102, low=98, close=101.5, volume=100))
    seeded_db.commit()
    details = get_stock_information("TCS", seeded_db)
    assert details["latest_close"] == 101.5
    assert details["latest_candle_date"] == date(2025, 1, 3)
    assert details["historical_data_available"] is True
    assert details["prediction_available"] is False
    assert details["data_freshness"] == classify_data_freshness(date(2025, 1, 3))

    from apps.services.stock_registry import update_stock_metadata
    update_stock_metadata(seeded_db, "INFY", instrument_key=None, availability_status="pending",
                          availability_reason="key pending")
    seeded_db.commit()
    unresolved = get_stock_information("INFY", seeded_db)
    assert unresolved["availability_status"] == "pending"
    assert unresolved["availability_reason"] == "key pending"
    with pytest.raises(HTTPException) as exc:
        get_stock_information("UNKNOWN", seeded_db)
    assert exc.value.status_code == 404


def test_data_status_empty_and_update_attempts_are_sanitized(seeded_db):
    empty = get_stock_data_status("TCS", seeded_db)
    assert empty["total_candle_count"] == 0
    assert empty["latest_close"] is None
    assert empty["historical_data_available"] is False
    assert empty["data_freshness"] == "unavailable"
    assert empty["last_update_attempt"] is None
    assert empty["live_quote_available"] is False
    StockDataStatus.model_validate(empty)

    stock = seeded_db.query(Stock).filter_by(symbol="TCS").one()
    seeded_db.add(MarketCandle(stock_id=stock.id, market_date=date(2025, 1, 3), open=99,
                               high=102, low=98, close=101.5, volume=100))
    seeded_db.add(MarketDataUpdate(stock_id=stock.id, requested_from=date(2025, 1, 1),
        requested_to=date(2025, 1, 3), status="success", records_received=1, records_inserted=1,
        started_at=datetime(2025, 1, 4, 9), completed_at=datetime(2025, 1, 4, 9, 1)))
    seeded_db.add(MarketDataUpdate(stock_id=stock.id, requested_from=date(2025, 1, 4),
        requested_to=date(2025, 1, 4), status="failed", records_received=0, records_inserted=0,
        started_at=datetime(2025, 1, 5, 9), completed_at=datetime(2025, 1, 5, 9, 1),
        error_message="access_token=must-not-leak"))
    seeded_db.commit()
    status = get_stock_data_status("TCS", seeded_db)
    assert status["latest_close"] == 101.5
    assert status["latest_candle_date"] == date(2025, 1, 3)
    assert status["total_candle_count"] == 1
    assert status["historical_coverage_start"] == status["historical_coverage_end"] == date(2025, 1, 3)
    assert status["last_update_status"] == "failed"
    assert status["last_successful_update_at"] == datetime(2025, 1, 4, 9, 1)
    assert "must-not-leak" not in status["error_summary"]
    assert status["data_source_type"] == "persisted_historical_candles"
    StockDataStatus.model_validate(status)


def test_data_status_unknown_symbol_and_freshness_boundaries(seeded_db):
    with pytest.raises(HTTPException) as exc:
        get_stock_data_status("NOPE", seeded_db)
    assert exc.value.status_code == 404
    assert classify_data_freshness(None, today=date(2025, 1, 5)) == "unavailable"
    assert classify_data_freshness(date(2025, 1, 3), today=date(2025, 1, 5)) == "recent"
    assert classify_data_freshness(date(2025, 1, 1), today=date(2025, 1, 10)) == "stale"
    assert classify_data_freshness(date(2025, 1, 6), today=date(2025, 1, 5)) == "unknown"


def test_prediction_rejected_model_is_not_available_or_fallback(seeded_db, monkeypatch):
    stock = seeded_db.query(Stock).filter_by(symbol="TCS").one()
    seeded_db.add(registry_row(stock, version="rejected-v", status="rejected", active=False))
    seeded_db.commit()
    with pytest.raises(HTTPException) as exc:
        generate_stock_prediction("TCS", seeded_db)
    assert exc.value.status_code == 503
    assert exc.value.detail["code"] == "model_unavailable"


def test_reconciliation_dry_run_scopes_stock_and_reports_skips(seeded_db):
    from apps.models.prediction import PredictionHistory
    tcs = seeded_db.query(Stock).filter_by(symbol="TCS").one()
    reliance = seeded_db.query(Stock).filter_by(symbol="RELIANCE").one()
    seeded_db.add_all([
        PredictionHistory(symbol="TCS", stock_id=tcs.id, as_of_date=date(2025, 1, 3), latest_close=100,
            predicted_close=102, predicted_change_percent=2, model_name="test", model_beats_baseline=False,
            model_validation_mae=1, baseline_validation_mae=1, model_version="v1", reconciliation_status="pending_target"),
        PredictionHistory(symbol="RELIANCE", stock_id=reliance.id, as_of_date=date(2025, 1, 3), latest_close=100,
            predicted_close=102, predicted_change_percent=2, model_name="legacy", model_beats_baseline=False,
            model_validation_mae=1, baseline_validation_mae=1, model_version="legacy", reconciliation_status="pending_target"),
        PredictionHistory(symbol="TCS", stock_id=tcs.id, as_of_date=date(2025, 1, 2), latest_close=100,
            predicted_close=101, predicted_change_percent=1, model_name="test", model_beats_baseline=False,
            model_validation_mae=1, baseline_validation_mae=1, model_version="v1", reconciliation_status="reconciled"),
        PredictionHistory(symbol="TCS", stock_id=tcs.id, as_of_date=date(2025, 1, 1), latest_close=100,
            predicted_close=101, predicted_change_percent=1, model_name="test", model_beats_baseline=False,
            model_validation_mae=1, baseline_validation_mae=1, model_version="bad", reconciliation_status="invalid_record"),
    ])
    seeded_db.add(MarketCandle(stock_id=tcs.id, market_date=date(2025, 1, 6), open=101,
                               high=103, low=100, close=102, volume=50))
    seeded_db.commit()
    result = reconcile_predictions(seeded_db, symbols=["tcs"], as_of=date(2025, 1, 7), dry_run=True)
    assert result["dry_run"] is True
    assert result["reconciled"] == 1 and result["pending"] == 0
    assert result["invalid"] == 1 and result["skipped"] == 1
    tcs_row = seeded_db.query(PredictionHistory).filter_by(symbol="TCS", reconciliation_status="pending_target").one()
    reliance_row = seeded_db.query(PredictionHistory).filter_by(symbol="RELIANCE").one()
    assert tcs_row.reconciliation_status == reliance_row.reconciliation_status == "pending_target"
    assert tcs_row.actual_close is None


def test_reconciliation_management_command_all_dry_run(seeded_db, monkeypatch, capsys):
    import sys
    from backend import reconcile_predictions as command
    from apps.models.prediction import PredictionHistory

    tcs = seeded_db.query(Stock).filter_by(symbol="TCS").one()
    seeded_db.add(PredictionHistory(symbol="TCS", stock_id=tcs.id, as_of_date=date(2025, 1, 3),
        latest_close=100, predicted_close=101, predicted_change_percent=1, model_name="test",
        model_beats_baseline=False, model_validation_mae=1, baseline_validation_mae=1,
        model_version="v1", reconciliation_status="pending_target"))
    seeded_db.add(MarketCandle(stock_id=tcs.id, market_date=date(2025, 1, 6), open=100,
                               high=102, low=99, close=101, volume=10))
    seeded_db.commit()

    class SessionScope:
        def __enter__(self):
            return seeded_db

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(command, "SessionLocal", SessionScope)
    monkeypatch.setattr(sys, "argv", ["reconcile_predictions", "--all", "--dry-run", "--as-of", "2025-01-07"])
    assert command.main() == 0
    output = capsys.readouterr().out
    assert '"dry_run": true' in output
    assert '"reconciled": 1' in output
    row = seeded_db.query(PredictionHistory).filter_by(symbol="TCS").one()
    assert row.reconciliation_status == "pending_target" and row.actual_close is None
