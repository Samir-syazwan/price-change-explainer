"""Start the system: serve the page on 127.0.0.1 and open the browser.

    python -m pce.launcher            (developers, from the src folder)
    PriceChangeExplainer.exe          (installed system; the shortcut runs this)

Closing this window stops the system.
"""
from __future__ import annotations

import argparse
import socket
import sys
import threading
import webbrowser

PREFERRED_PORT = 8765


def free_port(preferred: int = PREFERRED_PORT) -> int:
    """Use the usual port if it is free, otherwise let Windows pick a free one."""
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("no free port")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Start Price Change Explainer.")
    ap.add_argument("--port", type=int, default=PREFERRED_PORT)
    ap.add_argument("--no-browser", action="store_true", help="do not open the browser")
    args = ap.parse_args(argv)

    from waitress import serve
    from .app import create_app

    print("Price Change Explainer is starting. Reading the files can take a few seconds...")
    app = create_app()
    port = free_port(args.port)
    url = f"http://127.0.0.1:{port}/"
    print(f"\n  Open {url} in your browser if it does not open by itself.")
    print("  Keep this window open while you use the system. Close it to stop.\n")
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        serve(app, host="127.0.0.1", port=port, threads=8, ident="PriceChangeExplainer")
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
