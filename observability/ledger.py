"""
observability/ledger.py – SQLite trade journal.
"""
from __future__ import annotations
import json
import logging
import sqlite3
from pathlib import Path
from typing import Any, Dict, List

logger = logging.getLogger("trading.observability.ledger")

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS trades (
    trade_id TEXT PRIMARY KEY, symbol TEXT NOT NULL, side TEXT NOT NULL,
    qty INTEGER NOT NULL, entry_price REAL NOT NULL, exit_price REAL,
    stop_price REAL, target_price REAL, pnl REAL DEFAULT 0,
    entry_time TEXT, exit_time TEXT, bars_held INTEGER DEFAULT 0,
    setup_name TEXT, reason TEXT, status TEXT DEFAULT 'OPEN', extra TEXT
);"""


class Ledger:
    def __init__(self, config: dict):
        db_path = config.get("ledger", {}).get("db_path", "data/trades.db")
        path = Path(db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute(_CREATE_TABLE)
        self.conn.commit()
        logger.info("Ledger ready: %s", path)

    def upsert_trade(self, trade: Dict[str, Any]):
        extra = json.dumps(trade.get("extra", {}))
        self.conn.execute("""
            INSERT INTO trades (trade_id, symbol, side, qty, entry_price, exit_price,
                stop_price, target_price, pnl, entry_time, exit_time,
                bars_held, setup_name, reason, status, extra)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(trade_id) DO UPDATE SET
                exit_price=excluded.exit_price, stop_price=excluded.stop_price,
                target_price=excluded.target_price, pnl=excluded.pnl,
                exit_time=excluded.exit_time, bars_held=excluded.bars_held,
                reason=excluded.reason, status=excluded.status, qty=excluded.qty, extra=excluded.extra;
        """, (trade.get("trade_id",""), trade.get("symbol",""), trade.get("side",""),
              trade.get("qty",0), trade.get("entry_price",0), trade.get("exit_price"),
              trade.get("stop_price"), trade.get("target_price"), trade.get("pnl",0),
              str(trade.get("entry_time","")), str(trade.get("exit_time","")) if trade.get("exit_time") else None,
              trade.get("bars_held",0), trade.get("setup_name",""), trade.get("reason",""),
              trade.get("status","OPEN"), extra))
        self.conn.commit()

    def persist_all(self, trades: List[Dict[str, Any]]):
        for t in trades:
            self.upsert_trade(t)

    def daily_pnl(self) -> float:
        cur = self.conn.execute("SELECT COALESCE(SUM(pnl), 0) FROM trades WHERE date(entry_time) = date('now')")
        return cur.fetchone()[0]

    def close(self):
        self.conn.close()
