"""
data_source.py – Real-time and historical data abstraction.
"""
from __future__ import annotations
import datetime as dt
import logging
import threading
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional
import pandas as pd

logger = logging.getLogger("trading.data_source")


class TickStore:
    def __init__(self, max_ticks: int = 5000):
        self._max = max_ticks
        self._data: Dict[int, list] = defaultdict(list)
        self._lock = threading.Lock()

    def append(self, token: int, tick: dict):
        with self._lock:
            buf = self._data[token]
            buf.append(tick)
            if len(buf) > self._max:
                self._data[token] = buf[-self._max:]

    def latest(self, token: int) -> Optional[dict]:
        with self._lock:
            buf = self._data.get(token)
            return buf[-1] if buf else None


class DataSource:
    def __init__(self, kite_client, config: dict):
        self.kite = kite_client
        self.cfg = config
        self.data_cfg = config.get("data", {})
        self.tick_store = TickStore()
        self._ws = None
        self._ws_thread: Optional[threading.Thread] = None
        self._subscribers: List[Callable] = []

    def stream_ticks(self, tokens: List[int]):
        from kiteconnect import KiteTicker
        api_key = self.cfg["broker"]["api_key"]
        access_token = self.cfg["broker"]["access_token"]
        kws = KiteTicker(api_key, access_token)

        def _on_ticks(ws, ticks):
            for t in ticks:
                self.tick_store.append(t.get("instrument_token"), t)
            for cb in self._subscribers:
                try: cb(ticks)
                except Exception as exc: logger.warning("Tick subscriber error: %s", exc)

        def _on_connect(ws, response):
            logger.info("WebSocket connected – subscribing %d tokens", len(tokens))
            ws.subscribe(tokens)
            ws.set_mode(ws.MODE_FULL, tokens)

        def _on_close(ws, code, reason):
            logger.warning("WebSocket closed: %s %s", code, reason)

        kws.on_ticks = _on_ticks
        kws.on_connect = _on_connect
        kws.on_close = _on_close
        self._ws = kws
        self._ws_thread = threading.Thread(target=kws.connect, kwargs={"threaded": True}, daemon=True)
        self._ws_thread.start()
        logger.info("WebSocket thread started")

    def stop_stream(self):
        if self._ws:
            try: self._ws.close()
            except Exception: pass

    def get_intraday_bars(self, instrument_token: int, interval: str = "5minute", length: int = 100) -> pd.DataFrame:
        today = dt.date.today()
        days_back = max(1, length // 75 + 1)
        try:
            candles = self.kite.historical_data(instrument_token=instrument_token, from_date=today - dt.timedelta(days=days_back), to_date=today, interval=interval)
        except Exception as exc:
            logger.error("Historical data error: %s", exc)
            return pd.DataFrame()
        if not candles:
            return pd.DataFrame()
        df = pd.DataFrame(candles)
        df.rename(columns={"date": "datetime"}, inplace=True)
        df["datetime"] = pd.to_datetime(df["datetime"])
        df.set_index("datetime", inplace=True)
        return df.tail(length)

    def build_bar_series(self, instrument_token: int, interval: str | None = None, length: int | None = None) -> pd.DataFrame:
        interval = interval or self.data_cfg.get("bar_interval", "5minute")
        length = length or self.data_cfg.get("lookback_bars", 100)
        return self.get_intraday_bars(instrument_token, interval, length)
