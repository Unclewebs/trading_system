"""
management/exit_rules.py – Determine whether a trade should be closed.
"""
from __future__ import annotations
import datetime as dt
import logging
from typing import Any, Dict, Tuple
import pytz

logger = logging.getLogger("trading.management.exit_rules")


def should_exit(
    trade: Dict[str, Any], current_price: float, bar_count: int,
    config: dict, now: dt.datetime | None = None,
) -> Tuple[bool, str]:
    side = trade.get("side", "BUY")
    stop, target = trade["stop_price"], trade["target_price"]
    mgmt = config.get("management", {})
    session = config.get("session", {})

    if side == "BUY" and current_price <= stop:
        return True, f"stop hit @ {current_price:.2f}"
    if side == "SELL" and current_price >= stop:
        return True, f"stop hit @ {current_price:.2f}"
    if side == "BUY" and current_price >= target:
        return True, f"target hit @ {current_price:.2f}"
    if side == "SELL" and current_price <= target:
        return True, f"target hit @ {current_price:.2f}"

    max_bars = mgmt.get("max_hold_bars", 0)
    if max_bars and bar_count >= max_bars:
        return True, f"max hold bars ({max_bars}) exceeded"

    tz = pytz.timezone(session.get("timezone", "Asia/Kolkata"))
    now = now or dt.datetime.now(tz)
    force_exit_str = session.get("force_exit_by", "15:20")
    force_exit_time = dt.datetime.strptime(force_exit_str, "%H:%M").time()
    if now.time() >= force_exit_time:
        return True, f"session force exit at {force_exit_str}"
    return False, ""


def partial_exit_qty(trade: Dict[str, Any], current_price: float, config: dict) -> int:
    mgmt = config.get("management", {})
    runner_pct = mgmt.get("runner_pct", 0.25)
    target = trade["target_price"]
    side = trade.get("side", "BUY")
    qty = trade.get("qty", 0)
    if trade.get("partial_exited", False) or qty <= 1:
        return 0
    at_target = (side == "BUY" and current_price >= target) or (side == "SELL" and current_price <= target)
    if at_target:
        return max(1, int(qty * (1 - runner_pct)))
    return 0
