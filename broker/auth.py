"""
broker/auth.py – Kite Connect authentication flow.
"""
from __future__ import annotations
import http.server
import logging
import threading
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Optional
import yaml
from kiteconnect import KiteConnect

logger = logging.getLogger("trading.broker.auth")
CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yaml"


def load_config(path: Path = CONFIG_PATH) -> dict:
    with open(path, "r") as f:
        return yaml.safe_load(f)


def save_config(config: dict, path: Path = CONFIG_PATH):
    with open(path, "w") as f:
        yaml.safe_dump(config, f, default_flow_style=False, sort_keys=False)


def authenticate(config: dict) -> KiteConnect:
    broker = config["broker"]
    kite = KiteConnect(api_key=broker["api_key"])
    if broker.get("access_token"):
        kite.set_access_token(broker["access_token"])
        logger.info("Using existing access token")
        return kite
    if not broker.get("request_token"):
        raise RuntimeError(
            "No access_token or request_token in config. "
            "Run `python -m broker.auth` to log in interactively."
        )
    session = kite.generate_session(broker["request_token"], api_secret=broker["api_secret"])
    access_token = session["access_token"]
    kite.set_access_token(access_token)
    config["broker"]["access_token"] = access_token
    save_config(config)
    logger.info("Access token obtained and saved")
    return kite


_captured_token: Optional[str] = None


class _CallbackHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        global _captured_token
        qs = urllib.parse.urlparse(self.path).query
        params = urllib.parse.parse_qs(qs)
        _captured_token = params.get("request_token", [None])[0]
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"<h2>Login successful. You can close this tab.</h2>")

    def log_message(self, fmt, *args):
        pass


def interactive_login(config: dict) -> KiteConnect:
    global _captured_token
    _captured_token = None
    broker = config["broker"]
    kite = KiteConnect(api_key=broker["api_key"])
    login_url = kite.login_url()
    redirect = broker.get("redirect_url", "http://127.0.0.1:5555/callback")
    parsed = urllib.parse.urlparse(redirect)
    host, port = parsed.hostname or "127.0.0.1", parsed.port or 5555
    server = http.server.HTTPServer((host, port), _CallbackHandler)
    t = threading.Thread(target=server.handle_request, daemon=True)
    t.start()
    print(f"\n  -> Opening Kite login: {login_url}\n")
    webbrowser.open(login_url)
    t.join(timeout=120)
    server.server_close()
    if not _captured_token:
        raise RuntimeError("Did not receive request_token within timeout.")
    config["broker"]["request_token"] = _captured_token
    return authenticate(config)


if __name__ == "__main__":
    cfg = load_config()
    kite = interactive_login(cfg)
    profile = kite.profile()
    print(f"  Logged in as {profile.get('user_name', 'N/A')} ({profile.get('user_id', '')})")
