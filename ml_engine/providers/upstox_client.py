
import os
import requests

from dotenv import load_dotenv
from pathlib import Path
from urllib.parse import quote

# Locate the backend .env file
BASE_DIR = Path(__file__).resolve().parents[2]
ENV_PATH = BASE_DIR / "backend" / ".env"

load_dotenv(ENV_PATH)

ACCESS_TOKEN = os.getenv("UPSTOX_ACCESS_TOKEN")


def fetch_historical_data(
    instrument_key,
    from_date,
    to_date
):

    if not ACCESS_TOKEN:
        raise ValueError("Upstox access token is missing")

    encoded_key = quote(instrument_key, safe="")

    url = (
        f"https://api.upstox.com/v3/historical-candle/"
        f"{encoded_key}/days/1/{to_date}/{from_date}"
    )

    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {ACCESS_TOKEN}"
    }

    response = requests.get(
        url,
        headers=headers,
        timeout=30
    )

    response.raise_for_status()

    result = response.json()

    candles = result["data"]["candles"]

    return candles

import pandas as pd


def candles_to_dataframe(candles, symbol):

    columns = [
        "Date",
        "Open",
        "High",
        "Low",
        "Close",
        "Volume",
        "Open_Interest"
    ]

    df = pd.DataFrame(candles, columns=columns)

    # Convert timestamp
    df["Date"] = pd.to_datetime(df["Date"])

    # Add stock symbol
    df["Symbol"] = symbol

    # Sort chronologically
    df = df.sort_values("Date")

    return df

if __name__ == "__main__":

    # Sample Upstox-style candle response
    sample_candles = [
        ["2026-11-25T00:00:00+05:30", 1480, 1495, 1470, 1490, 1450000, 0],
        ["2026-11-26T00:00:00+05:30", 1490, 1510, 1485, 1505, 1550000, 0],
        ["2026-11-27T00:00:00+05:30", 1505, 1520, 1495, 1515, 1700000, 0]
    ]

    df = candles_to_dataframe(sample_candles, "RELIANCE")

    print("Converted Upstox Data:")
    print(df)

    print("\nData Information:")
    df.info()
