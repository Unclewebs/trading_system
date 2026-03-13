"""
scanner.py – Scan watchlist for trade signals using free data.
Produces actionable signals for manual execution on Zerodha Kite.
"""
from __future__ import annotations
import datetime as dt
import logging
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

import pandas as pd
import yaml

from free_data import get_watchlist, fetch_intraday_bars, bulk_fetch
from sample_data import generate_sample_dataset
from indicators.core import ema, sma, atr, vwap, bollinger_bands
from indicators.rsi import rsi
from stops_and_targets import round_to_tick, reward_risk_ratio

logger = logging.getLogger("trading.scanner")


@dataclass
class ManualSignal:
    """A signal meant for manual execution on Zerodha Kite."""
    symbol: str
    side: str  # BUY or SELL
    setup: str
    entry_price: float
    stop_loss: float
    target: float
    risk_reward: float
    confidence: float
    reason: str
    quantity_hint: int = 0  # suggested qty based on config risk
    timestamp: str = ""
    current_price: float = 0.0
    extra: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def risk_per_share(self) -> float:
        return abs(self.entry_price - self.stop_loss)

    @property
    def reward_per_share(self) -> float:
        return abs(self.target - self.entry_price)


def load_config(path: str = "config.yaml") -> dict:
    with open(path, "r") as f:
        return yaml.safe_load(f)


def compute_quantity(entry: float, stop: float, config: dict) -> int:
    """Position size from account config."""
    acct = config.get("account", {})
    capital = acct.get("capital", 500000)
    risk_pct = acct.get("risk_per_trade", 0.01)
    max_pos = acct.get("max_position_size", 50000)
    risk_amount = capital * risk_pct
    stop_dist = abs(entry - stop)
    if stop_dist <= 0:
        return 0
    qty = int(risk_amount / stop_dist)
    # Cap by max notional
    if qty * entry > max_pos:
        qty = max(1, int(max_pos / entry))
    return max(1, qty)


def scan_momentum_breakout(symbol: str, bars: pd.DataFrame, config: dict) -> Optional[ManualSignal]:
    """High-volume breakout above resistance."""
    if len(bars) < 25:
        return None
    ind = config.get("indicators", {})
    p = config.get("setups", {}).get("momentum_breakout", {})
    close, high, volume = bars["close"], bars["high"], bars["volume"]
    cur = bars.iloc[-1]

    ema_fast = ema(close, ind.get("ema_fast", 9))
    ema_slow = ema(close, ind.get("ema_slow", 20))
    cur_atr = atr(bars, ind.get("atr_period", 14)).iloc[-1]

    if ema_fast.iloc[-1] <= ema_slow.iloc[-1]:
        return None

    lookback = high.iloc[-21:-1]
    breakout_level = lookback.max()
    margin = breakout_level * p.get("breakout_margin_pct", 0.2) / 100
    if cur["close"] < breakout_level + margin:
        return None

    avg_vol = volume.iloc[-21:-1].mean()
    vol_surge = p.get("min_volume_surge", 1.5)
    if avg_vol == 0 or cur["volume"] < vol_surge * avg_vol:
        return None

    entry = round_to_tick(cur["close"])
    stop = round_to_tick(entry - cur_atr * p.get("atr_stop_mult", 1.5))
    target = round_to_tick(entry + (entry - stop) * p.get("rr_ratio", 2.0))
    rr = reward_risk_ratio(entry, stop, target)
    vol_ratio = cur["volume"] / avg_vol
    confidence = min(1.0, 0.5 + (vol_ratio - 1) * 0.2)

    return ManualSignal(
        symbol=symbol, side="BUY", setup="Momentum Breakout",
        entry_price=entry, stop_loss=stop, target=target,
        risk_reward=round(rr, 2), confidence=round(confidence, 2),
        reason=f"Breakout above ₹{breakout_level:.2f} on {vol_ratio:.1f}x volume",
        quantity_hint=compute_quantity(entry, stop, config),
        current_price=round(cur["close"], 2),
        timestamp=str(bars.index[-1]),
    )


def scan_vwap_reversion(symbol: str, bars: pd.DataFrame, config: dict) -> Optional[ManualSignal]:
    """Mean-reversion towards session VWAP."""
    if len(bars) < 20:
        return None
    import numpy as np
    ind = config.get("indicators", {})
    p = config.get("setups", {}).get("vwap_reversion", {})
    cur = bars.iloc[-1]
    cur_atr = atr(bars, ind.get("atr_period", 14)).iloc[-1]
    session_vwap = vwap(bars).iloc[-1]

    if np.isnan(session_vwap) or cur_atr == 0:
        return None

    distance = cur["close"] - session_vwap
    distance_atrs = abs(distance) / cur_atr
    if distance_atrs < p.get("max_distance_atr", 2.0):
        return None

    if distance < 0:
        side = "BUY"
        if cur["close"] <= cur["open"]:
            return None
    else:
        side = "SELL"
        if cur["close"] >= cur["open"]:
            return None

    body = abs(cur["close"] - cur["open"])
    full_range = cur["high"] - cur["low"]
    if full_range == 0 or body / full_range < 0.35:
        return None

    entry = round_to_tick(cur["close"])
    if side == "BUY":
        stop = round_to_tick(min(cur["low"] - cur_atr * 0.2, entry - cur_atr * p.get("atr_stop_mult", 1.0)))
        target_atr = p.get("mean_revert_target_atr", 1.0)
        target = round_to_tick(max(session_vwap, entry + cur_atr * target_atr))
    else:
        stop = round_to_tick(max(cur["high"] + cur_atr * 0.2, entry + cur_atr * p.get("atr_stop_mult", 1.0)))
        target_atr = p.get("mean_revert_target_atr", 1.0)
        target = round_to_tick(min(session_vwap, entry - cur_atr * target_atr))

    rr = reward_risk_ratio(entry, stop, target)
    confidence = min(1.0, 0.4 + distance_atrs * 0.15)

    return ManualSignal(
        symbol=symbol, side=side, setup="VWAP Reversion",
        entry_price=entry, stop_loss=stop, target=target,
        risk_reward=round(rr, 2), confidence=round(confidence, 2),
        reason=f"{distance_atrs:.1f} ATR from VWAP (₹{session_vwap:.2f})",
        quantity_hint=compute_quantity(entry, stop, config),
        current_price=round(cur["close"], 2),
        timestamp=str(bars.index[-1]),
    )


def scan_trend_pullback(symbol: str, bars: pd.DataFrame, config: dict) -> Optional[ManualSignal]:
    """Buy dips in uptrends."""
    if len(bars) < 55:
        return None
    ind = config.get("indicators", {})
    p = config.get("setups", {}).get("trend_pullback", {})
    close, low = bars["close"], bars["low"]
    cur = bars.iloc[-1]

    ema_f = ema(close, ind.get("ema_fast", 9))
    ema_s = ema(close, ind.get("ema_slow", 20))
    ema_t = ema(close, ind.get("ema_trend", 50))
    cur_atr = atr(bars, ind.get("atr_period", 14)).iloc[-1]

    ef, es, et = ema_f.iloc[-1], ema_s.iloc[-1], ema_t.iloc[-1]
    if not (ef > es > et):
        return None
    if cur["low"] > ef or cur["low"] < es:
        return None
    if cur["close"] < ef:
        return None

    depth = ef - cur["low"]
    depth_atr = depth / cur_atr if cur_atr else 0
    if depth_atr < 0.3 or depth_atr > p.get("pullback_depth_atr", 1.0) * 2:
        return None

    entry = round_to_tick(cur["close"])
    swing_low = low.iloc[-10:].min()
    stop = round_to_tick(min(swing_low - cur_atr * 0.2, entry - cur_atr * p.get("atr_stop_mult", 1.2)))
    target = round_to_tick(entry + abs(entry - stop) * p.get("rr_ratio", 2.0))
    rr = reward_risk_ratio(entry, stop, target)
    confidence = min(1.0, 0.5 + depth_atr * 0.2)

    return ManualSignal(
        symbol=symbol, side="BUY", setup="Trend Pullback",
        entry_price=entry, stop_loss=stop, target=target,
        risk_reward=round(rr, 2), confidence=round(confidence, 2),
        reason=f"EMA pullback, depth {depth_atr:.1f} ATR",
        quantity_hint=compute_quantity(entry, stop, config),
        current_price=round(cur["close"], 2),
        timestamp=str(bars.index[-1]),
    )


def scan_range_play(symbol: str, bars: pd.DataFrame, config: dict) -> Optional[ManualSignal]:
    """Trade boundaries of consolidation ranges."""
    ind = config.get("indicators", {})
    p = config.get("setups", {}).get("range_play", {})
    min_bars = p.get("range_min_bars", 20)
    if len(bars) < min_bars + 5:
        return None

    cur = bars.iloc[-1]
    cur_atr = atr(bars, ind.get("atr_period", 14)).iloc[-1]
    window = bars.iloc[-(min_bars + 1):-1]
    range_high, range_low = window["high"].max(), window["low"].min()
    range_width = range_high - range_low

    if range_width > p.get("range_atr_width", 3.0) * cur_atr or range_width == 0:
        return None

    prox = cur_atr * 0.3
    if cur["low"] <= range_low + prox and cur["close"] > cur["open"]:
        side = "BUY"
        entry = round_to_tick(cur["close"])
        stop = round_to_tick(range_low - cur_atr * p.get("atr_stop_mult", 0.8))
        target = round_to_tick(range_high)
        reason = f"Range low bounce (₹{range_low:.2f}–₹{range_high:.2f})"
    elif cur["high"] >= range_high - prox and cur["close"] < cur["open"]:
        side = "SELL"
        entry = round_to_tick(cur["close"])
        stop = round_to_tick(range_high + cur_atr * p.get("atr_stop_mult", 0.8))
        target = round_to_tick(range_low)
        reason = f"Range high rejection (₹{range_low:.2f}–₹{range_high:.2f})"
    else:
        return None

    risk = abs(entry - stop)
    reward = abs(target - entry)
    if risk <= 0 or reward / risk < p.get("rr_ratio", 1.5):
        return None

    rr = reward_risk_ratio(entry, stop, target)
    return ManualSignal(
        symbol=symbol, side=side, setup="Range Play",
        entry_price=entry, stop_loss=stop, target=target,
        risk_reward=round(rr, 2), confidence=0.55,
        reason=reason,
        quantity_hint=compute_quantity(entry, stop, config),
        current_price=round(cur["close"], 2),
        timestamp=str(bars.index[-1]),
    )


SCANNERS = [scan_momentum_breakout, scan_vwap_reversion, scan_trend_pullback, scan_range_play]


def run_full_scan(config: dict) -> tuple[List[ManualSignal], bool]:
    """
    Run all scanners across the watchlist.
    Returns (list of signals, is_demo_mode).
    Falls back to sample data if Yahoo Finance is blocked.
    """
    watchlist = get_watchlist(config)
    interval = config.get("data", {}).get("bar_interval", "5minute")
    # Map config interval names to yfinance format
    yf_interval = {"minute": "1m", "3minute": "3m", "5minute": "5m",
                   "10minute": "10m", "15minute": "15m", "30minute": "30m",
                   "60minute": "60m"}.get(interval, "5m")

    logger.info("Scanning %d symbols on %s bars ...", len(watchlist), yf_interval)
    is_demo = False

    # Try real data first
    all_bars = bulk_fetch(watchlist, interval=yf_interval, period="5d")

    # Fall back to sample data if no real data available
    if not all_bars:
        logger.warning("No live data available — switching to DEMO mode with sample data")
        all_bars = generate_sample_dataset(watchlist, num_bars=100)
        is_demo = True

    signals: List[ManualSignal] = []

    for symbol, bars in all_bars.items():
        for scanner_fn in SCANNERS:
            try:
                sig = scanner_fn(symbol, bars, config)
                if sig:
                    signals.append(sig)
                    break  # one signal per symbol
            except Exception as exc:
                logger.warning("Scanner error %s on %s: %s", scanner_fn.__name__, symbol, exc)

    signals.sort(key=lambda s: s.confidence, reverse=True)
    logger.info("Scan complete — %d signals found%s", len(signals), " (DEMO)" if is_demo else "")
    return signals, is_demo
