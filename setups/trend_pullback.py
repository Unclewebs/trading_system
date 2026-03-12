"""
setups/trend_pullback.py – Buy dips in uptrends / sell rallies in downtrends.
"""
from __future__ import annotations
from typing import Any, Dict, Optional, Tuple
import pandas as pd
from indicators.core import atr, ema
from setups.base import BaseSetup, TradeSignal


class TrendPullback(BaseSetup):
    name = "trend_pullback"

    def __init__(self, config: dict):
        super().__init__(config)
        self.p = config["setups"]["trend_pullback"]
        self.ind = config.get("indicators", {})

    def should_enter(self, bar_series: pd.DataFrame, context: Dict[str, Any]) -> Tuple[Optional[TradeSignal], float]:
        if len(bar_series) < 55:
            return None, 0.0
        close, low = bar_series["close"], bar_series["low"]
        cur = bar_series.iloc[-1]
        ema_f = ema(close, self.ind.get("ema_fast", 9))
        ema_s = ema(close, self.ind.get("ema_slow", 20))
        ema_t = ema(close, self.ind.get("ema_trend", 50))
        cur_atr = atr(bar_series, self.ind.get("atr_period", 14)).iloc[-1]
        ef, es, et = ema_f.iloc[-1], ema_s.iloc[-1], ema_t.iloc[-1]
        if not (ef > es > et):
            return None, 0.0
        if cur["low"] > ef or cur["low"] < es:
            return None, 0.0
        if cur["close"] < ef:
            return None, 0.0
        depth = ef - cur["low"]
        depth_atr = depth / cur_atr if cur_atr else 0
        if depth_atr < 0.3 or depth_atr > self.p.get("pullback_depth_atr", 1.0) * 2:
            return None, 0.0
        entry = cur["close"]
        swing_low = low.iloc[-10:].min()
        stop = self.compute_stop(entry, {"atr": cur_atr, "swing_low": swing_low})
        target = self.compute_target(entry, {"stop": stop})
        confidence = min(1.0, 0.5 + depth_atr * 0.2)
        signal = TradeSignal(
            symbol=context.get("symbol", ""), instrument_token=context.get("instrument_token", 0),
            side="BUY", entry_price=round(entry, 2), stop_price=round(stop, 2), target_price=round(target, 2),
            reason=f"Trend pullback to EMA{self.ind.get('ema_fast',9)}, depth {depth_atr:.1f} ATR",
            confidence=confidence, setup_name=self.name, extra={"atr": cur_atr, "depth_atr": depth_atr},
        )
        return signal, signal.confidence

    def compute_stop(self, entry_price: float, context: Dict[str, Any]) -> float:
        cur_atr = context.get("atr", entry_price * 0.01)
        mult = self.p["atr_stop_mult"]
        swing = context.get("swing_low", entry_price - cur_atr)
        return min(swing - cur_atr * 0.2, entry_price - cur_atr * mult)

    def compute_target(self, entry_price: float, context: Dict[str, Any]) -> float:
        stop = context.get("stop", entry_price * 0.99)
        return entry_price + abs(entry_price - stop) * self.p["rr_ratio"]
