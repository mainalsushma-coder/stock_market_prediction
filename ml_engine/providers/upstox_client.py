
import os
import requests

from dotenv import load_dotenv
from pathlib import Path
from urllib.parse import quote


class UpstoxRateLimitError(requests.RequestException):
    """Upstox rejected a request because its rate limit was reached."""


class UpstoxAuthenticationError(requests.RequestException):
    """Upstox credentials were rejected; response details are intentionally hidden."""

# Locate the backend .env file
BASE_DIR = Path(__file__).resolve().parents[2]
ENV_PATH = BASE_DIR / "backend" / ".env"

def fetch_historical_data(
    instrument_key,
    from_date,
    to_date
):

    load_dotenv(ENV_PATH)
    access_token = os.getenv("UPSTOX_ACCESS_TOKEN")
    if not access_token:
        raise ValueError("Upstox access token is missing")

    if not instrument_key or not from_date or not to_date:
        raise ValueError("instrument_key, from_date, and to_date are required")

    encoded_key = quote(instrument_key, safe="")

    url = (
        f"https://api.upstox.com/v3/historical-candle/"
        f"{encoded_key}/days/1/{to_date}/{from_date}"
    )

    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {access_token}"
    }

    response = requests.get(
        url,
        headers=headers,
        timeout=30
    )

    status_code = getattr(response, "status_code", None)
    if status_code == 429:
        raise UpstoxRateLimitError("Upstox rate limit reached")
    if status_code in (401, 403):
        raise UpstoxAuthenticationError("Upstox authentication failed")
    response.raise_for_status()

    try:
        result = response.json()
    except ValueError as exc:
        raise ValueError("Upstox returned invalid JSON") from exc

    if not isinstance(result, dict):
        raise ValueError("Upstox response must be a JSON object")
    data = result.get("data")
    candles = data.get("candles") if isinstance(data, dict) else None
    if not isinstance(candles, list):
        raise ValueError("Upstox response is missing a valid data.candles list")
    if not candles:
        raise ValueError("Upstox returned no historical candles")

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

    if not isinstance(candles, list) or not candles:
        raise ValueError("Candles must be a non-empty list")
    if not symbol or not isinstance(symbol, str):
        raise ValueError("A non-empty stock symbol is required")
    if any(not isinstance(row, (list, tuple)) or len(row) != len(columns) for row in candles):
        raise ValueError("Each candle must contain timestamp, OHLC, volume, and open interest")

    df = pd.DataFrame(candles, columns=columns)

    # Preserve the exchange-local calendar date from the timestamp. Converting
    # an Indian midnight candle to UTC first would move it to the prior date.
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
    if df["Date"].dt.tz is not None:
        df["Date"] = df["Date"].dt.tz_localize(None)
    for column in ["Open", "High", "Low", "Close", "Volume"]:
        df[column] = pd.to_numeric(df[column], errors="coerce")
    if df[["Date", "Open", "High", "Low", "Close", "Volume"]].isna().any().any():
        raise ValueError("Upstox candles contain invalid timestamps or numeric values")

    # Add stock symbol
    df["Symbol"] = symbol

    # Sort chronologically
    df = df.sort_values("Date").reset_index(drop=True)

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
