"""Security tests: the API key never leaks, bad input is rejected, SQL injection is inert."""
import pytest
import requests

from tracker import db
from tracker.alpha_vantage import AlphaVantageError, fetch_daily
from tracker.validation import normalize_symbol, redact

KEY = "SECRETKEY123"


class _FailingSession:
    """Fake HTTP session that fails the way requests does: with the full URL in the message."""
    def get(self, url, params, timeout):
        raise requests.ConnectionError(f"Failed to reach {url}?symbol=AAPL&apikey={params['apikey']}")


def test_network_errors_do_not_leak_api_key():
    with pytest.raises(AlphaVantageError) as info:
        fetch_daily("AAPL", KEY, session=_FailingSession())
    assert KEY not in str(info.value)
    assert "apikey=***" in str(info.value)


def test_redact_removes_key_and_apikey_params():
    assert KEY not in redact(f"url?apikey={KEY}&x=1", KEY)
    assert redact("url?apikey=OTHER&x=1", None) == "url?apikey=***&x=1"


@pytest.mark.parametrize("good", ["aapl", " MSFT ", "BRK.B", "RDS-A", "VOO"])
def test_valid_symbols(good):
    assert normalize_symbol(good) == good.strip().upper()


@pytest.mark.parametrize("bad", ["", "AAPL; DROP TABLE prices", "A" * 11, "../etc", "AAPL&apikey=x", "<script>"])
def test_invalid_symbols_rejected(bad):
    with pytest.raises(ValueError):
        normalize_symbol(bad)


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    yield c
    c.close()


@pytest.mark.parametrize("shares,cost", [
    (0, None), (-5, None), (float("nan"), None), (float("inf"), None), (1e308, None), (1_000_000_001, None),
    (1, -10), (1, 0), (1, float("nan")), (1, float("inf")), (1, 1e308),
])
def test_bad_positions_rejected(conn, shares, cost):
    with pytest.raises(ValueError):
        db.upsert_holding(conn, "AAPL", shares, cost)


def test_largest_allowed_position_is_accepted(conn):
    db.upsert_holding(conn, "AAPL", 1_000_000_000, 10_000_000)
    assert db.list_holdings(conn)[0]["shares"] == 1_000_000_000


def test_sql_injection_is_treated_as_data(conn):
    db.upsert_holding(conn, "AAPL", 1)
    # Even if a malicious string reached the query, parameter binding treats it as a literal value.
    history = db.price_history(conn, ["AAPL') OR 1=1; DROP TABLE holdings; --"])
    assert list(history.values()) == [{}]
    assert len(db.list_holdings(conn)) == 1   # table still intact
