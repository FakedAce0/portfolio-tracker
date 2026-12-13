"""AI summary: numbers come from code, the key stays private, calls are limited, no key never crashes."""
import json
import re

import pytest
import requests

from tracker import analytics, config, db, gemini, summary
from tracker.web import create_app

KEY = "test-gemini-key-123456"
SECRET = "x" * 64


def _bars(closes):
    return [{"date": f"2026-12-0{i + 1}", "open": p, "high": p, "low": p, "close": p, "volume": 1}
            for i, p in enumerate(closes)]


@pytest.fixture
def path(tmp_path):
    path = tmp_path / "s.db"
    conn = db.connect(path)
    db.init_db(conn)
    db.upsert_holding(conn, "AAPL", 37, 100)
    db.upsert_holding(conn, "MSFT", 3, 200)
    db.save_prices(conn, "AAPL", _bars([100, 102, 101, 104, 110]))
    db.save_prices(conn, "MSFT", _bars([200, 204, 203, 205, 199]))
    conn.close()
    return path


@pytest.fixture
def conn(path):
    c = db.connect(path)
    yield c
    c.close()


@pytest.fixture
def facts(conn):
    return summary.build_facts(analytics.build_report(conn))


class FakeResponse:
    def __init__(self, status_code=200, body=None, text=""):
        self.status_code, self._body, self.text = status_code, body, text or json.dumps(body)

    def json(self):
        if self._body is None:
            raise ValueError("not json")
        return self._body


def _reply(text, status="completed"):
    return FakeResponse(body={
        "status": status,
        "steps": [{"type": "thought"}, {"type": "model_output", "content": [{"type": "text", "text": text}]}],
        "usage": {"total_input_tokens": 400, "total_output_tokens": 90},
    })


@pytest.fixture
def api(monkeypatch):
    """Replaces the network. Set api.response; api.calls records each request."""
    class Api:
        calls = []
        response = _reply("AAPL is the largest holding.")

    def post(url, **kwargs):
        Api.calls.append((url, kwargs))
        if isinstance(Api.response, Exception):
            raise Api.response
        return Api.response

    Api.calls = []
    monkeypatch.setattr(requests, "post", post)
    return Api


def _ask(conn, facts, key=KEY, limit=20):
    return summary.ai_summary(conn, facts, key, "test-model", limit)


# ---------- facts ----------

def test_facts_are_computed_and_formatted_in_code(facts):
    assert facts["concentration"] == {
        "limit": "40%", "largest_holding": "AAPL", "largest_weight": "87.2%", "above_limit": True}
    assert facts["holdings"][0]["latest_day"] == "rose 5.77%"       # 104 -> 110
    assert facts["holdings"][1]["latest_day"] == "fell 2.93%"       # 205 -> 199
    assert facts["period"]["trading_days"] == 5
    assert facts["latest_day_movers"]["biggest_fall"] == {"symbol": "MSFT", "move": "fell 2.93%"}


def test_request_contains_no_share_counts_or_dollar_amounts(conn, facts, api):
    _ask(conn, facts)
    sent = api.calls[0][1]["json"]["input"]
    for private in ("shares", "market_value", "cost", "gain", "4070", "4,070", "597", "$"):
        assert private not in sent


def test_plain_summary_passes_its_own_number_check(facts):
    text = "\n".join(summary.plain_summary(facts))
    assert "AAPL" in text and "87.2%" in text and "above the 40%" in text
    assert summary.check_numbers(text, facts) is None


# ---------- number check ----------

@pytest.mark.parametrize("text", [
    "AAPL rose 5.77% on the latest day and is 87.2% of the portfolio.",
    "MSFT fell 2.93 percent. The data covers 5 trading days, 2026-12-01 to 2026-12-05.",
])
def test_accepts_figures_from_the_facts(facts, text):
    assert summary.check_numbers(text, facts) is None


@pytest.mark.parametrize("text", [
    "AAPL rose 5.8% on the latest day.",          # rounded
    "AAPL is 90% of the portfolio.",              # invented
    "The other holdings make up 74.4%.",          # calculated by the model
    "MSFT rose 2.93% on the latest day.",         # reversed
    "The portfolio is worth $4,667.",             # dollars were never sent
    "Volatility is 5 percent.",                   # a day count used as a percentage
    "word " * 500,                                # too long
])
def test_rejects_figures_not_from_the_facts(facts, text):
    assert summary.check_numbers(text, facts) is not None


def test_tickers_with_digits_are_not_treated_as_figures(facts):
    facts["holdings"][1]["symbol"] = "0700.HK"
    assert summary.check_numbers("0700.HK fell 2.93%.", facts) is None


# ---------- API call, key and cost controls ----------

def test_request_shape_and_key_stays_in_header(conn, facts, api):
    assert _ask(conn, facts) == "AAPL is the largest holding."
    url, kwargs = api.calls[0]
    assert KEY not in url and KEY not in json.dumps(kwargs["json"])
    assert kwargs["headers"] == {"x-goog-api-key": KEY}
    assert kwargs["allow_redirects"] is False and kwargs["timeout"] == 30
    assert kwargs["json"]["store"] is False
    row = conn.execute("SELECT * FROM llm_log").fetchone()
    assert (row["status"], row["input_tokens"], row["output_tokens"]) == ("ok", 400, 90)


def test_unchanged_facts_reuse_the_saved_summary(conn, facts, api):
    assert _ask(conn, facts) == _ask(conn, facts)
    assert len(api.calls) == 1


def test_changed_holdings_need_a_new_summary(conn, facts, api):
    _ask(conn, facts)
    db.upsert_holding(conn, "MSFT", 30, 200)
    new_facts = summary.build_facts(analytics.build_report(conn))
    assert summary.cached_summary(conn, new_facts, "test-model") is None


def test_daily_limit_stops_calls_and_counts_failures(conn, facts, api):
    api.response = FakeResponse(500, text="boom")
    for _ in range(2):
        with pytest.raises(summary.SummaryError):
            _ask(conn, facts, limit=2)
    with pytest.raises(summary.SummaryError, match="Daily limit"):
        _ask(conn, facts, limit=2)
    assert len(api.calls) == 2


def test_rejected_reply_is_not_saved(conn, facts, api):
    api.response = _reply("AAPL is 99% of the portfolio.")
    with pytest.raises(summary.SummaryError, match="number check"):
        _ask(conn, facts)
    assert summary.cached_summary(conn, facts, "test-model") is None
    assert conn.execute("SELECT status FROM llm_log").fetchone()["status"] == "rejected"


@pytest.mark.parametrize("response", [
    FakeResponse(400, text=f"API key not valid: {KEY}"),
    FakeResponse(429, text="quota"),
    FakeResponse(302, text=""),
    FakeResponse(200, body=None, text="<html>"),
    FakeResponse(200, body=[1, 2]),
    _reply("cut off", status="incomplete"),
    requests.ConnectionError(f"failed with header {KEY}"),
])
def test_api_failures_are_handled_and_never_leak_the_key(conn, facts, api, response):
    api.response = response
    with pytest.raises(summary.SummaryError) as err:
        _ask(conn, facts)
    logged = conn.execute("SELECT message FROM llm_log").fetchone()["message"] or ""
    assert KEY not in str(err.value) + err.value.detail + logged


# ---------- web page ----------

def _client(path, key):
    return create_app(db_path=path, secret_key=SECRET, llm_key=key).test_client()


def _post_summary(client):
    html = client.get("/").get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
    return client.post("/summary", data={"csrf_token": token}, follow_redirects=True)


def test_no_key_shows_computed_summary_without_button_or_calls(path, api):
    resp = _client(path, "").get("/")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "no AI" in html and "87.2% of value" in html
    assert "Write AI summary" not in html and api.calls == []


def test_posting_without_a_key_does_not_crash(path, api):
    resp = _post_summary(_client(path, ""))
    assert resp.status_code == 200 and "No GEMINI_API_KEY" in resp.get_data(as_text=True)
    assert api.calls == []


def test_page_load_never_calls_the_api(path, api):
    html = _client(path, KEY).get("/").get_data(as_text=True)
    assert "Write AI summary" in html and api.calls == [] and KEY not in html


def test_button_writes_summary_and_output_is_escaped(path, api):
    api.response = _reply("AAPL leads. <script>alert()</script>")
    html = _post_summary(_client(path, KEY)).get_data(as_text=True)
    assert "AAPL leads." in html and "<script>" not in html and "&lt;script&gt;" in html
    assert "Not investment advice" in html


def test_failed_call_keeps_the_computed_summary(path, api):
    api.response = FakeResponse(429, text="quota")
    html = _post_summary(_client(path, KEY)).get_data(as_text=True)
    assert "free-tier limit" in html and "87.2% of value" in html


def test_summary_post_requires_csrf(path, api):
    assert _client(path, KEY).post("/summary").status_code == 400
    assert api.calls == []


def test_bad_limit_setting_falls_back(monkeypatch):
    monkeypatch.setenv("LLM_DAILY_LIMIT", "lots")
    assert config._int_setting("LLM_DAILY_LIMIT", 20) == 20
