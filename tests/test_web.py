"""Flask dashboard tests: pages render, forms work, and the web security rules hold."""
import re

import pytest

from tracker import charts, db
from tracker.web import create_app

SECRET = "x" * 64


def _bars(start_price, days=5):
    return [
        {"date": f"2026-12-0{i + 1}", "open": p, "high": p, "low": p, "close": p, "volume": 1000}
        for i, p in enumerate(start_price + i for i in range(days))
    ]


@pytest.fixture
def app(tmp_path):
    path = tmp_path / "test.db"
    conn = db.connect(path)
    db.init_db(conn)
    db.upsert_holding(conn, "AAPL", 10, 100)
    db.upsert_holding(conn, "MSFT", 5, 200)
    db.save_prices(conn, "AAPL", _bars(100))
    db.save_prices(conn, "MSFT", _bars(200))
    conn.close()
    app = create_app(db_path=path, secret_key=SECRET)
    app.config["DB_FILE"] = path
    return app


@pytest.fixture
def client(app):
    return app.test_client()


def _token(client):
    html = client.get("/").get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def _symbols(app):
    conn = db.connect(app.config["DB_FILE"])
    try:
        return [r["symbol"] for r in db.list_holdings(conn)]
    finally:
        conn.close()


# ---------- pages ----------

def test_dashboard_renders_table_and_charts(client):
    resp = client.get("/")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "AAPL" in html and "MSFT" in html
    assert html.count('<svg class="chart"') == 2
    assert "$2,060.00" in html     # 10 x 104 + 5 x 204 (latest closes)


def test_empty_database_shows_guidance(tmp_path):
    client = create_app(db_path=tmp_path / "empty.db", secret_key=SECRET).test_client()
    html = client.get("/").get_data(as_text=True)
    assert "No holdings yet" in html
    assert "<svg" not in html


# ---------- forms ----------

def test_add_holding_with_csrf_token(app, client):
    resp = client.post("/holdings", data={"csrf_token": _token(client), "symbol": "voo", "shares": "3"})
    assert resp.status_code == 302
    assert "VOO" in _symbols(app)


def test_remove_holding(app, client):
    client.post("/holdings/MSFT/delete", data={"csrf_token": _token(client)})
    assert _symbols(app) == ["AAPL"]


@pytest.mark.parametrize("form", [
    {"symbol": "AAPL; DROP TABLE holdings", "shares": "1"},
    {"symbol": "AAPL", "shares": "-5"},
    {"symbol": "AAPL", "shares": "abc"},
    {"symbol": "AAPL", "shares": "1", "cost": "0"},
])
def test_invalid_input_rejected_with_message(app, client, form):
    resp = client.post("/holdings", data={"csrf_token": _token(client), **form}, follow_redirects=True)
    assert resp.status_code == 200
    assert 'class="flash error"' in resp.get_data(as_text=True)
    assert _symbols(app) == ["AAPL", "MSFT"]


# ---------- security ----------

def test_post_without_csrf_token_is_rejected(app, client):
    client.get("/")
    resp = client.post("/holdings", data={"symbol": "VOO", "shares": "1"})
    assert resp.status_code == 400
    assert "VOO" not in _symbols(app)


def test_post_with_wrong_csrf_token_is_rejected(app, client):
    _token(client)
    resp = client.post("/holdings/AAPL/delete", data={"csrf_token": "forged"})
    assert resp.status_code == 400
    assert "AAPL" in _symbols(app)


def test_delete_requires_post(client):
    assert client.get("/holdings/AAPL/delete").status_code == 405


def test_user_input_is_autoescaped(client):
    # The symbol is rejected, but the error message echoes it back; it must render as text.
    client.post("/holdings", data={"csrf_token": _token(client), "symbol": "<script>", "shares": "1"})
    html = client.get("/").get_data(as_text=True)
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_security_headers(client):
    headers = client.get("/").headers
    assert "script-src" not in headers["Content-Security-Policy"]          # falls back to default-src 'none'
    assert "default-src 'none'" in headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["X-Content-Type-Options"] == "nosniff"


def test_session_cookie_flags(client):
    _token(client)
    cookie = client.get_cookie("session")
    assert cookie.http_only and cookie.same_site == "Strict"


def test_page_has_no_scripts_or_external_resources(client):
    html = client.get("/").get_data(as_text=True)
    assert "<script" not in html
    assert "http://" not in html and "https://" not in html


@pytest.mark.parametrize("key", ["", None, "short"])
def test_app_refuses_to_start_without_strong_secret_key(tmp_path, key, monkeypatch):
    monkeypatch.setattr("tracker.config.SECRET_KEY", "")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app(db_path=tmp_path / "x.db", secret_key=key)


def test_debug_is_off_and_host_is_local():
    import app as entry
    src = open(entry.__file__).read()
    assert entry.HOST == "127.0.0.1"
    assert "debug=False" in src


def test_errors_do_not_leak_internals(client):
    html = client.get("/no-such-page").get_data(as_text=True)
    assert "Traceback" not in html and "Page not found" in html


# ---------- charts ----------

def test_nice_step():
    assert charts.nice_step(0.7) == 1
    assert charts.nice_step(13) == 20
    assert charts.nice_step(230) == 250
    assert charts.nice_step(4100) == 5000


def test_line_chart_geometry():
    c = charts.line_chart({"P": [("2026-12-01", 100), ("2026-12-02", 110), ("2026-12-03", 120)]})
    pts = c.lines[0].points
    assert pts[0].x == c.left and pts[-1].x == c.right      # spans the full width
    assert pts[0].y > pts[-1].y                              # rising values go up the screen
    ys = [y for y, _ in c.y_ticks]
    assert min(ys) <= pts[-1].y and max(ys) >= pts[0].y      # ticks cover the data


def test_line_chart_flat_series_and_empty():
    assert charts.line_chart({"P": [("2026-12-01", 5)]}) is None
    c = charts.line_chart({"P": [("2026-12-01", 50), ("2026-12-02", 50)]})
    assert c.lines[0].points[0].y == c.lines[0].points[1].y


def test_indexed_starts_at_100():
    assert charts.indexed([("a", 50), ("b", 55)]) == [("a", 100.0), ("b", pytest.approx(110.0))]


def test_money_filter_puts_sign_before_dollar(app):
    money = app.jinja_env.filters["money"]
    assert money(-1019.84) == "-$1,019.84" and money(5) == "$5.00" and money(None) == "–"


def test_foreign_host_header_is_rejected(client):
    # DNS rebinding: a malicious site points its own domain at 127.0.0.1.
    resp = client.get("/", headers={"Host": "evil.example:5000"})
    assert resp.status_code == 400
    assert client.get("/", headers={"Host": "127.0.0.1:5000"}).status_code == 200


def test_non_ascii_csrf_token_is_rejected_not_crashed(client):
    client.get("/")
    resp = client.post("/holdings", data={"csrf_token": "é", "symbol": "A", "shares": "1"})
    assert resp.status_code == 400
