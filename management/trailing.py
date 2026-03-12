"""
management/trailing.py – ATR-based and MA-based trailing stops.
"""
from __future__ import annotations
import logging
from typing import Any, Dict, Optional
import pandas as pd
from indicators.core import atr, ema

logger = logging.getLogger("trading.management.trailing")


def trail_atr(trade: Dict[str, Any], bar_series: pd.DataFrame, config: dict) -> Optional[float]:
    mgmt = config.get("management", {})
    mult = mgmt.get("trail_atr_mult", 1.5)
    atr_period = config.get("indicators", {}).get("atr_period", 14)
    if len(bar_series) < atr_period + 1:
        return None
    cur_atr = atr(bar_series, atr_period).iloc[-1]
    close = bar_series["close"].iloc[-1]
    current_stop = trade.get("stop_price", 0)
    side = trade.get("side", "BUY")
    if side == "BUY":
        new_stop = close - cur_atr * mult
        return round(new_stop, 2) if new_stop > current_stop else None
    else:
        new_stop = close + cur_atr * mult
        return round(new_stop, 2) if new_stop < current_stop else None


def trail_ma(trade: Dict[str, Any], bar_series: pd.DataFrame, config: dict) -> Optional[float]:
    mgmt = config.get("management", {})
    ma_period = mgmt.get("trail_ma_period", 9)
    buffer_pct = 0.002
    if len(bar_series) < ma_period + 1:
        return None
    ma_val = ema(bar_series["close"], ma_period).iloc[-1]
    current_stop = trade.get("stop_price", 0)
    side = trade.get("side", "BUY")
    if side == "BUY":
        new_stop = ma_val * (1 - buffer_pct)
        return round(new_stop, 2) if new_stop > current_stop else None
    else:
        new_stop = ma_val * (1 + buffer_pct)
        return round(new_stop, 2) if new_stop < current_stop else None


def update_trailing_stop(trade: Dict[str, Any], bar_series: pd.DataFrame, config: dict) -> Optional[float]:
    method = config.get("management", {}).get("trail_method", "atr")
    if method == "ma":
        return trail_ma(trade, bar_series, config)
    return trail_atr(trade, bar_series, config)
