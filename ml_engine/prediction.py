"""Reusable inference for the saved next-trading-day close model."""

import json
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ml_engine.data_loader import FEATURE_COLUMNS, prepare_latest_features


MODEL_DIR = Path(__file__).resolve().parent / "models"
MODEL_PATH = MODEL_DIR / "stock_model.joblib"
METADATA_PATH = MODEL_DIR / "model_metadata.json"


@lru_cache(maxsize=4)
def load_model_bundle(model_path=str(MODEL_PATH), metadata_path=str(METADATA_PATH)):
    model_file = Path(model_path)
    metadata_file = Path(metadata_path)
    if not model_file.is_file() or not metadata_file.is_file():
        raise FileNotFoundError(
            "Trained model artifacts are missing; run `python -m ml_engine.train_model` first"
        )
    try:
        metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
        model = joblib.load(model_file)
    except (OSError, ValueError, EOFError) as exc:
        raise ValueError("Saved model artifacts are invalid or incomplete") from exc
    if metadata.get("features") != FEATURE_COLUMNS:
        raise ValueError("Saved model feature metadata does not match the current feature pipeline")
    if not metadata.get("symbol"):
        raise ValueError("Saved model metadata does not identify its supported symbol")
    return model, metadata


def predict_next_close(history, symbol=None, model_path=str(MODEL_PATH), metadata_path=str(METADATA_PATH)):
    """Predict the next observed trading close from validated historical candles."""
    model, metadata = load_model_bundle(str(model_path), str(metadata_path))
    model_symbol = str(metadata["symbol"]).strip().upper()
    requested_symbol = str(symbol or model_symbol).strip().upper()
    if requested_symbol != model_symbol:
        raise ValueError(f"The saved model supports {model_symbol}, not {requested_symbol}")

    latest_features = prepare_latest_features(history, symbol=requested_symbol)
    feature_row = latest_features.loc[[requested_symbol], FEATURE_COLUMNS]
    predicted_close = float(np.asarray(model.predict(feature_row)).reshape(-1)[0])
    if not np.isfinite(predicted_close) or predicted_close <= 0:
        raise ValueError("The model returned an invalid predicted closing price")

    symbol_history = history[
        history["Symbol"].astype(str).str.strip().str.upper() == requested_symbol
    ].copy()
    symbol_history["Date"] = pd.to_datetime(symbol_history["Date"], errors="coerce")
    latest_row = symbol_history.sort_values("Date").iloc[-1]
    latest_close = float(latest_row["Close"])
    latest_date = str(latest_row["Date"].date())

    return {
        "symbol": requested_symbol,
        "as_of_date": latest_date,
        "latest_close": latest_close,
        "predicted_next_close": predicted_close,
        "predicted_change_percent": (predicted_close / latest_close - 1) * 100,
        "model_name": metadata["selected_model"],
        "model_beats_baseline": bool(metadata["model_beats_baseline_on_mean_mae"]),
        "validation": {
            "model_mean_mae": metadata["model_validation_mean_mae"],
            "baseline_mean_mae": metadata["baseline_validation_mean_mae"],
            "model_mean_rmse": metadata["model_validation_mean_rmse"],
            "baseline_mean_rmse": metadata["baseline_validation_mean_rmse"],
        },
        "training_date": metadata["training_date"],
        "status": "experimental_estimate",
    }
