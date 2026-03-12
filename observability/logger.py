"""
observability/logger.py – Structured JSON logging.
"""
from __future__ import annotations
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        doc = {"ts": datetime.now(timezone.utc).isoformat(), "level": record.levelname, "logger": record.name, "msg": record.getMessage()}
        if record.exc_info and record.exc_info[0]:
            doc["exception"] = self.formatException(record.exc_info)
        for key in ("symbol", "action", "price", "sl", "tp", "pnl", "reason", "order_id"):
            val = getattr(record, key, None)
            if val is not None:
                doc[key] = val
        return json.dumps(doc, default=str)


def setup_logging(config: dict):
    log_cfg = config.get("logging", {})
    level_name = log_cfg.get("level", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    use_json = log_cfg.get("json_format", True)
    log_file = log_cfg.get("log_file", "logs/trading.log")

    root = logging.getLogger("trading")
    root.setLevel(level)
    root.handlers.clear()

    log_path = Path(log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    fh = logging.FileHandler(str(log_path), encoding="utf-8")
    fh.setLevel(level)
    if use_json:
        fh.setFormatter(_JsonFormatter())
    else:
        fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    root.addHandler(fh)

    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(level)
    ch.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s", datefmt="%H:%M:%S"))
    root.addHandler(ch)
    root.info("Logging initialised – level=%s file=%s", level_name, log_file)
