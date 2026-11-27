
import pandas as pd
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "data" / "sample_stock_data.csv"

from ml_engine.providers.upstox_client import (
    fetch_historical_data,
    candles_to_dataframe
)
def load_stock_data():
    df = pd.read_csv(DATA_PATH)
    df["Date"] = pd.to_datetime(df["Date"])
    df = df.sort_values(by="Date")
    return df


def get_stock_data(symbol):
    df = load_stock_data()
    stock_df = df[df["Symbol"] == symbol.upper()]
    return stock_df

def get_upstox_stock_data(
    instrument_key,
    symbol,
    from_date,
    to_date
):

    # Fetch raw candles from Upstox
    candles = fetch_historical_data(
        instrument_key,
        from_date,
        to_date
    )

    # Convert candles into DataFrame
    df = candles_to_dataframe(candles, symbol)

    return df


def validate_stock_data(df):
    if df.isnull().values.any():
        raise ValueError("Dataset contains missing values")

    if df["Date"].duplicated().any():
        raise ValueError("Dataset contains duplicate dates")

    price_columns = ["Open", "High", "Low", "Close"]

    if (df[price_columns] <= 0).any().any():
        raise ValueError("Stock prices must be greater than zero")

    if (df["Volume"] < 0).any():
        raise ValueError("Trading volume cannot be negative")

    if (df["High"] < df["Low"]).any():
        raise ValueError("High price cannot be lower than Low price")

    print("Data validation successful!")
    return df


def calculate_daily_returns(df):
    df = df.copy()
    df["Daily_Return"] = df["Close"].pct_change() * 100
    return df


def calculate_moving_averages(df):

    df = df.copy()

    # 5-day moving average
    df["SMA_5"] = df["Close"].rolling(window=5).mean()

    # 10-day moving average
    df["SMA_10"] = df["Close"].rolling(window=10).mean()

    return df

def create_target(df):

    df = df.copy()

    # Next trading day's closing price
    df["Target"] = df["Close"].shift(-1)

    return df

def prepare_ml_data(df):

    # Features used by the model
    feature_columns = [
        "Open",
        "High",
        "Low",
        "Close",
        "Volume",
        "Daily_Return",
        "SMA_5",
        "SMA_10"
    ]

    # Remove rows containing missing feature or target values
    df = df.dropna(subset=feature_columns + ["Target"]).copy()

    # Input features
    X = df[feature_columns]

    # Prediction target
    y = df["Target"]

    return X, y


def split_time_series(X, y):

    split_index = int(len(X) * 0.8)

    X_train = X.iloc[:split_index]
    X_test = X.iloc[split_index:]

    y_train = y.iloc[:split_index]
    y_test = y.iloc[split_index:]

    return X_train, X_test, y_train, y_test

if __name__ == "__main__":

    data = get_stock_data("RELIANCE")

    validated_data = validate_stock_data(data)

    featured_data = calculate_daily_returns(validated_data)

    featured_data = calculate_moving_averages(featured_data)
    featured_data = create_target(featured_data)
    featured_data = create_target(featured_data)
    print("\nStock Data with Features:")

    print(
        featured_data[
            ["Date", "Close", "Daily_Return", "SMA_5", "SMA_10"]
        ]
    )

if __name__ == "__main__":

    sample_candles = [
        ["2026-11-25T00:00:00+05:30", 1480, 1495, 1470, 1490, 1450000, 0],
        ["2026-11-26T00:00:00+05:30", 1490, 1510, 1485, 1505, 1550000, 0],
        ["2026-11-27T00:00:00+05:30", 1505, 1520, 1495, 1515, 1700000, 0]
    ]

    df = candles_to_dataframe(sample_candles, "RELIANCE")

    print("\nUpstox Data through Data Loader:")
    print(df)