"""
setups/momentum_breakout.py – High-volume breakout above resistance.
"""
from __future__ import annotations
from typing import Any, Dict, Optional, Tuple
import pandas as pd
from indicators.core import atr, ema
from setups.base import BaseSetup, TradeSignal


class MomentumBreakout(BaseSetup):
    name = "momentum_breakout"

    def __init__(self, config: dict):
        super().__init__(config)
        self.p = config["setups"]["momentum_breakout"]
        self.ind = config.get("indicators", {})

    def should_enter(self, bar_series: pd.DataFrame, context: Dict[str, Any]) -> Tuple[Optional[TradeSignal], float]:
        if len(bar_series) < 25:
            return None, 0.0
        close, high, volume = bar_series["close"], bar_series["high"], bar_series["volume"]
        cur = bar_series.iloc[-1]
        ema_fast = ema(close, self.ind.get("ema_fast", 9))
        ema_slow = ema(close, self.ind.get("ema_slow", 20))
        cur_atr = atr(bar_series, self.ind.get("atr_period", 14)).iloc[-1]
        if ema_fast.iloc[-1] <= ema_slow.iloc[-1]:
            return None, 0.0
        lookback = high.iloc[-21:-1]
        breakout_level = lookback.max()
        margin = breakout_level * self.p["breakout_margin_pct"] / 100
        if cur["close"] < breakout_level + margin:
            return None, 0.0
        avg_vol = volume.iloc[-21:-1].mean()
        if avg_vol == 0 or cur["volume"] < self.p["min_volume_surge"] * avg_vol:
            return None, 0.0
        entry = cur["close"]
        stop = self.compute_stop(entry, {"atr": cur_atr})
        target = self.compute_target(entry, {"stop": stop})
        signal = TradeSignal(
            symbol=context.get("symbol", ""), instrument_token=context.get("instrument_token", 0),
            side="BUY", entry_price=round(entry, 2), stop_price=round(stop, 2), target_price=round(target, 2),
            reason=f"Breakout above {breakout_level:.2f} on {cur['volume']/avg_vol:.1f}x vol",
            confidence=min(1.0, 0.5 + (cur["volume"] / avg_vol - 1) * 0.2), setup_name=self.name,
            extra={"atr": cur_atr, "breakout_level": breakout_level},
        )
        return signal, signal.confidence

    def compute_stop(self, entry_price: float, context: Dict[str, Any]) -> float:
        cur_atr = context.get("atr", entry_price * 0.01)
        return entry_price - cur_atr * self.p["atr_stop_mult"]

    def compute_target(self, entry_price: float, context: Dict[str, Any]) -> float:
        stop = context.get("stop", entry_price * 0.99)
        return entry_price + (entry_price - stop) * self.p["rr_ratio"]
