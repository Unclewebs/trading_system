"""
filters/price_action.py – Candlestick confirmation filter.
"""
from __future__ import annotations
import logging
import pandas as pd
from setups.base import TradeSignal

logger = logging.getLogger("trading.filters.price_action")


def apply_filter(bar_series: pd.DataFrame, signal: TradeSignal, config: dict) -> bool:
    filt_cfg = config.get("filters", {})
    min_body_pct = filt_cfg.get("min_bar_body_pct", 0.4)
    cur = bar_series.iloc[-1]
    o, h, l, c = cur["open"], cur["high"], cur["low"], cur["close"]
    full_range = h - l
    if full_range == 0:
        return False
    body = abs(c - o)
    if body / full_range < min_body_pct:
        return False
    if signal.side == "BUY":
        if c < o:
            return False
        if (h - c) / full_range > 0.6:
            return False
    else:
        if c > o:
            return False
        lower_wick = o - l - body
        if lower_wick / full_range > 0.6:
            return False
    return True
