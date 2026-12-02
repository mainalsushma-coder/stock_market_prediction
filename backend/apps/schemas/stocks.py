from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class StockInfo(BaseModel):
    symbol: str
    company_name: str
    exchange: str
    instrument_key: str
    model_available: bool


class StockSearchResult(BaseModel):
    symbol: str
    company_name: str
    exchange: str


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


class PredictionResponse(BaseModel):
    symbol: str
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
