# Portfolio Tracker

Tracks a stock portfolio: pulls daily prices from the Alpha Vantage API, stores them in SQLite, and (in later milestones) calculates returns, volatility and allocation, serves a Flask dashboard, and writes an AI summary.

**Status:** Milestone 1 of 5 done (API + SQL storage).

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
python -m pytest                          # run tests (offline)
```

## Architecture

```
cli.py                  command-line entry point
tracker/config.py       reads settings from .env
tracker/alpha_vantage.py  API client + JSON parser (handles Alpha Vantage's in-body errors)
tracker/db.py           SQLite access: holdings, prices, fetch_log
tracker/schema.sql      table definitions
tests/                  offline tests using a saved sample response
```

Tables: `holdings` (what you own), `prices` (one row per symbol per trading day, primary key `(symbol, date)` so re-fetching never duplicates), `fetch_log` (every API call and its result).

## Notes

- Free tier: 25 requests/day, ~5/minute. One `fetch` uses one request per holding, with a 12-second pause between them.
- The API key lives in `.env`, which is git-ignored.
