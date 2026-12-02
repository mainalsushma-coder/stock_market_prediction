
import pandas as pd
from pathlib import Path
import numpy as np

from ml_engine.providers.upstox_client import (
    fetch_historical_data,
    candles_to_dataframe
)


# -----------------------------------
# 1. File Configuration
# -----------------------------------

BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "data" / "sample_stock_data.csv"

FEATURE_COLUMNS = [
    "Open",
    "High",
    "Low",
    "Close",
    "Volume",
    "Daily_Return",
    "SMA_5",
    "SMA_10"
]


# -----------------------------------
# 2. Load CSV Stock Data
# -----------------------------------

def load_stock_data():

    df = pd.read_csv(DATA_PATH)

    df["Date"] = pd.to_datetime(df["Date"])
    return validate_stock_data(df)


def get_stock_data(symbol):

    df = load_stock_data()

    stock_df = df[
        df["Symbol"] == symbol.upper()
    ].copy()

    if stock_df.empty:
        raise ValueError(f"No data found for {symbol}")

    return stock_df


# -----------------------------------
# 3. Fetch Upstox Stock Data
# -----------------------------------

def get_upstox_stock_data(
    instrument_key,
    symbol,
    from_date,
    to_date
):

    candles = fetch_historical_data(
        instrument_key,
        from_date,
        to_date
    )

    if not candles:
        raise ValueError(
            "No historical data received from Upstox"
        )

    df = candles_to_dataframe(candles, symbol)
    return validate_stock_data(df)


# -----------------------------------
# 4. Validate Stock Data
# -----------------------------------

def validate_stock_data(df):

    required_columns = [
        "Date",
        "Open",
        "High",
        "Low",
        "Close",
        "Volume",
        "Symbol"
    ]

    missing_columns = [
        column for column in required_columns
        if column not in df.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Missing required columns: {missing_columns}"
        )

    if df.empty:
        raise ValueError("Stock dataset is empty")

    df = df.copy()

    df["Date"] = pd.to_datetime(
        df["Date"],
        errors="coerce"
    )

    if df["Date"].isnull().any():
        raise ValueError("Dataset contains invalid dates")

    if df["Symbol"].isnull().any():
        raise ValueError("Dataset contains missing symbols")
    if not df["Symbol"].map(lambda value: isinstance(value, str) and bool(value.strip())).all():
        raise ValueError("Dataset contains invalid symbols")
    df["Symbol"] = df["Symbol"].str.strip().str.upper()

    numeric_columns = [
        "Open",
        "High",
        "Low",
        "Close",
        "Volume"
    ]

    for column in numeric_columns:
        df[column] = pd.to_numeric(
            df[column],
            errors="coerce"
        )

    if not np.isfinite(df[numeric_columns].to_numpy(dtype=float)).all():
        raise ValueError("Dataset contains non-finite numeric values")

    if df[required_columns].isnull().values.any():
        raise ValueError("Dataset contains missing or invalid values")

    if df.duplicated(
        subset=["Symbol", "Date"]
    ).any():
        raise ValueError(
            "Dataset contains duplicate stock dates"
        )

    price_columns = [
        "Open",
        "High",
        "Low",
        "Close"
    ]

    if (df[price_columns] <= 0).any().any():
        raise ValueError(
            "Stock prices must be greater than zero"
        )

    if (df["Volume"] < 0).any():
        raise ValueError(
            "Trading volume cannot be negative"
        )

    if (df["High"] < df["Low"]).any():
        raise ValueError(
            "High price cannot be lower than Low price"
        )

    if (
        df["High"] <
        df[["Open", "Close"]].max(axis=1)
    ).any():
        raise ValueError(
            "High price is inconsistent with Open/Close"
        )

    if (
        df["Low"] >
        df[["Open", "Close"]].min(axis=1)
    ).any():
        raise ValueError(
            "Low price is inconsistent with Open/Close"
        )

    print("Data validation successful!")

    return df.sort_values(
        by=["Symbol", "Date"]
    ).reset_index(drop=True)


# -----------------------------------
# 5. Calculate Daily Returns
# -----------------------------------

def calculate_daily_returns(df):

    df = df.sort_values(["Symbol", "Date"]).copy()

    df["Daily_Return"] = (
        df.groupby("Symbol")["Close"]
        .pct_change() * 100
    )

    return df


# -----------------------------------
# 6. Calculate Moving Averages
# -----------------------------------

def calculate_moving_averages(df):

    df = df.sort_values(["Symbol", "Date"]).copy()

    df["SMA_5"] = (
        df.groupby("Symbol")["Close"]
        .transform(
            lambda prices: prices.rolling(
                window=5
            ).mean()
        )
    )

    df["SMA_10"] = (
        df.groupby("Symbol")["Close"]
        .transform(
            lambda prices: prices.rolling(
                window=10
            ).mean()
        )
    )

    return df


# -----------------------------------
# 7. Create Prediction Target
# -----------------------------------

def create_target(df):

    df = df.sort_values(["Symbol", "Date"]).copy()

    # Next trading day's closing price
    # Calculated separately for each stock

    df["Target"] = (
        df.groupby("Symbol")["Close"]
        .shift(-1)
    )

    return df


# -----------------------------------
# 8. Complete Preprocessing Pipeline
# -----------------------------------

def preprocess_stock_data(df):

    df = validate_stock_data(df)

    df = calculate_daily_returns(df)

    df = calculate_moving_averages(df)

    df = create_target(df)

    return df


# -----------------------------------
# 9. Prepare Data for ML Training
# -----------------------------------

def prepare_ml_data(df):

    df = df.copy()

    df = df.dropna(
        subset=FEATURE_COLUMNS + ["Target"]
    ).copy()

    if df.empty:
        raise ValueError(
            "Not enough historical data to prepare ML dataset"
        )

    # Preserve dates as the index
    # Use one stock per training dataset

    if df["Symbol"].nunique() > 1:
        raise ValueError(
            "Train one stock at a time. "
            "Multiple symbols require separate chronological splits."
        )

    df = df.set_index("Date")

    X = df[FEATURE_COLUMNS].copy()

    y = df["Target"].copy()

    return X, y


# -----------------------------------
# 10. Prepare Latest Data for Prediction
# -----------------------------------

def prepare_latest_features(df, symbol=None):

    df = df.copy()

    if symbol is not None:

        df = df[
            df["Symbol"].astype(str).str.strip().str.upper() == symbol.strip().upper()
        ].copy()

        if df.empty:
            raise ValueError(
                f"No data found for {symbol}"
            )

    df = preprocess_stock_data(df)

    # Keep rows with valid features.
    # Do NOT require Target because the latest
    # trading day's next-day closing price is unknown.

    latest_data = df.dropna(
        subset=FEATURE_COLUMNS
    ).copy()

    if latest_data.empty:
        raise ValueError(
            "Not enough data to generate prediction"
        )

    # Latest available row for each stock

    latest_data = (
        latest_data.sort_values("Date")
        .groupby("Symbol")
        .tail(1)
    )

    X_latest = latest_data[
        FEATURE_COLUMNS
    ].copy()

    X_latest.index = latest_data["Symbol"].values

    return X_latest


# -----------------------------------
# 11. Chronological Train-Test Split
# -----------------------------------

def split_time_series(X, y, gap=1):

    """Split chronologically and purge samples whose targets touch the test period.

    With Target(t) = Close(t + 1), a one-row gap removes the final training
    feature row before the test boundary. Its target would otherwise be the
    close on the first test feature date. X and y retain matching indexes.
    """

    if len(X) != len(y):
        raise ValueError(
            "X and y must have the same number of rows"
        )

    if not X.index.equals(y.index):
        raise ValueError("X and y must have identical feature dates")
    if not X.index.is_monotonic_increasing:
        raise ValueError("X and y must be ordered chronologically")

    if not isinstance(gap, int) or gap < 0:
        raise ValueError("gap must be a non-negative integer")

    if len(X) < 2 + gap:
        raise ValueError(
            "Not enough rows for train-test split"
        )

    split_index = int(len(X) * 0.8)

    if split_index <= gap or split_index == len(X):
        raise ValueError(
            "Invalid train-test split"
        )

    train_end = split_index - gap
    X_train = X.iloc[:train_end]
    X_test = X.iloc[split_index:]

    y_train = y.iloc[:train_end]
    y_test = y.iloc[split_index:]

    if (
        not X_train.index.equals(y_train.index)
        or not X_test.index.equals(y_test.index)
    ):
        raise ValueError("Feature and target dates are not aligned")

    return X_train, X_test, y_train, y_test


# -----------------------------------
# 12. Main Execution
# -----------------------------------

if __name__ == "__main__":

    print("\n========== LIVE UPSTOX PIPELINE ==========")

    # Step 1: Fetch historical stock data

    upstox_data = get_upstox_stock_data(
        instrument_key="NSE_EQ|INE002A01018",
        symbol="RELIANCE",
        from_date="2025-01-01",
        to_date="2025-03-31"
    )

    print("\nFetched Historical Data:")
    print(upstox_data.head())

    print("\nTotal Records:", len(upstox_data))


    # Step 2: Preprocess stock data

    processed_data = preprocess_stock_data(
        upstox_data
    )

    print("\nProcessed Stock Data:")

    print(
        processed_data[
            [
                "Date",
                "Close",
                "Daily_Return",
                "SMA_5",
                "SMA_10",
                "Target"
            ]
        ].head(12)
    )


    # Step 3: Prepare ML data

    X, y = prepare_ml_data(processed_data)


    # Step 4: Split into training and testing data

    X_train, X_test, y_train, y_test = split_time_series(
        X, y
    )


    # Step 5: Display dataset information

    print("\n========== ML DATASET ==========")

    print("Total samples:", len(X))

    print("Training samples:", len(X_train))

    print("Testing samples:", len(X_test))

    print("\nX shape:", X.shape)

    print("y shape:", y.shape)


    # Step 6: Display date ranges

    print("\nTraining Date Range:")

    print("Start:", X_train.index.min())

    print("End:", X_train.index.max())


    print("\nTesting Date Range:")

    print("Start:", X_test.index.min())

    print("End:", X_test.index.max())


    # Step 7: Prepare latest features for prediction

    X_latest = prepare_latest_features(
        upstox_data,
        symbol="RELIANCE"
    )

    print("\n========== LATEST PREDICTION INPUT ==========")

    print(X_latest)

    print("\n========== PIPELINE COMPLETED ==========")
