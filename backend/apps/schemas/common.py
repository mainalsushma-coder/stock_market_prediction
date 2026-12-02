from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class CandleResponse(ApiModel):
    date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int


class StockResponse(ApiModel):
    symbol: str
    company_name: str
    exchange: str
    availability_status: str
    availability_reason: str | None = None
    model_available: bool
    last_data_update_at: datetime | None = None


class HistoryResponse(ApiModel):
    symbol: str
    from_date: date
    to_date: date
    count: int
    candles: list[CandleResponse]


class PredictionResponse(ApiModel):
    id: int
    symbol: str
    model_version: str | None = None
    forecast_created_at: datetime
    as_of_market_date: date
    target_market_date: date | None = None
    as_of_close: Decimal
    predicted_close: Decimal
    actual_close: Decimal | None = None
    absolute_error: Decimal | None = None
    percentage_error: Decimal | None = None
    actual_return_percent: Decimal | None = None
    predicted_return_percent: Decimal | None = None
    direction_correct: bool | None = None
    reconciliation_status: str


class MetricSet(ApiModel):
    mae: float | None = None
    rmse: float | None = None
    mape: float | None = None
    directional_accuracy: float | None = None


class PerformanceResponse(ApiModel):
    symbol: str
    model_version: str | None = None
    evaluated_prediction_count: int = Field(ge=0)
    model: MetricSet
    persistence: MetricSet
    model_vs_persistence: str | None = None


class IndicatorPoint(ApiModel):
    date: date
    rsi_14: float | None = None
    macd: float | None = None
    macd_signal: float | None = None
    macd_histogram: float | None = None
    bollinger_upper: float | None = None
    bollinger_middle: float | None = None
    bollinger_lower: float | None = None
    volume_moving_average: float | None = None
    relative_volume: float | None = None


class IndicatorsResponse(ApiModel):
    symbol: str
    from_date: date
    to_date: date
    points: list[IndicatorPoint]


class WatchlistResponse(ApiModel):
    owner_key: str
    stocks: list[StockResponse]


class WatchlistMutationResponse(ApiModel):
    symbol: str
    added: bool
