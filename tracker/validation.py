"""Input validation and secret redaction."""
import re

# Letters, digits, '.' and '-' (e.g. AAPL, BRK.B, RDS-A), 1 to 10 characters.
_SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,9}$")


def normalize_symbol(symbol: str) -> str:
    """Uppercase and validate a ticker. Rejects anything that isn't a plausible symbol."""
    s = (symbol or "").strip().upper()
    if not _SYMBOL_RE.fullmatch(s):
        raise ValueError(f"Invalid ticker symbol: {symbol!r}")
    return s


# Far above any real position, low enough that totals can't overflow to infinity.
MAX_SHARES = 1_000_000_000
MAX_COST_PER_SHARE = 10_000_000


def validate_position(shares: float, cost_basis: float | None) -> None:
    # Written as range checks so NaN (which fails every comparison) and infinity are rejected too.
    if not 0 < shares <= MAX_SHARES:
        raise ValueError(f"Shares must be a positive number no larger than {MAX_SHARES:,}")
    if cost_basis is not None and not 0 < cost_basis <= MAX_COST_PER_SHARE:
        raise ValueError(f"Cost basis must be a positive number no larger than {MAX_COST_PER_SHARE:,}")


def redact(text: str, secret: str | None) -> str:
    """Remove a secret (e.g. the API key) from text before it is printed or stored."""
    if secret:
        text = text.replace(secret, "***")
    return re.sub(r"(apikey=)[^&\s]+", r"\1***", text, flags=re.IGNORECASE)
