"""Tests for milestone 1: parsing the API response and storing it in SQL.

These use a saved sample response, so they run offline and don't spend API calls.
"""
import pytest

from tracker import db
from tracker.alpha_vantage import AlphaVantageError, parse_daily

SAMPLE = {
    "Meta Data": {"2. Symbol": "AAPL"},
    "Time Series (Daily)": {
        "2026-12-10": {"1. open": "250.10", "2. high": "252.00", "3. low": "249.50",
                       "4. close": "251.75", "5. volume": "48000000"},
        "2026-12-09": {"1. open": "248.00", "2. high": "250.40", "3. low": "247.80",
                       "4. close": "250.00", "5. volume": "52000000"},
    },
}


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    yield c
    c.close()


def test_parse_daily_flattens_and_sorts_oldest_first():
    bars = parse_daily(SAMPLE)
    assert [b["date"] for b in bars] == ["2026-12-09", "2026-12-10"]
    assert bars[1]["close"] == 251.75
    assert bars[1]["volume"] == 48_000_000


@pytest.mark.parametrize("key", ["Error Message", "Note", "Information"])
def test_parse_daily_raises_on_api_error_messages(key):
    with pytest.raises(AlphaVantageError):
        parse_daily({key: "something went wrong"})


def test_save_prices_is_idempotent(conn):
    bars = parse_daily(SAMPLE)
    db.save_prices(conn, "aapl", bars)
    db.save_prices(conn, "AAPL", bars)  # second fetch must not duplicate rows
    count = conn.execute("SELECT COUNT(*) FROM prices WHERE symbol='AAPL'").fetchone()[0]
    assert count == 2


def test_latest_prices_joins_holdings(conn):
    db.upsert_holding(conn, "AAPL", 10, 185.5)
    db.save_prices(conn, "AAPL", parse_daily(SAMPLE))
    row = db.latest_prices(conn)[0]
    assert row["date"] == "2026-12-10"
    assert row["market_value"] == 2517.50


def test_upsert_holding_updates_shares(conn):
    db.upsert_holding(conn, "MSFT", 5)
    db.upsert_holding(conn, "msft", 8)
    rows = db.list_holdings(conn)
    assert len(rows) == 1 and rows[0]["shares"] == 8
