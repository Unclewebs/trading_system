"""
setups/vwap_reversion.py – Mean-reversion towards session VWAP.
"""
from __future__ import annotations
from typing import Any, Dict, Optional, Tuple
import numpy as np
import pandas as pd
from indicators.core import atr, vwap
from setups.base import BaseSetup, TradeSignal


class VWAPReversion(BaseSetup):
    name = "vwap_reversion"

    def __init__(self, config: dict):
        super().__init__(config)
        self.p = config["setups"]["vwap_reversion"]
        self.ind = config.get("indicators", {})

    def should_enter(self, bar_series: pd.DataFrame, context: Dict[str, Any]) -> Tuple[Optional[TradeSignal], float]:
        if len(bar_series) < 20:
            return None, 0.0
        cur = bar_series.iloc[-1]
        cur_atr = atr(bar_series, self.ind.get("atr_period", 14)).iloc[-1]
        session_vwap = vwap(bar_series).iloc[-1]
        if np.isnan(session_vwap) or cur_atr == 0:
            return None, 0.0
        distance = cur["close"] - session_vwap
        distance_atrs = abs(distance) / cur_atr
        if distance_atrs < self.p["max_distance_atr"]:
            return None, 0.0
        if distance < 0:
            side = "BUY"
            if cur["close"] <= cur["open"]:
                return None, 0.0
        else:
            side = "SELL"
            if cur["close"] >= cur["open"]:
                return None, 0.0
        body = abs(cur["close"] - cur["open"])
        full_range = cur["high"] - cur["low"]
        if full_range == 0 or body / full_range < 0.35:
            return None, 0.0
        entry = cur["close"]
        stop = self.compute_stop(entry, {"atr": cur_atr, "side": side, "bar": cur})
        target = self.compute_target(entry, {"atr": cur_atr, "side": side, "vwap": session_vwap})
        confidence = min(1.0, 0.4 + distance_atrs * 0.15)
        signal = TradeSignal(
            symbol=context.get("symbol", ""), instrument_token=context.get("instrument_token", 0),
            side=side, entry_price=round(entry, 2), stop_price=round(stop, 2), target_price=round(target, 2),
            reason=f"VWAP reversion: {distance_atrs:.1f} ATR from VWAP ({session_vwap:.2f})",
            confidence=confidence, setup_name=self.name, extra={"atr": cur_atr, "vwap": session_vwap},
        )
        return signal, signal.confidence

    def compute_stop(self, entry_price: float, context: Dict[str, Any]) -> float:
        cur_atr = context.get("atr", entry_price * 0.01)
        side = context.get("side", "BUY")
        mult = self.p["atr_stop_mult"]
        if side == "BUY":
            bar = context.get("bar", {})
            low = bar["low"] if isinstance(bar, (dict, pd.Series)) and "low" in bar else entry_price
            return min(low - cur_atr * 0.2, entry_price - cur_atr * mult)
        else:
            bar = context.get("bar", {})
            high = bar["high"] if isinstance(bar, (dict, pd.Series)) and "high" in bar else entry_price
            return max(high + cur_atr * 0.2, entry_price + cur_atr * mult)

    def compute_target(self, entry_price: float, context: Dict[str, Any]) -> float:
        cur_atr = context.get("atr", entry_price * 0.01)
        side = context.get("side", "BUY")
        vwap_val = context.get("vwap", entry_price)
        target_atr = self.p.get("mean_revert_target_atr", 1.0)
        if side == "BUY":
            return max(vwap_val, entry_price + cur_atr * target_atr)
        else:
            return min(vwap_val, entry_price - cur_atr * target_atr)
