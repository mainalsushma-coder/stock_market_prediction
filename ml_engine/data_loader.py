
import pandas as pd
from pathlib import Path

from ml_engine.providers.upstox_client import (
    fetch_historical_data,
    candles_to_dataframe
)


# -----------------------------------
# 1. File Configuration
# -----------------------------------

BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "data" / "sample_stock_data.csv"


# -----------------------------------
# 2. Load CSV Stock Data
# -----------------------------------

def load_stock_data():

    df = pd.read_csv(DATA_PATH)

    df["Date"] = pd.to_datetime(df["Date"])

    df = df.sort_values(by="Date")

    return df


def get_stock_data(symbol):

    df = load_stock_data()

    stock_df = df[df["Symbol"] == symbol.upper()].copy()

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
        raise ValueError("No historical data received from Upstox")

    df = candles_to_dataframe(candles, symbol)

    return df


# -----------------------------------
# 4. Validate Stock Data
# -----------------------------------

def validate_stock_data(df):

    required_columns = [
        "Date", "Open", "High", "Low",
        "Close", "Volume", "Symbol"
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

    df["Date"] = pd.to_datetime(df["Date"])

    if df[required_columns].isnull().values.any():
        raise ValueError("Dataset contains missing values")

    if df.duplicated(subset=["Symbol", "Date"]).any():
        raise ValueError("Dataset contains duplicate stock dates")

    price_columns = ["Open", "High", "Low", "Close"]

    if (df[price_columns] <= 0).any().any():
        raise ValueError("Stock prices must be greater than zero")

    if (df["Volume"] < 0).any():
        raise ValueError("Trading volume cannot be negative")

    if (df["High"] < df["Low"]).any():
        raise ValueError("High price cannot be lower than Low price")

    if (df["High"] < df[["Open", "Close"]].max(axis=1)).any():
        raise ValueError("High price is inconsistent with Open/Close")

    if (df["Low"] > df[["Open", "Close"]].min(axis=1)).any():
        raise ValueError("Low price is inconsistent with Open/Close")

    print("Data validation successful!")

    return df.sort_values("Date").reset_index(drop=True)


# -----------------------------------
# 5. Calculate Daily Returns
# -----------------------------------

def calculate_daily_returns(df):

    df = df.copy()

    df["Daily_Return"] = df["Close"].pct_change() * 100

    return df


# -----------------------------------
# 6. Calculate Moving Averages
# -----------------------------------

def calculate_moving_averages(df):

    df = df.copy()

    df["SMA_5"] = df["Close"].rolling(window=5).mean()

    df["SMA_10"] = df["Close"].rolling(window=10).mean()

    return df


# -----------------------------------
# 7. Create Prediction Target
# -----------------------------------

def create_target(df):

    df = df.copy()

    # Next trading day's closing price
    df["Target"] = df["Close"].shift(-1)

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
# 9. Prepare Data for ML
# -----------------------------------

def prepare_ml_data(df):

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

    df = df.dropna(
        subset=feature_columns + ["Target"]
    ).copy()

    if df.empty:
        raise ValueError(
            "Not enough historical data to prepare ML dataset"
        )

    X = df[feature_columns]

    y = df["Target"]

    return X, y


# -----------------------------------
# 10. Chronological Train-Test Split
# -----------------------------------

def split_time_series(X, y):

    if len(X) != len(y):
        raise ValueError("X and y must have the same number of rows")

    if len(X) < 2:
        raise ValueError("Not enough rows for train-test split")

    split_index = int(len(X) * 0.8)

    if split_index == 0 or split_index == len(X):
        raise ValueError("Invalid train-test split")

    X_train = X.iloc[:split_index]
    X_test = X.iloc[split_index:]

    y_train = y.iloc[:split_index]
    y_test = y.iloc[split_index:]

    return X_train, X_test, y_train, y_test


# -----------------------------------
# 11. Main Execution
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

    processed_data = preprocess_stock_data(upstox_data)

    print("\nProcessed Stock Data:")

    print(
        processed_data[
            ["Date", "Close", "Daily_Return",
             "SMA_5", "SMA_10", "Target"]
        ].head(12)
    )


    # Step 3: Prepare ML data

    X, y = prepare_ml_data(processed_data)


    # Step 4: Split into training and testing data

    X_train, X_test, y_train, y_test = split_time_series(X, y)


    # Step 5: Display final dataset information

    print("\n========== ML DATASET ==========")

    print("Total samples:", len(X))

    print("Training samples:", len(X_train))

    print("Testing samples:", len(X_test))

    print("\nX shape:", X.shape)

    print("y shape:", y.shape)


    # Step 6: Display date ranges

    print("\nTraining Date Range:")

    print(processed_data.loc[X_train.index, "Date"].min())

    print(processed_data.loc[X_train.index, "Date"].max())


    print("\nTesting Date Range:")

    print(processed_data.loc[X_test.index, "Date"].min())

    print(processed_data.loc[X_test.index, "Date"].max())


    print("\n========== PIPELINE COMPLETED ==========")
