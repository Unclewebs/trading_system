"""
filters/volume.py – Volume confirmation filter.
"""
from __future__ import annotations
import logging
import pandas as pd
from setups.base import TradeSignal

logger = logging.getLogger("trading.filters.volume")


def apply_filter(bar_series: pd.DataFrame, signal: TradeSignal, config: dict) -> bool:
    if len(bar_series) < 21:
        return True
    vol = bar_series["volume"]
    cur_vol = vol.iloc[-1]
    avg_vol = vol.iloc[-21:-1].mean()
    if avg_vol == 0:
        return True
    ratio = cur_vol / avg_vol
    if ratio < 1.0:
        return False
    max_spike = config.get("filters", {}).get("max_volume_spike", 0)
    if max_spike and ratio > max_spike:
        return False
    return True
