"""
setups/range_play.py – Trade boundaries of consolidation ranges.
"""
from __future__ import annotations
from typing import Any, Dict, Optional, Tuple
import pandas as pd
from indicators.core import atr
from setups.base import BaseSetup, TradeSignal


class RangePlay(BaseSetup):
    name = "range_play"

    def __init__(self, config: dict):
        super().__init__(config)
        self.p = config["setups"]["range_play"]
        self.ind = config.get("indicators", {})

    def should_enter(self, bar_series: pd.DataFrame, context: Dict[str, Any]) -> Tuple[Optional[TradeSignal], float]:
        min_bars = self.p.get("range_min_bars", 20)
        if len(bar_series) < min_bars + 5:
            return None, 0.0
        cur = bar_series.iloc[-1]
        cur_atr = atr(bar_series, self.ind.get("atr_period", 14)).iloc[-1]
        window = bar_series.iloc[-(min_bars + 1):-1]
        range_high, range_low = window["high"].max(), window["low"].min()
        range_width = range_high - range_low
        if range_width > self.p["range_atr_width"] * cur_atr or range_width == 0:
            return None, 0.0
        prox = cur_atr * 0.3
        signal = None
        if cur["low"] <= range_low + prox and cur["close"] > cur["open"]:
            entry = cur["close"]
            stop = self.compute_stop(entry, {"atr": cur_atr, "side": "BUY", "range_low": range_low})
            target = self.compute_target(entry, {"side": "BUY", "range_high": range_high})
            risk, reward = entry - stop, target - entry
            if risk > 0 and reward / risk >= self.p["rr_ratio"]:
                signal = TradeSignal(
                    symbol=context.get("symbol", ""), instrument_token=context.get("instrument_token", 0),
                    side="BUY", entry_price=round(entry, 2), stop_price=round(stop, 2), target_price=round(target, 2),
                    reason=f"Range low bounce ({range_low:.2f}-{range_high:.2f})", confidence=0.55,
                    setup_name=self.name, extra={"atr": cur_atr, "range_high": range_high, "range_low": range_low},
                )
        elif cur["high"] >= range_high - prox and cur["close"] < cur["open"]:
            entry = cur["close"]
            stop = self.compute_stop(entry, {"atr": cur_atr, "side": "SELL", "range_high": range_high})
            target = self.compute_target(entry, {"side": "SELL", "range_low": range_low})
            risk, reward = stop - entry, entry - target
            if risk > 0 and reward / risk >= self.p["rr_ratio"]:
                signal = TradeSignal(
                    symbol=context.get("symbol", ""), instrument_token=context.get("instrument_token", 0),
                    side="SELL", entry_price=round(entry, 2), stop_price=round(stop, 2), target_price=round(target, 2),
                    reason=f"Range high rejection ({range_low:.2f}-{range_high:.2f})", confidence=0.55,
                    setup_name=self.name, extra={"atr": cur_atr, "range_high": range_high, "range_low": range_low},
                )
        return (signal, signal.confidence) if signal else (None, 0.0)

    def compute_stop(self, entry_price: float, context: Dict[str, Any]) -> float:
        cur_atr = context.get("atr", entry_price * 0.01)
        mult = self.p["atr_stop_mult"]
        if context.get("side", "BUY") == "BUY":
            return context.get("range_low", entry_price - cur_atr) - cur_atr * mult
        else:
            return context.get("range_high", entry_price + cur_atr) + cur_atr * mult

    def compute_target(self, entry_price: float, context: Dict[str, Any]) -> float:
        if context.get("side", "BUY") == "BUY":
            return context.get("range_high", entry_price * 1.02)
        else:
            return context.get("range_low", entry_price * 0.98)
