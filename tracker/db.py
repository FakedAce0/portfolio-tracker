"""SQLite access layer: connect, create tables, read and write holdings and prices."""
import sqlite3
from pathlib import Path

from tracker.validation import normalize_symbol, validate_position

SCHEMA_FILE = Path(__file__).with_name("schema.sql")


def connect(db_path) -> sqlite3.Connection:
    db_path = Path(db_path)
    if str(db_path) != ":memory:":
        db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_FILE.read_text())
    conn.commit()


# ---------- holdings ----------

def upsert_holding(conn, symbol: str, shares: float, cost_basis: float | None = None) -> None:
    symbol = normalize_symbol(symbol)
    validate_position(shares, cost_basis)
    conn.execute(
        """
        INSERT INTO holdings (symbol, shares, cost_basis) VALUES (?, ?, ?)
        ON CONFLICT(symbol) DO UPDATE SET shares = excluded.shares,
                                          cost_basis = excluded.cost_basis
        """,
        (symbol.upper(), shares, cost_basis),
    )
    conn.commit()


def remove_holding(conn, symbol: str) -> int:
    cur = conn.execute("DELETE FROM holdings WHERE symbol = ?", (normalize_symbol(symbol),))
    conn.commit()
    return cur.rowcount


def list_holdings(conn) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM holdings ORDER BY symbol").fetchall()


# ---------- prices ----------

def save_prices(conn, symbol: str, bars: list[dict]) -> int:
    """Insert or update daily bars. Re-running a fetch never creates duplicates."""
    conn.executemany(
        """
        INSERT INTO prices (symbol, date, open, high, low, close, volume)
        VALUES (:symbol, :date, :open, :high, :low, :close, :volume)
        ON CONFLICT(symbol, date) DO UPDATE SET
            open = excluded.open, high = excluded.high, low = excluded.low,
            close = excluded.close, volume = excluded.volume,
            fetched_at = datetime('now')
        """,
        [{**bar, "symbol": normalize_symbol(symbol)} for bar in bars],
    )
    conn.commit()
    return len(bars)


def log_fetch(conn, symbol: str, rows_saved: int, status: str, message: str | None = None) -> None:
    conn.execute(
        "INSERT INTO fetch_log (symbol, rows_saved, status, message) VALUES (?, ?, ?, ?)",
        (symbol.upper(), rows_saved, status, message),
    )
    conn.commit()


def latest_prices(conn) -> list[sqlite3.Row]:
    """Most recent close for each held symbol, with position value."""
    return conn.execute(
        """
        SELECT h.symbol, h.shares, p.date, p.close,
               ROUND(h.shares * p.close, 2) AS market_value
        FROM holdings h
        JOIN prices p ON p.symbol = h.symbol
        WHERE p.date = (SELECT MAX(date) FROM prices WHERE symbol = h.symbol)
        ORDER BY market_value DESC
        """
    ).fetchall()


def price_history(conn, symbols: list[str]) -> dict[str, dict[str, float]]:
    """Closing prices as {symbol: {date: close}} for the given symbols.

    The IN (...) list is built from '?' placeholders only; values are still bound as parameters.
    """
    history: dict[str, dict[str, float]] = {s: {} for s in symbols}
    if not symbols:
        return history
    placeholders = ",".join("?" * len(symbols))
    rows = conn.execute(
        f"SELECT symbol, date, close FROM prices WHERE symbol IN ({placeholders}) ORDER BY date",
        symbols,
    )
    for r in rows:
        history[r["symbol"]][r["date"]] = r["close"]
    return history


def price_counts(conn) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT symbol, COUNT(*) AS days, MIN(date) AS first, MAX(date) AS last
        FROM prices GROUP BY symbol ORDER BY symbol
        """
    ).fetchall()
