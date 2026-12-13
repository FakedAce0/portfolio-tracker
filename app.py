"""Run the dashboard locally: python app.py, then open http://127.0.0.1:5000

Binds to 127.0.0.1 only (not reachable from other machines) and never uses debug
mode, because Flask's debugger allows running code from the browser.
"""
import sys

from tracker.web import create_app

HOST = "127.0.0.1"
PORT = 5000


def main():
    try:
        app = create_app()
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"Dashboard: http://{HOST}:{PORT}  (Ctrl+C to stop)")
    app.run(host=HOST, port=PORT, debug=False)


if __name__ == "__main__":
    main()
