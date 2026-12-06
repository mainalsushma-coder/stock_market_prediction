from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class StockInfo(BaseModel):
    symbol: str
    company_name: str
    exchange: str
    instrument_key: str | None = None
    model_available: bool
    availability_status: str = "pending"
    availability_reason: str | None = None
    latest_close: float | None = None
    latest_candle_date: date | None = None
    historical_data_available: bool = False
    historical_candle_count: int = 0
    prediction_available: bool = False
    active_model_version: str | None = None
    data_freshness: str = "unavailable"


class StockSearchResult(BaseModel):
    symbol: str
    company_name: str
    exchange: str
    model_available: bool = False
    availability_status: str = "pending"
    availability_reason: str | None = None
    latest_close: float | None = None
    latest_candle_date: date | None = None
    historical_data_available: bool = False
    historical_candle_count: int = 0
    prediction_available: bool = False
    active_model_version: str | None = None
    data_freshness: str = "unavailable"


class DataUpdateAttempt(BaseModel):
    status: str
    started_at: datetime
    completed_at: datetime | None = None
    error_summary: str | None = None


class StockDataStatus(BaseModel):
    symbol: str
    latest_close: float | None = None
    latest_candle_date: date | None = None
    total_candle_count: int
    historical_coverage_start: date | None = None
    historical_coverage_end: date | None = None
    historical_data_available: bool
    data_freshness: str
    last_update_status: str | None = None
    last_update_attempt_at: datetime | None = None
    last_update_completed_at: datetime | None = None
    last_update_attempt: DataUpdateAttempt | None = None
    last_successful_update_at: datetime | None = None
    error_summary: str | None = None
    data_source_type: str
    live_quote_available: bool


class HistoricalBar(BaseModel):
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: int


class HistoryResponse(BaseModel):
    symbol: str
    from_date: date
    to_date: date
    count: int
    candles: list[HistoricalBar]


class PredictionValidation(BaseModel):
    model_mean_mae: float
    baseline_mean_mae: float
    model_mean_rmse: float
    baseline_mean_rmse: float
    model_r2: float | None = None
    test_metrics: dict | None = None


class PredictionResponse(BaseModel):
    symbol: str
    company_name: str | None = None
    model_version: str | None = None
    forecast_created_at: datetime | None = None
    prediction_date: date | None = None
    as_of_date: date
    latest_close: float
    predicted_next_close: float
    predicted_change_percent: float
    model_name: str
    model_beats_baseline: bool
    validation: PredictionValidation
    training_date: date
    status: str


class PredictionHistoryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    symbol: str
    as_of_date: date
    latest_close: float
    predicted_close: float
    predicted_change_percent: float
    model_name: str
    model_beats_baseline: bool
    model_validation_mae: float
    baseline_validation_mae: float
    created_at: datetime
    stock_id: int | None = None
    model_registry_id: int | None = None
    model_version: str | None = None
    target_market_date: date | None = None
    actual_close: float | None = None
    signed_error: float | None = None
    absolute_error: float | None = None
    percentage_error: float | None = None
    actual_return_percent: float | None = None
    predicted_return_percent: float | None = None
    direction_correct: bool | None = None
    reconciliation_status: str
    reconciled_at: datetime | None = None


class PerformanceMetrics(BaseModel):
    count: int
    mae: float | None
    rmse: float | None
    mean_absolute_percentage_error: float | None
    directional_accuracy: float | None
    direction_count: int
    pending_count: int = 0
    by_stock: dict[str, dict]
    by_model_version: dict[str, dict]
    performance_type: str


class IndicatorHistoryItem(BaseModel):
    date: date
    rsi: float | None = None
    macd_line: float | None = None
    macd_signal: float | None = None
    macd_histogram: float | None = None
    bollinger_middle: float | None = None
    bollinger_upper: float | None = None
    bollinger_lower: float | None = None
    volume_moving_average: float | None = None
    relative_volume: float | None = None
