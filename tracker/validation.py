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


def validate_position(shares: float, cost_basis: float | None) -> None:
    if not (shares > 0) or shares != shares or shares == float("inf"):
        raise ValueError("Shares must be a positive number")
    if cost_basis is not None and (not (cost_basis > 0) or cost_basis == float("inf")):
        raise ValueError("Cost basis must be a positive number")


def redact(text: str, secret: str | None) -> str:
    """Remove a secret (e.g. the API key) from text before it is printed or stored."""
    if secret:
        text = text.replace(secret, "***")
    return re.sub(r"(apikey=)[^&\s]+", r"\1***", text, flags=re.IGNORECASE)
