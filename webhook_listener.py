"""
webhook_listener.py – Optional HTTP endpoint for status and alerts.
"""
from __future__ import annotations
import http.server
import json
import logging
import threading
import time
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger("trading.webhook")


class WebhookListener:
    def __init__(self, host="127.0.0.1", port=5555, status_fn=None, trades_fn=None, alert_fn=None):
        self.host, self.port = host, port
        self._status_fn = status_fn or (lambda: {})
        self._trades_fn = trades_fn or (lambda: [])
        self._alert_fn = alert_fn
        self._server = None
        listener = self

        class _Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/status":
                    self._respond(200, json.dumps(listener._status_fn(), default=str))
                elif self.path == "/trades":
                    self._respond(200, json.dumps(listener._trades_fn(), default=str))
                else:
                    self._respond(404, '{"error":"not found"}')

            def do_POST(self):
                if self.path == "/callback":
                    length = int(self.headers.get("Content-Length", 0))
                    raw = self.rfile.read(length)
                    payload = json.loads(raw) if raw else {}
                    if listener._alert_fn:
                        listener._alert_fn(payload)
                    self._respond(200, '{"ok":true}')
                else:
                    self._respond(404, '{"error":"not found"}')

            def _respond(self, code, body):
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *a):
                pass  # suppress default logging

        self._handler_cls = _Handler

    def start(self):
        self._server = http.server.HTTPServer((self.host, self.port), self._handler_cls)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        logger.info("Webhook listener on http://%s:%d", self.host, self.port)

    def stop(self):
        if self._server:
            self._server.shutdown()
