# Portfolio Tracker

Tracks a stock portfolio: pulls daily prices from the Alpha Vantage API, stores them in SQLite, and (in later milestones) calculates returns, volatility and allocation, serves a Flask dashboard, and writes an AI summary.

**Status:** Milestones 1–2 of 5 done (API + SQL storage, portfolio analytics).

## Setup (macOS)

```bash
cd portfolio-tracker
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then paste your Alpha Vantage key into .env
```

Get a free key at https://www.alphavantage.co/support/api-key

## Usage

```bash
python cli.py add AAPL 10 --cost 185.50   # add a holding (cost is optional)
python cli.py add MSFT 5
python cli.py holdings                    # list holdings
python cli.py fetch                       # pull ~100 days of daily prices per holding
python cli.py show                        # latest close and market value
python cli.py stats                       # returns, volatility, drawdown, allocation
python -m pytest                          # run tests (offline)
```

## Architecture

```
cli.py                  command-line entry point
tracker/config.py       reads settings from .env
tracker/alpha_vantage.py  API client + JSON parser (handles Alpha Vantage's in-body errors)
tracker/db.py           SQLite access: holdings, prices, fetch_log
tracker/analytics.py    returns, volatility, max drawdown, allocation, portfolio report
tracker/schema.sql      table definitions
tests/                  offline tests using a saved sample response
```

Tables: `holdings` (what you own), `prices` (one row per symbol per trading day, primary key `(symbol, date)` so re-fetching never duplicates), `fetch_log` (every API call and its result).

## Metrics

| Metric | Definition |
|---|---|
| 1-day return | Last close / previous close − 1 |
| Period return | Last close / first stored close − 1 (about 100 trading days) |
| Volatility (annualized) | Sample std dev of daily returns × √252 |
| Max drawdown | Worst peak-to-trough fall over the window |
| Weight | Position value / total portfolio value |
| Vs cost | Market value / (shares × cost basis) − 1 |

Portfolio-level history assumes today's share counts were held for the whole window. Portfolio volatility is usually lower than the average holding's, because the holdings don't all move together (diversification).

## Notes

- Free tier: 25 requests/day, ~5/minute. One `fetch` uses one request per holding, with a 12-second pause between them.
- The API key lives in `.env`, which is git-ignored.
