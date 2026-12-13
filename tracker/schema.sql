-- Portfolio tracker schema (SQLite)

-- What you own. One row per ticker.
CREATE TABLE IF NOT EXISTS holdings (
    symbol      TEXT PRIMARY KEY,          -- e.g. 'AAPL'
    shares      REAL NOT NULL CHECK (shares > 0),
    cost_basis  REAL,                      -- average price paid per share (optional)
    added_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Daily OHLCV bars from the market-data API. One row per ticker per trading day.
CREATE TABLE IF NOT EXISTS prices (
    symbol      TEXT NOT NULL,
    date        TEXT NOT NULL,             -- ISO date 'YYYY-MM-DD'
    open        REAL NOT NULL,
    high        REAL NOT NULL,
    low         REAL NOT NULL,
    close       REAL NOT NULL,
    volume      INTEGER NOT NULL,
    fetched_at  TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (symbol, date)
);

-- Audit trail of every API call, useful for debugging and for staying under the daily limit.
CREATE TABLE IF NOT EXISTS fetch_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol      TEXT NOT NULL,
    fetched_at  TEXT NOT NULL DEFAULT (datetime('now')),
    rows_saved  INTEGER NOT NULL,
    status      TEXT NOT NULL,             -- 'ok' or 'error'
    message     TEXT
);

-- One row per LLM request attempt. Used for the daily cap and to see token usage.
CREATE TABLE IF NOT EXISTS llm_log (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    model         TEXT NOT NULL,
    status        TEXT NOT NULL,           -- 'pending', 'ok', 'error' or 'rejected'
    message       TEXT,
    input_tokens  INTEGER,
    output_tokens INTEGER
);

-- Saved AI summaries, keyed by a hash of the facts, so unchanged data costs no new call.
CREATE TABLE IF NOT EXISTS summaries (
    facts_hash  TEXT PRIMARY KEY,
    model       TEXT NOT NULL,
    text        TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
