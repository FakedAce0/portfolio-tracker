"""Command-line interface for the portfolio tracker.

Usage:
    python cli.py init                      Create the database tables
    python cli.py add AAPL 10 --cost 185.50 Add or update a holding
    python cli.py remove AAPL               Remove a holding
    python cli.py holdings                  List holdings
    python cli.py fetch                     Fetch daily prices for every holding
    python cli.py fetch MSFT                Fetch one symbol
    python cli.py show                      Latest close and market value per holding
"""
import argparse
import sys
import time

from tracker import config, db
from tracker.alpha_vantage import AlphaVantageError, fetch_daily, parse_daily


def cmd_init(conn, args):
    db.init_db(conn)
    print(f"Database ready at {config.DB_PATH}")


def cmd_add(conn, args):
    db.upsert_holding(conn, args.symbol, args.shares, args.cost)
    print(f"Saved {args.symbol.upper()}: {args.shares} shares")


def cmd_remove(conn, args):
    n = db.remove_holding(conn, args.symbol)
    print(f"Removed {args.symbol.upper()}" if n else f"{args.symbol.upper()} not found")


def cmd_holdings(conn, args):
    rows = db.list_holdings(conn)
    if not rows:
        print("No holdings yet. Try: python cli.py add AAPL 10")
        return
    print(f"{'SYMBOL':<8}{'SHARES':>10}{'COST/SH':>12}")
    for r in rows:
        cost = f"{r['cost_basis']:.2f}" if r["cost_basis"] is not None else "-"
        print(f"{r['symbol']:<8}{r['shares']:>10g}{cost:>12}")


def cmd_fetch(conn, args):
    symbols = [args.symbol.upper()] if args.symbol else [r["symbol"] for r in db.list_holdings(conn)]
    if not symbols:
        print("No holdings to fetch. Add one first.")
        return
    failures = 0
    for i, symbol in enumerate(symbols):
        if i:
            time.sleep(config.REQUEST_PAUSE_SECONDS)  # respect the free-tier rate limit
        try:
            bars = parse_daily(fetch_daily(symbol, config.API_KEY))
            n = db.save_prices(conn, symbol, bars)
            db.log_fetch(conn, symbol, n, "ok")
            print(f"{symbol}: saved {n} days ({bars[0]['date']} to {bars[-1]['date']})")
        except Exception as exc:  # keep going if one symbol fails
            failures += 1
            db.log_fetch(conn, symbol, 0, "error", str(exc))
            print(f"{symbol}: FAILED - {exc}", file=sys.stderr)
    if failures:
        sys.exit(1)


def cmd_show(conn, args):
    rows = db.latest_prices(conn)
    if not rows:
        print("No prices yet. Run: python cli.py fetch")
        return
    total = sum(r["market_value"] for r in rows)
    print(f"{'SYMBOL':<8}{'SHARES':>10}{'DATE':>13}{'CLOSE':>11}{'VALUE':>13}")
    for r in rows:
        print(f"{r['symbol']:<8}{r['shares']:>10g}{r['date']:>13}{r['close']:>11.2f}{r['market_value']:>13,.2f}")
    print(f"{'TOTAL':<42}{total:>13,.2f}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Portfolio tracker")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init").set_defaults(func=cmd_init)

    p = sub.add_parser("add")
    p.add_argument("symbol")
    p.add_argument("shares", type=float)
    p.add_argument("--cost", type=float, default=None, help="average cost per share")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("remove")
    p.add_argument("symbol")
    p.set_defaults(func=cmd_remove)

    sub.add_parser("holdings").set_defaults(func=cmd_holdings)

    p = sub.add_parser("fetch")
    p.add_argument("symbol", nargs="?")
    p.set_defaults(func=cmd_fetch)

    sub.add_parser("show").set_defaults(func=cmd_show)

    args = parser.parse_args(argv)
    conn = db.connect(config.DB_PATH)
    db.init_db(conn)  # safe to run every time; tables use IF NOT EXISTS
    try:
        args.func(conn, args)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
