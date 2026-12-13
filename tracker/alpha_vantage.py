"""Client for Alpha Vantage's TIME_SERIES_DAILY endpoint."""
import requests

from tracker.validation import normalize_symbol, redact

BASE_URL = "https://www.alphavantage.co/query"


class AlphaVantageError(Exception):
    """Raised when the API returns an error, a rate-limit notice, or unexpected JSON."""


def fetch_daily(symbol: str, api_key: str, session: requests.Session | None = None) -> dict:
    """Call the API and return the raw JSON. Free tier returns the latest ~100 trading days."""
    if not api_key:
        raise AlphaVantageError("ALPHA_VANTAGE_API_KEY is not set. Add it to your .env file.")
    http = session or requests
    try:
        resp = http.get(
            BASE_URL,
            params={"function": "TIME_SERIES_DAILY", "symbol": normalize_symbol(symbol),
                    "outputsize": "compact", "apikey": api_key},
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()
    except (requests.RequestException, ValueError) as exc:
        # requests' error messages include the full URL, which contains the API key.
        raise AlphaVantageError(redact(str(exc), api_key)) from None


def parse_daily(payload: dict) -> list[dict]:
    """Turn Alpha Vantage's nested JSON into a flat list of bars, oldest first.

    Alpha Vantage returns HTTP 200 even for errors, so check the body.
    """
    for key in ("Error Message", "Note", "Information"):
        if key in payload:
            raise AlphaVantageError(redact(str(payload[key]), None))

    series = payload.get("Time Series (Daily)")
    if not isinstance(series, dict):
        raise AlphaVantageError(f"Unexpected response keys: {list(payload)}")

    bars = []
    for date, values in series.items():
        bars.append({
            "date": date,
            "open": float(values["1. open"]),
            "high": float(values["2. high"]),
            "low": float(values["3. low"]),
            "close": float(values["4. close"]),
            "volume": int(values["5. volume"]),
        })
    bars.sort(key=lambda b: b["date"])
    return bars
