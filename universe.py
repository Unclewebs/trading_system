"""
universe.py – Watchlist / universe construction.
"""
from __future__ import annotations
import datetime as dt
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd

logger = logging.getLogger("trading.universe")


@dataclass
class SymbolMeta:
    tradingsymbol: str
    instrument_token: int
    exchange: str
    lot_size: int = 1
    tick_size: float = 0.05
    last_price: float = 0.0
    avg_volume: float = 0.0
    liquidity_score: float = 0.0
    pre_market_gap_pct: float = 0.0
    catalyst_flag: bool = False
    extra: Dict[str, Any] = field(default_factory=dict)


class Universe:
    def __init__(self, kite_client, config: dict):
        self.kite = kite_client
        self.cfg = config
        self.uni_cfg = config["universe"]
        self._instruments: pd.DataFrame = pd.DataFrame()
        self._watchlist: List[SymbolMeta] = []

    def build_watchlist(self) -> List[SymbolMeta]:
        raw = self.get_instrument_list()
        filtered = self.filter_liquid_symbols(raw)
        flagged = self.get_pre_market_flags(filtered)
        self._watchlist = flagged[:self.uni_cfg["watchlist_limit"]]
        logger.info("Watchlist ready – %d symbols", len(self._watchlist))
        return self._watchlist

    @property
    def watchlist(self) -> List[SymbolMeta]:
        return list(self._watchlist)

    @property
    def tokens(self) -> List[int]:
        return [s.instrument_token for s in self._watchlist]

    @property
    def symbol_map(self) -> Dict[int, SymbolMeta]:
        return {s.instrument_token: s for s in self._watchlist}

    def get_instrument_list(self) -> pd.DataFrame:
        exchange = self.uni_cfg.get("exchange", "NSE")
        logger.info("Fetching instruments for %s ...", exchange)
        instruments = self.kite.instruments(exchange)
        df = pd.DataFrame(instruments)
        df = df[df["segment"] == exchange]
        df = df[df["instrument_type"] == "EQ"]
        self._instruments = df
        logger.info("Fetched %d equity instruments", len(df))
        return df

    def filter_liquid_symbols(self, df: pd.DataFrame) -> List[SymbolMeta]:
        cfg = self.uni_cfg
        results: List[SymbolMeta] = []
        for _, row in df.iterrows():
            try:
                ohlcv = self._fetch_prev_day_ohlcv(row["tradingsymbol"], row["exchange"])
            except Exception:
                continue
            last_close = ohlcv.get("close", 0)
            avg_vol = ohlcv.get("volume", 0)
            if last_close < cfg.get("min_price", 50) or last_close > cfg.get("max_price", 5000):
                continue
            if avg_vol < cfg.get("min_avg_volume", 500000):
                continue
            liq = self._liquidity_score(avg_vol, last_close)
            if liq < cfg.get("min_liquidity_score", 0.6):
                continue
            results.append(SymbolMeta(
                tradingsymbol=row["tradingsymbol"], instrument_token=int(row["instrument_token"]),
                exchange=row["exchange"], lot_size=int(row.get("lot_size", 1)),
                tick_size=float(row.get("tick_size", 0.05)), last_price=last_close,
                avg_volume=avg_vol, liquidity_score=liq,
            ))
        results.sort(key=lambda s: s.liquidity_score, reverse=True)
        logger.info("After filter: %d symbols", len(results))
        return results

    def get_pre_market_flags(self, symbols: List[SymbolMeta]) -> List[SymbolMeta]:
        gap_thresh = self.uni_cfg.get("pre_market_gap_pct", 1.5)
        if not symbols:
            return symbols
        try:
            quotes = self.kite.quote([f"{s.exchange}:{s.tradingsymbol}" for s in symbols])
        except Exception:
            return symbols
        for sym in symbols:
            key = f"{sym.exchange}:{sym.tradingsymbol}"
            q = quotes.get(key, {})
            ohlc = q.get("ohlc", {})
            prev_close = ohlc.get("close", sym.last_price) or sym.last_price
            current = q.get("last_price", prev_close)
            if prev_close:
                gap = abs(current - prev_close) / prev_close * 100
                sym.pre_market_gap_pct = round(gap, 2)
                sym.catalyst_flag = gap >= gap_thresh
                sym.last_price = current
        symbols.sort(key=lambda s: (s.catalyst_flag, s.liquidity_score), reverse=True)
        return symbols

    def _fetch_prev_day_ohlcv(self, symbol: str, exchange: str) -> dict:
        today = dt.date.today()
        row = self._instruments[self._instruments["tradingsymbol"] == symbol]
        if row.empty:
            return {}
        token = int(row.iloc[0]["instrument_token"])
        try:
            candles = self.kite.historical_data(instrument_token=token, from_date=today - dt.timedelta(days=5), to_date=today - dt.timedelta(days=1), interval="day")
        except Exception:
            return {}
        if not candles:
            return {}
        last = candles[-1]
        return {"open": last["open"], "high": last["high"], "low": last["low"], "close": last["close"], "volume": last["volume"]}

    @staticmethod
    def _liquidity_score(avg_volume: float, price: float) -> float:
        turnover = avg_volume * price
        if turnover <= 0:
            return 0.0
        return round(float(np.clip(np.log10(turnover) / 10.0, 0.0, 1.0)), 4)
