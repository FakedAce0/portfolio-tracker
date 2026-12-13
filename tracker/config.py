"""Settings loaded from environment variables (via a local .env file)."""
import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def _number_setting(name: str, default: float, kind=float):
    """A missing or mistyped number falls back to the default instead of crashing."""
    try:
        return max(0, kind(os.getenv(name, "")))
    except ValueError:
        return default


API_KEY = os.getenv("ALPHA_VANTAGE_API_KEY", "")
DB_PATH = Path(os.getenv("DB_PATH", PROJECT_ROOT / "data" / "portfolio.db"))
# Free tier allows ~5 requests/minute, so wait between symbols.
REQUEST_PAUSE_SECONDS = _number_setting("REQUEST_PAUSE_SECONDS", 12.0)
# Optional: AI portfolio summary. Without a key the app shows a summary written by code.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "").strip() or "gemini-3.5-flash-lite"
LLM_DAILY_LIMIT = _number_setting("LLM_DAILY_LIMIT", 20, int)
# Signs the Flask session cookie (which holds the CSRF token). Must be long and random.
SECRET_KEY = os.getenv("SECRET_KEY", "")
