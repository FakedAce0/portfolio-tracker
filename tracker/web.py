"""Flask dashboard: holdings table, portfolio charts, add/remove forms.

Security choices (see README, Security):
- Binds to 127.0.0.1 only and never runs in debug mode (app.py).
- SECRET_KEY comes from .env; the app refuses to start without one.
- Jinja autoescaping is on for every template, so user input renders as text.
- Every POST form carries a CSRF token tied to the session.
- Strict security headers: CSP with no scripts at all, no framing, no sniffing.
- All writes go through tracker.db, which validates input and binds SQL parameters.
"""
from __future__ import annotations

import hmac
import secrets

from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for

from tracker import analytics, charts, config, db, summary

CSP = (
    "default-src 'none'; style-src 'self'; img-src 'self'; "
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
)
MIN_SECRET_LENGTH = 32
# Only answer requests addressed to this machine by name. Blocks DNS rebinding,
# where a malicious site points its own domain at 127.0.0.1 to reach the app.
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}


def create_app(db_path=None, secret_key=None, llm_key=None) -> Flask:
    secret_key = secret_key if secret_key is not None else config.SECRET_KEY
    if len(secret_key or "") < MIN_SECRET_LENGTH:
        raise RuntimeError(
            "SECRET_KEY is missing or too short. Generate one with:\n"
            "  python -c \"import secrets; print(secrets.token_hex(32))\"\n"
            "and add it to .env as SECRET_KEY=<value>"
        )

    llm_key = llm_key if llm_key is not None else config.GEMINI_API_KEY
    model = config.GEMINI_MODEL

    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=secret_key,
        DB_PATH=str(db_path or config.DB_PATH),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        MAX_CONTENT_LENGTH=16 * 1024,   # forms are tiny; reject large bodies
    )

    # ---------- per-request database connection ----------

    def get_conn():
        if "conn" not in g:
            g.conn = db.connect(app.config["DB_PATH"])
            db.init_db(g.conn)
        return g.conn

    @app.teardown_appcontext
    def close_conn(_exc):
        conn = g.pop("conn", None)
        if conn is not None:
            conn.close()

    # ---------- Host check (runs before CSRF) ----------

    @app.before_request
    def check_host():
        if request.host.rsplit(":", 1)[0] not in ALLOWED_HOSTS:
            return "Invalid host", 400, {"Content-Type": "text/plain; charset=utf-8"}

    # ---------- CSRF ----------

    def csrf_token() -> str:
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return session["csrf"]

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def check_csrf():
        if request.method == "POST":
            sent = request.form.get("csrf_token", "")
            expected = session.get("csrf", "")
            if not expected or not hmac.compare_digest(sent.encode(), expected.encode()):
                abort(400, "Invalid or missing CSRF token. Reload the page and try again.")

    # ---------- security headers ----------

    @app.after_request
    def security_headers(resp):
        resp.headers["Content-Security-Policy"] = CSP
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Cache-Control"] = "no-store"
        return resp

    # ---------- routes ----------

    @app.get("/")
    def index():
        conn = get_conn()
        holdings = db.list_holdings(conn)
        report = error = None
        value_chart = index_chart = None
        ai_text = None
        summary_paragraphs = []
        try:
            report = analytics.build_report(conn)
        except ValueError as exc:
            error = str(exc)

        if report:
            facts = summary.build_facts(report)
            # Loading the page never calls the API; it only shows a summary already saved.
            ai_text = summary.cached_summary(conn, facts, model)
            summary_paragraphs = (
                [p.strip() for p in ai_text.split("\n") if p.strip()] if ai_text else summary.plain_summary(facts)
            )

            shares = {h.symbol: h.shares for h in report.holdings}
            history = db.price_history(conn, list(shares))
            slots = {s: i + 1 for i, s in enumerate(sorted(shares))}
            series = analytics.portfolio_value_series(history, shares)
            value_chart = charts.line_chart({"Portfolio": series}, fmt=lambda v: f"${v:,.0f}")
            if len(shares) <= charts.MAX_SERIES:
                window = {d for d, _ in series}
                idx = {
                    s: charts.indexed([(d, history[s][d]) for d in sorted(window)])
                    for s in sorted(shares)
                }
                index_chart = charts.line_chart(idx, fmt=lambda v: f"{v:.0f}", slots=slots)

        return render_template(
            "index.html", holdings=holdings, report=report, error=error,
            value_chart=value_chart, index_chart=index_chart,
            summary_paragraphs=summary_paragraphs, is_ai=bool(ai_text), model=model,
            llm_enabled=bool(llm_key), concentration_limit=analytics.CONCENTRATION_LIMIT,
        )

    @app.post("/holdings")
    def add_holding():
        try:
            symbol = request.form.get("symbol", "")
            shares = _to_float(request.form.get("shares"), "Shares")
            cost_raw = request.form.get("cost", "").strip()
            cost = _to_float(cost_raw, "Cost per share") if cost_raw else None
            db.upsert_holding(get_conn(), symbol, shares, cost)
            flash(f"Saved {symbol.strip().upper()}. Run 'python cli.py fetch' to load its prices.", "ok")
        except ValueError as exc:
            flash(str(exc), "error")
        return redirect(url_for("index"))

    @app.post("/holdings/<symbol>/delete")
    def delete_holding(symbol):
        try:
            n = db.remove_holding(get_conn(), symbol)
            flash(f"Removed {symbol.upper()}." if n else f"{symbol.upper()} not found.", "ok")
        except ValueError as exc:
            flash(str(exc), "error")
        return redirect(url_for("index"))

    @app.post("/summary")
    def write_summary():
        conn = get_conn()
        try:
            facts = summary.build_facts(analytics.build_report(conn))
            summary.ai_summary(conn, facts, llm_key, model, config.LLM_DAILY_LIMIT)
        except ValueError as exc:
            flash(str(exc), "error")
        except summary.SummaryError as exc:
            app.logger.warning("AI summary failed: %s %s", exc, exc.detail)
            flash(str(exc), "error")
        return redirect(url_for("index"))

    @app.errorhandler(400)
    def bad_request(err):
        return render_template("error.html", message=err.description), 400

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("error.html", message="Page not found."), 404

    @app.errorhandler(405)
    def not_allowed(_err):
        return render_template("error.html", message="Method not allowed."), 405

    @app.errorhandler(413)
    def too_large(_err):
        return render_template("error.html", message="Request too large."), 413

    @app.errorhandler(500)
    def server_error(_err):
        # Never show a traceback or internal detail to the browser.
        return render_template("error.html", message="Something went wrong. Check the terminal."), 500

    @app.template_filter("pct")
    def pct(x, sign=True):
        if x is None:
            return "–"
        return f"{x * 100:+.2f}%" if sign else f"{x * 100:.2f}%"

    @app.template_filter("money")
    def money(x):
        if x is None:
            return "–"
        return f"-${-x:,.2f}" if x < 0 else f"${x:,.2f}"

    return app


def _to_float(raw, field_name: str) -> float:
    try:
        return float(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{field_name} must be a number") from None
