# Portfolio Tracker

Tracks a stock portfolio: pulls daily prices from the Alpha Vantage API, stores them in SQLite, calculates returns, volatility and allocation, and shows them on a local Flask dashboard with a plain-English summary (optionally AI-written).

**Status:** Milestones 1–4 of 5 done (API + SQL storage, portfolio analytics, web dashboard, AI summary).

## Setup (macOS)

```bash
cd portfolio-tracker
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then paste your Alpha Vantage key into .env
python -c "import secrets; print(secrets.token_hex(32))"   # paste the output into .env as SECRET_KEY=...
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
python cli.py summary                     # plain-English summary
python -m pytest                          # run tests (offline)
```

## Dashboard

```bash
python app.py
```

Then open http://127.0.0.1:5000. The page shows summary tiles (value, returns, volatility, drawdown, gain vs cost), a concentration warning above 40%, a portfolio-value chart, each holding indexed to 100, and the holdings table. Holdings can be added, updated and removed from the page; prices are still fetched from the terminal with `python cli.py fetch` so the page never spends the API's daily quota.

## Summary

The summary covers what moved, concentration risk and volatility. It works with no extra setup: code writes it from the calculated numbers.

For an AI-written version, get a free key at https://aistudio.google.com/apikey, add `GEMINI_API_KEY=...` to `.env`, restart, and press **Write AI summary** (or run `python cli.py summary`).

- **Code does the math.** The model receives already-formatted figures and only words them.
- **Replies are checked.** A reply is discarded, and the code-written summary stays, if it has a figure that was not calculated, a reversed "rose"/"fell" (including "a 2% gain" or "+2%" forms), a dollar amount, a move given to the wrong stock in the form the prompt asks for ("MSFT fell 2.93%"), or if it leaves out the latest day's biggest rise or fall. A wrong pairing in looser wording can still slip through, so the table remains the source of truth. Each discarded reply counts toward the daily limit, and the reason is saved in `llm_log`.
- **Data sent:** tickers, percentages, dates and the number of trading days. No share counts or dollar amounts. On Gemini's free tier Google may use this data to improve its products; requests are sent with `store: false`.
- **Cost controls:** requests happen only when you ask, unchanged data reuses the saved text, at most 20 attempts per 24 hours (`LLM_DAILY_LIMIT`), one attempt per click, and capped output length.

## Architecture

```
cli.py                  command-line entry point
tracker/config.py       reads settings from .env
tracker/alpha_vantage.py  API client + JSON parser (handles Alpha Vantage's in-body errors)
tracker/db.py           SQLite access: holdings, prices, fetch_log
tracker/validation.py   ticker/position validation, secret redaction
tracker/analytics.py    returns, volatility, max drawdown, allocation, portfolio report
tracker/summary.py      summary facts, number check, saved summaries, daily cap
tracker/gemini.py       Gemini API client
tracker/charts.py       server-side SVG line charts (no JavaScript)
tracker/web.py          Flask app: routes, CSRF, security headers
tracker/templates/      Jinja templates (autoescaped)
tracker/static/         stylesheet (light and dark mode)
app.py                  starts the dashboard on 127.0.0.1:5000
tracker/schema.sql      table definitions
tests/                  offline tests using a saved sample response
```

Tables: `holdings` (what you own), `prices` (one row per symbol per trading day, primary key `(symbol, date)` so re-fetching never duplicates), `fetch_log` (every price API call and its result), `llm_log` (every AI request and its token use), `summaries` (saved AI text).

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

## Security

- **Secrets:** the API key is read from `.env` (git-ignored) and never hard-coded. Error messages are redacted before they are printed or written to `fetch_log`, because HTTP library errors include the request URL and its `apikey` parameter.
- **LLM key:** read from `.env`, sent in a request header (never the URL), redirects disabled, redacted from errors. The browser never receives it.
- **SQL injection:** every query uses parameter binding (`?`); user input is never formatted into SQL.
- **Input validation:** tickers must match `[A-Z0-9.-]`, 1–10 characters; share counts and cost basis must be positive numbers. Validation runs in the data layer, so every caller is covered.
- **Network:** HTTPS only, 30-second timeout, response body checked for API error messages.
- **Dependencies:** pinned in `requirements.txt`; check for known vulnerabilities with `pip install pip-audit && pip-audit`.
- **Web dashboard:**
  - Listens on `127.0.0.1` only and never runs Flask's debug mode (its debugger can run code from the browser).
  - `SECRET_KEY` comes from `.env`; the app refuses to start without a key of at least 32 characters.
  - Every form carries a CSRF token stored in the signed session and checked with a constant-time compare; the session cookie is `HttpOnly` and `SameSite=Strict`.
  - Jinja autoescaping renders all user input as text. Charts are drawn as SVG on the server, so the Content-Security-Policy allows no scripts at all (`default-src 'none'`) and loads nothing from other sites.
  - Also sends `X-Frame-Options: DENY`, `nosniff`, `no-referrer` and `no-store`, caps request bodies at 16 KB, and shows a plain error page instead of a traceback. Requests with a `Host` other than `127.0.0.1` or `localhost` are refused (blocks DNS rebinding).
- **Tests:** `tests/test_security.py` checks that the key never leaks, bad input is rejected, and injection strings are treated as data. `tests/test_web.py` checks CSRF rejection, escaping, headers, cookie flags and the startup key check.

## Notes

- Free tier: 25 requests/day, ~5/minute. One `fetch` uses one request per holding, with a 12-second pause between them.
- The API key lives in `.env`, which is git-ignored.
