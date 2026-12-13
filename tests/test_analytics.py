"""Analytics tests: returns, volatility, drawdown, allocation and the report. Expected values are worked out by hand in the comments."""
import math

import pytest

from tracker import analytics as a
from tracker import db


# ---------- pure functions ----------

def test_daily_returns():
    # 100 -> 110 is +10%, 110 -> 99 is -10%
    assert a.daily_returns([100, 110, 99]) == pytest.approx([0.10, -0.10])


def test_total_return():
    assert a.total_return(50, 65) == pytest.approx(0.30)


def test_annualized_volatility():
    # returns +1%, -1%: mean 0, sample variance = (0.01^2 + 0.01^2) / (2-1) = 0.0002
    expected = math.sqrt(0.0002) * math.sqrt(252)
    assert a.annualized_volatility([0.01, -0.01]) == pytest.approx(expected)


def test_volatility_needs_two_returns():
    assert a.annualized_volatility([0.05]) is None


def test_volatility_of_flat_prices_is_zero():
    assert a.annualized_volatility([0.0, 0.0, 0.0]) == 0


def test_max_drawdown():
    # peak 120, trough 90 afterwards: 90/120 - 1 = -25%. Later recovery doesn't erase it.
    assert a.max_drawdown([100, 120, 90, 130]) == pytest.approx(-0.25)


def test_max_drawdown_when_only_rising():
    assert a.max_drawdown([1, 2, 3]) == 0


def test_allocation_sums_to_one():
    w = a.allocation({"AAPL": 600, "MSFT": 300, "VOO": 100})
    assert w == pytest.approx({"AAPL": 0.6, "MSFT": 0.3, "VOO": 0.1})
    assert sum(w.values()) == pytest.approx(1)


def test_allocation_rejects_empty_portfolio():
    with pytest.raises(ValueError):
        a.allocation({"AAPL": 0})


def test_portfolio_series_uses_only_shared_dates():
    history = {
        "A": {"d1": 10, "d2": 11, "d3": 12},
        "B": {"d2": 20, "d3": 18},          # B has no price on d1
    }
    series = a.portfolio_value_series(history, {"A": 2, "B": 1})
    # d2: 2*11 + 20 = 42; d3: 2*12 + 18 = 42
    assert series == [("d2", 42), ("d3", 42)]


# ---------- full report from SQLite ----------

@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    yield c
    c.close()


def _bars(closes):
    return [{"date": f"2026-12-0{i + 1}", "open": p, "high": p, "low": p, "close": p, "volume": 1}
            for i, p in enumerate(closes)]


def test_build_report(conn):
    db.upsert_holding(conn, "AAA", 10, cost_basis=8)    # cost $80
    db.upsert_holding(conn, "BBB", 5, cost_basis=20)    # cost $100
    db.save_prices(conn, "AAA", _bars([10, 12, 9, 15]))
    db.save_prices(conn, "BBB", _bars([20, 20, 24, 24]))

    rep = a.build_report(conn)

    # Today: AAA 10*15 = 150, BBB 5*24 = 120, total 270
    assert rep.market_value == pytest.approx(270)
    aaa, bbb = rep.holdings                                # sorted by value
    assert (aaa.symbol, bbb.symbol) == ("AAA", "BBB")
    assert aaa.weight == pytest.approx(150 / 270)
    assert aaa.period_return == pytest.approx(0.5)         # 10 -> 15
    assert aaa.day_return == pytest.approx(15 / 9 - 1)
    assert aaa.max_drawdown == pytest.approx(-0.25)        # 12 -> 9
    assert aaa.gain == pytest.approx(70)                   # 150 - 80
    assert bbb.gain_pct == pytest.approx(0.2)              # 120 / 100 - 1

    # Portfolio values by day: 200, 220, 210, 270
    assert rep.period_return == pytest.approx(0.35)        # 200 -> 270
    assert rep.max_drawdown == pytest.approx(210 / 220 - 1)
    assert rep.total_cost == pytest.approx(180)
    assert rep.gain_pct == pytest.approx(0.5)              # 270 / 180 - 1


def test_report_without_cost_basis_skips_gains(conn):
    db.upsert_holding(conn, "AAA", 1)
    db.save_prices(conn, "AAA", _bars([10, 11]))
    rep = a.build_report(conn)
    assert rep.holdings[0].gain is None and rep.total_cost is None


def test_report_errors_without_prices(conn):
    db.upsert_holding(conn, "AAA", 1)
    with pytest.raises(ValueError, match="fetch"):
        a.build_report(conn)


def test_holding_stats_use_the_shared_window(conn):
    # AAA has 4 days of prices, BBB only the last 2. Every figure must use those 2 days,
    # so each row covers the same dates as the portfolio total.
    db.upsert_holding(conn, "AAA", 1)
    db.upsert_holding(conn, "BBB", 1)
    db.save_prices(conn, "AAA", _bars([10, 20, 30, 33]))
    db.save_prices(conn, "BBB", [{**b, "date": f"2026-12-0{i + 3}"} for i, b in enumerate(_bars([50, 45]))])

    rep = a.build_report(conn)
    aaa = next(h for h in rep.holdings if h.symbol == "AAA")

    assert (rep.start_date, rep.end_date, rep.trading_days) == ("2026-12-03", "2026-12-04", 2)
    assert aaa.period_return == pytest.approx(0.10)   # 30 -> 33, not 10 -> 33
    assert rep.period_return == pytest.approx(78 / 80 - 1)
    assert rep.newer_prices == []


def test_figures_are_as_of_the_latest_shared_date(conn):
    db.upsert_holding(conn, "AAA", 1)
    db.upsert_holding(conn, "BBB", 1)
    db.save_prices(conn, "AAA", _bars([10, 11, 12]))
    db.save_prices(conn, "BBB", _bars([20, 21]))     # missing the latest day

    rep = a.build_report(conn)

    assert rep.end_date == "2026-12-02"
    assert rep.market_value == pytest.approx(11 + 21)
    assert rep.newer_prices == ["AAA"]


def test_holdings_with_no_shared_dates_get_a_clear_error(conn):
    db.upsert_holding(conn, "AAA", 1)
    db.upsert_holding(conn, "BBB", 1)
    db.save_prices(conn, "AAA", _bars([10, 11]))
    db.save_prices(conn, "BBB", [{**b, "date": f"2026-11-0{i + 1}"} for i, b in enumerate(_bars([20, 21]))])
    with pytest.raises(ValueError, match="in common"):
        a.build_report(conn)
