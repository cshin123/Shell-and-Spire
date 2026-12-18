"""Tallow Scales: the Port's weighing service.

A tiny web app that needs no third-party packages, so the trials are about shipping it,
not about installing it.

    python app.py                      serves on port 8000 (or $PORT)
    GET /health                        {"status": "ok"}
    GET /weigh?grams=1500              {"grams": 1500.0, "kg": 1.5, "pounds": 3.31, "verdict": "fair"}
"""
import json
import os
import signal
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from scales import weigh


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/health":
            return self._send(200, {"status": "ok"})
        if url.path == "/weigh":
            try:
                grams = float(parse_qs(url.query)["grams"][0])
                return self._send(200, weigh(grams))
            except (KeyError, ValueError):
                return self._send(400, {"error": "use /weigh?grams=1500 (a number, not below zero)"})
        return self._send(404, {"error": "not found: try /health or /weigh?grams=1500"})

    def _send(self, status: int, body: dict):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):  # to stdout, so `docker logs` shows every request
        print(f"{self.address_string()} {fmt % args}", flush=True)


def main():
    port = int(os.environ.get("PORT", "8000"))
    # In a container this program is PID 1, which ignores SIGTERM unless it asks for it.
    # Without this, `docker stop` waits 10 seconds and then kills it.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"Tallow Scales listening on port {port}", flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
