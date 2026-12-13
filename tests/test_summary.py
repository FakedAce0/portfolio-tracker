"""AI summary: numbers come from code, the key stays private, calls are limited, no key never crashes."""
import json
import re

import pytest
import requests

from tracker import analytics, config, db, summary
from tracker.web import create_app

KEY = "test-gemini-key-123456"
SECRET = "x" * 64
GOOD = "AAPL rose 5.77% and MSFT fell 2.93% on the latest day. AAPL is 87.2% of the portfolio."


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
        response = _reply(GOOD)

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


@pytest.mark.parametrize("text", [
    "AAPL fell 2.93% on the latest day.",          # MSFT's fall given to AAPL
    "MSFT rose 5.77% on the latest day.",          # AAPL's rise given to MSFT
    "The portfolio rose 5.77% on the latest day.", # a holding's move given to the portfolio
    "AAPL is up 87.2%.",                           # a weight presented as a move
    "MSFT's 2.93% gain led the day.",              # reversed, noun form
    "AAPL saw a decline of 5.77%.",                # reversed, noun form
    "MSFT returned -2.93% and AAPL +5.77%.",       # signs instead of rose/fell
])
def test_rejects_moves_on_the_wrong_subject_or_reversed(facts, text):
    assert summary.check_numbers(text, facts) is not None


@pytest.mark.parametrize("text", [
    "MSFT shares also fell 2.93%, while AAPL on the latest day rose 5.77%.",
    "AAPL rose and MSFT fell 2.93%.",                # the figure belongs to the nearer ticker
    "The portfolio's value rose 4.57% on the latest day and 8.53% over the period.",
    "MSFT makes up 12.8% of the portfolio and is down 0.50% for the period.",
    "AAPL was down 0.98% from its peak at one point.",
    "MSFT's 2.93% drop was the day's biggest fall.",
])
def test_accepts_moves_on_the_right_subject(facts, text):
    assert summary.check_numbers(text, facts) is None


def test_makes_up_is_a_weight_not_a_rise(facts):
    # Before the fix, a weight that happened to equal a fall ("fell 12.80%") read as "up 12.8%" reversed.
    facts["holdings"][0]["latest_day"] = "fell 12.80%"
    assert summary.check_numbers("MSFT makes up 12.8% of the portfolio.", facts) is None


# ---------- coverage: the reply must name the day's movers ----------

def test_reply_that_names_no_movers_is_rejected(conn, facts, api):
    # The first live summary did this: right figures, but no stock named.
    api.response = _reply("The portfolio rose 4.57% on the latest day and 8.53% over the period.")
    with pytest.raises(summary.SummaryError):
        _ask(conn, facts)
    message = conn.execute("SELECT message FROM llm_log").fetchone()["message"]
    assert "AAPL" in message and "biggest rise" in message


def test_both_movers_must_be_named(facts):
    assert "MSFT" in summary.check_reply("AAPL rose 5.77% on the latest day.", facts)
    assert summary.check_reply(GOOD, facts) is None


def test_single_holding_has_no_movers_to_name(tmp_path):
    conn = db.connect(tmp_path / "one.db")
    db.init_db(conn)
    db.upsert_holding(conn, "AAPL", 1)
    db.save_prices(conn, "AAPL", _bars([100, 101]))
    facts = summary.build_facts(analytics.build_report(conn))
    assert "latest_day_movers" not in facts
    assert summary.check_reply("The portfolio rose 1.00% over 2 trading days.", facts) is None


def test_plain_summary_passes_the_full_check(facts):
    assert summary.check_reply("\n".join(summary.plain_summary(facts)), facts) is None


def test_prompt_asks_for_movers_and_version_was_bumped():
    assert "latest_day_movers" in summary.SYSTEM_PROMPT and "ticker" in summary.SYSTEM_PROMPT
    assert summary.PROMPT_VERSION >= 2   # v1 summaries named no stocks; they must not be reused


def test_tickers_with_digits_are_not_treated_as_figures(facts):
    facts["holdings"][1]["symbol"] = "0700.HK"
    assert summary.check_numbers("0700.HK fell 2.93%.", facts) is None


# ---------- API call, key and cost controls ----------

def test_request_shape_and_key_stays_in_header(conn, facts, api):
    assert _ask(conn, facts) == GOOD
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


# ---------- "-ing" verb forms ----------

@pytest.mark.parametrize("text", [
    "AAPL rising 5.77%.",
    "AAPL gaining 5.77%.",
    "AAPL climbing by 5.77%.",
    "AAPL increasing 5.77%.",
    "AAPL jumping 5.77%.",
    "MSFT falling 2.93%.",
    "MSFT dropping 2.93%.",
    "MSFT declining 2.93%.",
    "MSFT losing 2.93%.",
    "MSFT sliding by 2.93%.",
    "MSFT shares Falling 2.93%.",
])
def test_ing_forms_with_the_right_figure_pass(facts, text):
    assert summary.check_numbers(text, facts) is None


@pytest.mark.parametrize("word", ["falling", "dropping", "declining", "losing", "sliding"])
def test_ing_fall_of_a_rise_is_reversed(facts, word):
    assert "reversed" in summary.check_numbers(f"AAPL was {word} 5.77%.", facts)


@pytest.mark.parametrize("word", ["rising", "gaining", "climbing", "increasing", "jumping"])
def test_ing_rise_of_a_fall_is_reversed(facts, word):
    assert "reversed" in summary.check_numbers(f"MSFT was {word} 2.93%.", facts)


@pytest.mark.parametrize("text", ["AAPL falling 2.93%.", "MSFT rising 5.77%.", "The portfolio dropping 2.93%."])
def test_ing_move_on_the_wrong_subject_is_rejected(facts, text):
    assert "not" in (summary.check_numbers(text, facts) or "")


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
    api.response = _reply("AAPL rose 5.77%, MSFT fell 2.93%. <script>alert()</script>")
    html = _post_summary(_client(path, KEY)).get_data(as_text=True)
    assert "MSFT fell 2.93%" in html and "<script>" not in html and "&lt;script&gt;" in html
    assert "Not investment advice" in html


def test_failed_call_keeps_the_computed_summary(path, api):
    api.response = FakeResponse(429, text="quota")
    html = _post_summary(_client(path, KEY)).get_data(as_text=True)
    assert "free-tier limit" in html and "87.2% of value" in html


def test_summary_post_requires_csrf(path, api):
    assert _client(path, KEY).post("/summary").status_code == 400
    assert api.calls == []


def test_bad_number_settings_fall_back(monkeypatch):
    monkeypatch.setenv("LLM_DAILY_LIMIT", "lots")
    monkeypatch.setenv("REQUEST_PAUSE_SECONDS", "slow")
    assert config._number_setting("LLM_DAILY_LIMIT", 20, int) == 20
    assert config._number_setting("REQUEST_PAUSE_SECONDS", 12.0) == 12.0
