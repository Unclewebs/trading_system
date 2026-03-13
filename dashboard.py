"""
dashboard.py – Flask web dashboard for manual trading signals.

Run:  python dashboard.py
Open: http://127.0.0.1:8080
"""
from __future__ import annotations
import datetime as dt
import json
import logging
import threading
import time
from pathlib import Path

import yaml
from flask import Flask, render_template, jsonify, request

from scanner import run_full_scan, ManualSignal, load_config

logger = logging.getLogger("trading.dashboard")

app = Flask(__name__, template_folder="templates", static_folder="static")

# ── Global state ──
_config: dict = {}
_signals: list[ManualSignal] = []
_last_scan: str = "Never"
_is_demo: bool = False
_scan_lock = threading.Lock()
_auto_scan_thread = None
_auto_scan_running = False


def _load_cfg():
    global _config
    cfg_path = Path(__file__).parent / "config.yaml"
    with open(cfg_path, "r") as f:
        _config = yaml.safe_load(f)


def _do_scan():
    global _signals, _last_scan, _is_demo
    with _scan_lock:
        try:
            _signals, _is_demo = run_full_scan(_config)
            _last_scan = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        except Exception as exc:
            logger.error("Scan failed: %s", exc)


def _auto_scan_loop(interval_sec: int):
    global _auto_scan_running
    while _auto_scan_running:
        _do_scan()
        time.sleep(interval_sec)


# ── Routes ──

@app.route("/")
def index():
    return render_template("dashboard.html",
                           signals=[s.to_dict() for s in _signals],
                           last_scan=_last_scan,
                           is_demo=_is_demo,
                           config=_config)


@app.route("/scan", methods=["POST"])
def trigger_scan():
    _do_scan()
    return jsonify({"status": "ok", "count": len(_signals), "last_scan": _last_scan,
                     "is_demo": _is_demo,
                     "signals": [s.to_dict() for s in _signals]})


@app.route("/api/signals")
def api_signals():
    return jsonify({"signals": [s.to_dict() for s in _signals], "last_scan": _last_scan,
                     "is_demo": _is_demo})


@app.route("/api/config")
def api_config():
    safe = {k: v for k, v in _config.items() if k != "broker"}
    return jsonify(safe)


# ── Entry point ──

def main():
    global _auto_scan_running, _auto_scan_thread
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    _load_cfg()
    logger.info("Starting dashboard — running initial scan ...")
    _do_scan()

    # Auto-scan every N seconds (default 5 minutes)
    scan_interval = _config.get("data", {}).get("poll_interval_sec", 300)
    _auto_scan_running = True
    _auto_scan_thread = threading.Thread(target=_auto_scan_loop, args=(scan_interval,), daemon=True)
    _auto_scan_thread.start()
    logger.info("Auto-scan every %ds", scan_interval)

    app.run(host="127.0.0.1", port=8080, debug=False)


if __name__ == "__main__":
    main()
