"""
management/breakeven.py – Move stop to break-even after N-R of profit.
"""
from __future__ import annotations
import logging
from typing import Any, Dict, Optional

logger = logging.getLogger("trading.management.breakeven")


def check_breakeven(trade: Dict[str, Any], current_price: float, config: dict) -> Optional[float]:
    mgmt = config.get("management", {})
    trigger_r = mgmt.get("breakeven_trigger_r", 1.0)
    buffer = 0.50
    entry = trade["entry_price"]
    stop = trade["stop_price"]
    side = trade.get("side", "BUY")
    risk = abs(entry - stop)
    if risk == 0:
        return None
    if side == "BUY":
        r_gained = (current_price - entry) / risk
        if r_gained >= trigger_r and stop < entry:
            return round(entry + buffer, 2)
    else:
        r_gained = (entry - current_price) / risk
        if r_gained >= trigger_r and stop > entry:
            return round(entry - buffer, 2)
    return None
