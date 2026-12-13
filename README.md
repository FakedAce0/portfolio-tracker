# Portfolio Tracker

See how your stock portfolio is doing and how risky it is, on a dashboard that runs on your own computer. It pulls daily prices from Alpha Vantage, stores them in SQLite, calculates returns, volatility, drawdown and allocation, and explains them in plain English.

![Dashboard with summary tiles, a concentration warning, a written summary and a portfolio value chart](docs/dashboard.png)

*Screenshots use made-up sample prices, not real market data.*

## What you get

- **Performance:** latest-day and whole-period returns, and gain against what you paid.
- **Risk:** annualized volatility, largest drop from a peak, and a warning when one stock is more than 40% of the portfolio.
- **A plain-English summary:** written by code, or optionally by Google's Gemini with every figure checked against the calculations.
- **Two ways in:** a web dashboard and a command line.

![Chart comparing holdings indexed to 100, above the holdings table](docs/holdings.png)

## Before you start

You need:

- Python 3.10 or newer (tested on 3.13 and 3.14)
- Git
- A free [Alpha Vantage API key](https://www.alphavantage.co/support/api-key)
- Optional, for AI summaries: a free [Gemini API key](https://aistudio.google.com/apikey)

The commands below are for macOS.

## Setup

1. Download the code and install what it needs:

   ```bash
   git clone https://github.com/FakedAce0/portfolio-tracker.git
   cd portfolio-tracker
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env
   ```

2. Generate a secret key for the dashboard:

   ```bash
   python -c "import secrets; print(secrets.token_hex(32))"
   ```

3. Open `.env` in a text editor (`open -e .env`) and fill in:

   ```
   ALPHA_VANTAGE_API_KEY=your Alpha Vantage key
   SECRET_KEY=the output from step 2
   ```

## Quick start

Add your holdings. The cost per share is optional.

```bash
python cli.py add AAPL 10 --cost 185.50
python cli.py add MSFT 5 --cost 410
```

Download about 100 trading days of prices, then start the dashboard:

```bash
python cli.py fetch
python app.py
```

Open http://127.0.0.1:5000. Press Ctrl+C in the terminal to stop the dashboard.

In a new terminal window, run `cd portfolio-tracker` and `source .venv/bin/activate` before any other command.

## Using the tracker

### Dashboard

You can add, update and remove holdings on the page. Prices are only downloaded from the terminal, so that loading the page never uses up your daily API quota. After adding a stock, run `python cli.py fetch` and reload.

The **Gain vs cost** tile needs a cost per share on every holding.

### Command line

| Command | What it does |
|---|---|
| `python cli.py add AAPL 10 --cost 185.50` | Add a holding, or replace its shares and cost |
| `python cli.py remove AAPL` | Remove a holding |
| `python cli.py holdings` | List your holdings |
| `python cli.py fetch` | Download prices for every holding |
| `python cli.py fetch MSFT` | Download prices for one stock |
| `python cli.py show` | Latest close and market value |
| `python cli.py stats` | Returns, volatility, drawdown and allocation |
| `python cli.py summary` | Plain-English summary |

To update your numbers, run `python cli.py fetch` again. It never creates duplicate days.

## AI summary (optional)

The summary covers what moved, concentration risk and volatility. Without any setup, code writes it from the calculated numbers.

For an AI-written version, add `GEMINI_API_KEY=your key` to `.env`, restart the dashboard, and press **Write AI summary** (or run `python cli.py summary`).

**The code does the math.** The model receives figures that are already calculated and formatted, and only puts them into sentences. Its reply is then checked and discarded if it:

- contains a figure that was not calculated, or a dollar amount
- reverses a direction, such as reporting a fall as a rise
- gives one stock's move to another, when written directly ("MSFT fell 2.93%")
- leaves out the latest day's biggest rise or fall

The check cannot catch every mistake. A figure paired with the wrong stock in looser wording, or spelled out in words, can get through, so treat the table as the source of truth.

**What is sent to Google:** tickers, percentages, dates and the number of trading days. No share counts or dollar amounts. On Gemini's free tier, Google may use this data to improve its products.

**Cost controls:** a request happens only when you ask, unchanged data reuses the saved text, and there are at most 20 attempts per 24 hours (`LLM_DAILY_LIMIT`). Failed and discarded attempts count.

## How the numbers are calculated

| Metric | Definition |
|---|---|
| 1-day return | Last close / previous close − 1 |
| Period return | Last close / first close in the window − 1 |
| Volatility (annualized) | Sample standard deviation of daily returns × √252 |
| Max drawdown | Worst peak-to-trough fall in the period |
| Weight | Position value / total portfolio value |
| Vs cost | Market value / (shares × cost per share) − 1 |

Every figure uses the same window: the dates on which every holding has a price. If one stock's prices are more recent than another's, the dashboard shows figures as of the latest shared date until you fetch again.

Portfolio volatility is usually lower than the average of the individual stocks, because they don't all move together. This is the effect of diversification.

## Limitations

- **Prices are not adjusted for splits or dividends.** A stock split inside the period will look like a large drop, and dividends are not counted in returns.
- **History assumes you held today's share counts for the whole period.** Purchases and sales are not tracked.
- **The free Alpha Vantage plan** allows 25 requests a day. Each stock uses one, with a 12-second pause between stocks.
- **It is a single-user app for your own computer.** It has no login and is not meant to be put on the internet.
- **It is not investment advice.**

## Troubleshooting

| You see | What to do |
|---|---|
| `SECRET_KEY is missing or too short` | Repeat setup steps 2 and 3 |
| `ALPHA_VANTAGE_API_KEY is not set` | Add your key to `.env` |
| `FAILED` with a message about rate limits | You reached the free plan's limit. Wait and fetch again, tomorrow if you used all 25 |
| `Not enough price data` | Run `python cli.py fetch` |
| `Address already in use` | Another program is using port 5000. On macOS this can be AirPlay Receiver, which you can turn off in System Settings under General, AirDrop & Handoff |
| `ModuleNotFoundError` | Run `source .venv/bin/activate` |
| `Invalid or missing CSRF token` | Reload the page and try again |

## Architecture

```mermaid
flowchart LR
    AV[Alpha Vantage API] -->|daily prices| Client[alpha_vantage.py]
    Client --> DB[(SQLite)]
    CLI[cli.py] --> Client
    CLI <--> DB
    Web[Flask dashboard] <--> DB
    DB --> Analytics[analytics.py]
    Analytics --> Web
    Analytics --> Facts[summary.py]
    Facts -->|tickers and percentages| Gemini[Gemini API]
    Gemini -->|reply to be checked| Facts
    Facts --> Web
```

```
cli.py                   command-line entry point
app.py                   starts the dashboard on 127.0.0.1:5000
tracker/config.py        reads settings from .env
tracker/alpha_vantage.py price API client and JSON parser
tracker/db.py            SQLite access
tracker/schema.sql       table definitions
tracker/validation.py    input validation, secret redaction
tracker/analytics.py     returns, volatility, drawdown, allocation
tracker/summary.py       summary facts, reply checks, saved text, daily limit
tracker/gemini.py        Gemini API client
tracker/charts.py        server-side SVG charts (no JavaScript)
tracker/web.py           Flask routes, CSRF, security headers
tracker/templates/       page templates
tracker/static/          stylesheet (light and dark mode)
tests/                   offline tests
```

| Table | Holds |
|---|---|
| `holdings` | What you own |
| `prices` | One row per stock per trading day, keyed by `(symbol, date)` |
| `fetch_log` | Each price request and its result |
| `llm_log` | Each AI request and its token use |
| `summaries` | Saved AI text |

## Security

- **Secrets:** the API key is read from `.env` (git-ignored) and never hard-coded. Error messages are redacted before they are printed or written to `fetch_log`, because HTTP library errors include the request URL and its `apikey` parameter.
- **LLM key:** read from `.env`, sent in a request header (never the URL), redirects disabled, redacted from errors. The browser never receives it.
- **SQL injection:** every query uses parameter binding (`?`); user input is never formatted into SQL.
- **Input validation:** tickers must match `[A-Z0-9.-]`, 1–10 characters; share counts and cost basis must be positive numbers. Validation runs in the data layer, so every caller is covered.
- **Network:** HTTPS only, 30-second timeout, response body checked for API error messages.
- **Dependencies:** pinned in `requirements.txt`; check for known vulnerabilities with `pip install pip-audit && pip-audit -r requirements.txt`.
- **Web dashboard:**
  - Listens on `127.0.0.1` only and never runs Flask's debug mode (its debugger can run code from the browser).
  - `SECRET_KEY` comes from `.env`; the app refuses to start without a key of at least 32 characters.
  - Every form carries a CSRF token stored in the signed session and checked with a constant-time compare; the session cookie is `HttpOnly` and `SameSite=Strict`.
  - Jinja autoescaping renders all user input as text. Charts are drawn as SVG on the server, so the Content-Security-Policy allows no scripts at all (`default-src 'none'`) and loads nothing from other sites.
  - Also sends `X-Frame-Options: DENY`, `nosniff`, `no-referrer` and `no-store`, caps request bodies at 16 KB, and shows a plain error page instead of a traceback. Requests with a `Host` other than `127.0.0.1` or `localhost` are refused (blocks DNS rebinding).
- **Tests:** `tests/test_security.py` checks that the key never leaks, bad input is rejected, and injection strings are treated as data. `tests/test_web.py` checks CSRF rejection, escaping, headers, cookie flags and the startup key check.

## Running the tests

```bash
python -m pytest
```

The tests run offline and use no API quota.
