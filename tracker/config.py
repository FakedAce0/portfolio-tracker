"""Settings loaded from environment variables (via a local .env file)."""
import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

API_KEY = os.getenv("ALPHA_VANTAGE_API_KEY", "")
DB_PATH = Path(os.getenv("DB_PATH", PROJECT_ROOT / "data" / "portfolio.db"))
# Free tier allows ~5 requests/minute, so wait between symbols.
REQUEST_PAUSE_SECONDS = float(os.getenv("REQUEST_PAUSE_SECONDS", "12"))
# Signs the Flask session cookie (which holds the CSRF token). Must be long and random.
SECRET_KEY = os.getenv("SECRET_KEY", "")
