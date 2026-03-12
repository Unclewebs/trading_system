"""
stops_and_targets.py – Distance helpers.
"""
from __future__ import annotations


def distance_to_stop(entry: float, stop: float) -> float:
    return abs(entry - stop)


def distance_to_target(entry: float, target: float) -> float:
    return abs(target - entry)


def reward_risk_ratio(entry: float, stop: float, target: float) -> float:
    risk = distance_to_stop(entry, stop)
    return distance_to_target(entry, target) / risk if risk else 0.0


def round_to_tick(price: float, tick_size: float = 0.05) -> float:
    if tick_size <= 0:
        return round(price, 2)
    return round(round(price / tick_size) * tick_size, 2)


def r_multiple(entry: float, stop: float, current: float) -> float:
    risk = distance_to_stop(entry, stop)
    if risk == 0:
        return 0.0
    return (current - entry) / risk if entry < stop else (entry - current) / risk


def pnl(entry: float, exit_price: float, qty: int, side: str) -> float:
    if side == "BUY":
        return (exit_price - entry) * qty
    return (entry - exit_price) * qty
