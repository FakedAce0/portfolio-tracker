import pytest

from tracker import config


@pytest.fixture(autouse=True)
def no_real_llm_key(monkeypatch):
    """Tests never use the key from your .env, so they can't send requests to Google."""
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
