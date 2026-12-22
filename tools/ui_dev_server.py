#!/usr/bin/env python3
"""Serve the app's interface to a desktop browser, with the analyser behind it.

    python tools/ui_dev_server.py [--port 8765]

then open http://127.0.0.1:8765/ui/. The Android assets directory is served as it is;
``POST /api/analyze`` takes ``{"text": ..., "options": {...}}`` and answers with
`sktwords.mobile.analyze_json`, ``GET /api/info`` with `sktwords.mobile.info_json`. The
server listens on 127.0.0.1 only. For development, never for publishing.

A phone has no Monier-Williams data. To see what a phone shows on a machine that has it,
set SKTWORDS_DATA to a directory without ``mw``.
"""

from __future__ import annotations

import argparse
import functools
import json
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "android" / "app" / "src" / "main" / "assets"
sys.path.insert(0, str(ROOT))

from sktwords import mobile  # noqa: E402

MAX_BODY = 1 << 20


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                      ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                      ".html": "text/html; charset=utf-8", ".txt": "text/plain; charset=utf-8",
                      ".json": "application/json; charset=utf-8"}

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _json(self, body: str, status: int = 200) -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _refuse(self, status: int, message: str) -> None:
        self._json(json.dumps({"ok": False, "error": message}), status)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/info":
            self._json(mobile.info_json())
        elif path in ("/", "/ui"):
            self.send_response(302)
            self.send_header("Location", "/ui/")
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            super().do_GET()

    def do_POST(self):
        if self.path.split("?")[0] != "/api/analyze":
            return self._refuse(404, "There is nothing at this address.")
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 <= length <= MAX_BODY:
                self.close_connection = True
                return self._refuse(413, "The request is too long.")
            body = json.loads(self.rfile.read(length))
            text, options = body["text"], body.get("options") or {}
        except (ValueError, KeyError, TypeError, AttributeError):
            return self._refuse(400, "The request could not be read.")
        self._json(mobile.analyze_json(text, json.dumps(options)))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port),
                                 functools.partial(Handler, directory=str(ASSETS)))
    threading.Thread(target=lambda: print(mobile.warm_up(), flush=True), daemon=True).start()
    print(f"http://127.0.0.1:{server.server_address[1]}/ui/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
