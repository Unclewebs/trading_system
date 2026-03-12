"""
filters/breakouts.py – Breakout confirmation filter.
"""
from __future__ import annotations
import logging
import pandas as pd
from setups.base import TradeSignal

logger = logging.getLogger("trading.filters.breakouts")


def apply_filter(bar_series: pd.DataFrame, signal: TradeSignal, config: dict) -> bool:
    cur = bar_series.iloc[-1]
    c, h, l = cur["close"], cur["high"], cur["low"]
    full_range = h - l
    breakout_level = signal.extra.get("breakout_level")
    if breakout_level is None:
        return True
    if signal.side == "BUY":
        if c < breakout_level:
            return False
        if full_range > 0 and (c - l) / full_range < 0.30:
            return False
    else:
        if c > breakout_level:
            return False
        if full_range > 0 and (h - c) / full_range < 0.30:
            return False
    return True
