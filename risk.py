"""
risk.py – Position sizing and daily-loss-cap enforcement.
"""
from __future__ import annotations
import logging
import math
from typing import Any, Dict

logger = logging.getLogger("trading.risk")


def calc_position_size(
    account_equity: float,
    risk_per_trade: float,
    stop_distance: float,
    max_position_size: float = float("inf"),
    tick_size: float = 0.05,
) -> int:
    if stop_distance <= 0:
        return 0
    risk_amount = account_equity * risk_per_trade
    raw_qty = risk_amount / stop_distance
    qty = max(1, int(math.floor(raw_qty)))
    # cap by max notional
    # (we don't know price here so caller should also cap)
    return qty


def within_daily_loss_limit(pnl_today: float, daily_loss_cap: float, equity: float) -> bool:
    max_loss = equity * daily_loss_cap
    return pnl_today > -max_loss


def risk_check(
    signal,
    equity: float,
    pnl_today: float,
    open_count: int,
    config: dict,
) -> Dict[str, Any]:
    acct = config["account"]
    if not within_daily_loss_limit(pnl_today, acct["daily_loss_cap"], equity):
        return {"passed": False, "reason": "daily loss cap hit", "qty": 0}
    if open_count >= acct.get("max_open_trades", 5):
        return {"passed": False, "reason": "max open trades reached", "qty": 0}
    stop_dist = abs(signal.entry_price - signal.stop_price)
    qty = calc_position_size(equity, acct["risk_per_trade"], stop_dist, acct.get("max_position_size", float("inf")))
    if qty <= 0:
        return {"passed": False, "reason": "position size zero", "qty": 0}
    # cap by max notional
    notional = qty * signal.entry_price
    if notional > acct.get("max_position_size", float("inf")):
        qty = max(1, int(acct["max_position_size"] / signal.entry_price))
    return {"passed": True, "reason": "", "qty": qty}
