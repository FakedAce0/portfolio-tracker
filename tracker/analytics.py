"""Portfolio math: returns, volatility, drawdown and allocation.

The functions at the top are pure (lists and dicts in, numbers out) so they are
easy to test by hand. `build_report` at the bottom pulls data from SQLite and
combines them.

Conventions
- Returns are simple returns: r_t = P_t / P_(t-1) - 1.
- Volatility is the sample standard deviation of daily returns, annualized with
  sqrt(252) (about 252 trading days per year).
- Portfolio history assumes today's share counts were held for the whole window,
  i.e. "how would my current portfolio have behaved over the last ~100 days".
- Every figure, for each holding and for the portfolio, uses the same window: the
  dates on which every holding has a price. That keeps the table's rows comparable
  with each other and with the total.
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field

TRADING_DAYS_PER_YEAR = 252
CONCENTRATION_LIMIT = 0.40  # warn when one holding is a larger share than this


# ---------- pure calculations ----------

def daily_returns(prices: list[float]) -> list[float]:
    """Day-over-day simple returns. n prices -> n-1 returns."""
    return [curr / prev - 1 for prev, curr in zip(prices, prices[1:])]


def total_return(start: float, end: float) -> float:
    return end / start - 1


def annualized_volatility(returns: list[float], periods_per_year: int = TRADING_DAYS_PER_YEAR) -> float | None:
    """Sample std dev of returns x sqrt(periods per year). None if fewer than 2 returns."""
    if len(returns) < 2:
        return None
    return statistics.stdev(returns) * math.sqrt(periods_per_year)


def max_drawdown(values: list[float]) -> float:
    """Worst peak-to-trough drop, as a negative fraction (e.g. -0.12 = -12%). 0 if it never fell."""
    peak = values[0]
    worst = 0.0
    for v in values:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    return worst


def allocation(market_values: dict[str, float]) -> dict[str, float]:
    """Each position's share of total portfolio value. Weights sum to 1."""
    total = sum(market_values.values())
    if total <= 0:
        raise ValueError("Portfolio value must be positive")
    return {sym: v / total for sym, v in market_values.items()}


def portfolio_value_series(
    history: dict[str, dict[str, float]], shares: dict[str, float]
) -> list[tuple[str, float]]:
    """Daily total value on dates where every holding has a price.

    history: {symbol: {date: close}}; shares: {symbol: share count}.
    """
    common = set.intersection(*(set(history[s]) for s in shares))
    return [(d, sum(shares[s] * history[s][d] for s in shares)) for d in sorted(common)]


# ---------- report ----------

@dataclass
class HoldingStats:
    symbol: str
    shares: float
    last_date: str
    last_close: float
    market_value: float
    weight: float
    day_return: float | None        # last trading day
    period_return: float            # first to last stored day
    volatility: float | None        # annualized
    max_drawdown: float
    cost_basis: float | None = None
    gain: float | None = None       # unrealized $ vs cost basis
    gain_pct: float | None = None
    closes: list[float] = field(default_factory=list, repr=False)  # one per window date


@dataclass
class PortfolioStats:
    market_value: float
    start_date: str
    end_date: str
    day_return: float | None
    period_return: float
    volatility: float | None
    max_drawdown: float
    total_cost: float | None        # only when every holding has a cost basis
    gain: float | None
    gain_pct: float | None
    holdings: list[HoldingStats]
    trading_days: int = 0           # dates on which every holding has a price
    dates: list[str] = field(default_factory=list, repr=False)     # the window
    values: list[float] = field(default_factory=list, repr=False)  # portfolio value per date
    newer_prices: list[str] = field(default_factory=list)          # symbols with prices after end_date


def build_report(conn) -> PortfolioStats:
    from tracker import db  # local import keeps the pure functions free of DB code

    holdings = {r["symbol"]: r for r in db.list_holdings(conn)}
    if not holdings:
        raise ValueError("No holdings yet. Add one with: python cli.py add AAPL 10")
    history = db.price_history(conn, list(holdings))
    missing = [s for s in holdings if len(history[s]) < 2]
    if missing:
        raise ValueError(f"Not enough price data for {', '.join(missing)}. Run: python cli.py fetch")

    shares = {s: h["shares"] for s, h in holdings.items()}
    series = portfolio_value_series(history, shares)
    if len(series) < 2:
        raise ValueError("Your holdings have fewer than 2 price dates in common. Run: python cli.py fetch")
    dates = [d for d, _ in series]
    pv = [v for _, v in series]

    values = {}
    rows = []
    for sym, h in holdings.items():
        closes = [history[sym][d] for d in dates]
        rets = daily_returns(closes)
        mv = h["shares"] * closes[-1]
        values[sym] = mv
        stats = HoldingStats(
            symbol=sym, shares=h["shares"], last_date=dates[-1], last_close=closes[-1],
            market_value=mv, weight=0.0, day_return=rets[-1],
            period_return=total_return(closes[0], closes[-1]),
            volatility=annualized_volatility(rets), max_drawdown=max_drawdown(closes),
            cost_basis=h["cost_basis"], closes=closes,
        )
        if h["cost_basis"]:
            cost = h["shares"] * h["cost_basis"]
            stats.gain = mv - cost
            stats.gain_pct = mv / cost - 1
        rows.append(stats)

    weights = allocation(values)
    for r in rows:
        r.weight = weights[r.symbol]
    rows.sort(key=lambda r: r.market_value, reverse=True)

    p_rets = daily_returns(pv)
    total_value = sum(values.values())

    total_cost = gain = gain_pct = None
    if all(h["cost_basis"] for h in holdings.values()):
        total_cost = sum(h["shares"] * h["cost_basis"] for h in holdings.values())
        gain = total_value - total_cost
        gain_pct = total_value / total_cost - 1

    return PortfolioStats(
        market_value=total_value, start_date=dates[0], end_date=dates[-1],
        day_return=p_rets[-1], period_return=total_return(pv[0], pv[-1]),
        volatility=annualized_volatility(p_rets), max_drawdown=max_drawdown(pv),
        total_cost=total_cost, gain=gain, gain_pct=gain_pct, holdings=rows,
        trading_days=len(dates), dates=dates, values=pv,
        newer_prices=sorted(s for s in holdings if max(history[s]) > dates[-1]),
    )
