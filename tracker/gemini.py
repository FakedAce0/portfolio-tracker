"""Minimal client for Google's Gemini Interactions API (plain HTTPS, no SDK)."""
from __future__ import annotations

import requests

from tracker.validation import redact

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
TIMEOUT_SECONDS = 30
MAX_OUTPUT_TOKENS = 2048  # includes the model's thinking tokens


class GeminiError(Exception):
    """str(exc) is safe to show in the browser; .detail (key removed) is for the terminal and log."""

    def __init__(self, message: str, detail: str = ""):
        super().__init__(message)
        self.detail = detail


def generate(system: str, prompt: str, api_key: str, model: str) -> tuple[str, dict]:
    """Send one request (no retries). Returns (text, usage)."""
    body = {
        "model": model,
        "system_instruction": system,
        "input": prompt,
        "store": False,  # the API keeps interactions unless told not to
        "generation_config": {"max_output_tokens": MAX_OUTPUT_TOKENS, "thinking_level": "low"},
    }
    try:
        # The key goes in a header, never the URL. No redirects, so it cannot be forwarded elsewhere.
        resp = requests.post(
            URL, json=body, headers={"x-goog-api-key": api_key},
            timeout=TIMEOUT_SECONDS, allow_redirects=False,
        )
    except (requests.RequestException, ValueError) as exc:
        raise GeminiError("Could not reach Gemini.", redact(str(exc), api_key)[:300]) from None

    if resp.status_code != 200:
        detail = f"HTTP {resp.status_code}: {redact(resp.text, api_key)[:300]}"
        if resp.status_code == 429:
            raise GeminiError("Gemini's free-tier limit was reached. Try again later.", detail)
        if resp.status_code >= 500:
            raise GeminiError("Gemini is unavailable right now. Try again later.", detail)
        raise GeminiError("Gemini rejected the request. Check GEMINI_API_KEY and GEMINI_MODEL in .env.", detail)

    try:
        data = resp.json()
        status = data.get("status")
        text = "".join(
            part["text"]
            for step in data.get("steps", []) if step.get("type") == "model_output"
            for part in step.get("content", []) if part.get("type") == "text"
        ).strip()
        usage = data.get("usage") or {}
    except (ValueError, TypeError, KeyError, AttributeError):
        raise GeminiError("Gemini sent a response the app could not read.") from None

    if status != "completed" or not text:
        raise GeminiError("Gemini did not return a complete summary.", f"status={status!r}")
    return text, usage
