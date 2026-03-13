"""
sample_data.py – Generate realistic sample OHLCV data for demo mode.

When Yahoo Finance is blocked (e.g., corporate proxy), the dashboard
falls back to this module so you can still see the UI and workflow.
"""
from __future__ import annotations
import datetime as dt
import logging
import random
from typing import Dict, List

import numpy as np
import pandas as pd

logger = logging.getLogger("trading.sample_data")

# Realistic NSE stock starting prices (approximate)
SAMPLE_STOCKS = {
    "RELIANCE":    {"price": 2450.0, "vol_base": 8_000_000, "volatility": 0.015},
    "TCS":         {"price": 3650.0, "vol_base": 2_500_000, "volatility": 0.012},
    "HDFCBANK":    {"price": 1620.0, "vol_base": 6_000_000, "volatility": 0.013},
    "INFY":        {"price": 1480.0, "vol_base": 5_000_000, "volatility": 0.014},
    "ICICIBANK":   {"price": 1080.0, "vol_base": 7_000_000, "volatility": 0.016},
    "SBIN":        {"price": 780.0,  "vol_base": 12_000_000, "volatility": 0.018},
    "BHARTIARTL":  {"price": 1550.0, "vol_base": 3_500_000, "volatility": 0.013},
    "KOTAKBANK":   {"price": 1750.0, "vol_base": 2_000_000, "volatility": 0.011},
    "ITC":         {"price": 430.0,  "vol_base": 10_000_000, "volatility": 0.010},
    "LT":          {"price": 3500.0, "vol_base": 1_800_000, "volatility": 0.014},
    "AXISBANK":    {"price": 1150.0, "vol_base": 5_500_000, "volatility": 0.016},
    "BAJFINANCE":  {"price": 6800.0, "vol_base": 1_200_000, "volatility": 0.018},
    "MARUTI":      {"price": 12200.0, "vol_base": 400_000,  "volatility": 0.012},
    "HCLTECH":     {"price": 1600.0, "vol_base": 2_200_000, "volatility": 0.013},
    "SUNPHARMA":   {"price": 1750.0, "vol_base": 2_800_000, "volatility": 0.014},
    "TITAN":       {"price": 3200.0, "vol_base": 1_500_000, "volatility": 0.015},
    "TATAMOTORS":  {"price": 720.0,  "vol_base": 9_000_000, "volatility": 0.020},
    "TATASTEEL":   {"price": 145.0,  "vol_base": 15_000_000, "volatility": 0.019},
    "WIPRO":       {"price": 470.0,  "vol_base": 4_000_000, "volatility": 0.013},
    "POWERGRID":   {"price": 310.0,  "vol_base": 6_000_000, "volatility": 0.011},
    "NTPC":        {"price": 350.0,  "vol_base": 8_000_000, "volatility": 0.012},
    "JSWSTEEL":    {"price": 880.0,  "vol_base": 4_500_000, "volatility": 0.017},
    "TECHM":       {"price": 1550.0, "vol_base": 2_000_000, "volatility": 0.015},
    "DRREDDY":     {"price": 6200.0, "vol_base": 600_000,   "volatility": 0.013},
    "COALINDIA":   {"price": 410.0,  "vol_base": 7_000_000, "volatility": 0.014},
    "ADANIENT":    {"price": 2800.0, "vol_base": 3_000_000, "volatility": 0.025},
    "INDUSINDBK":  {"price": 1400.0, "vol_base": 3_000_000, "volatility": 0.018},
    "ASIANPAINT":  {"price": 2650.0, "vol_base": 1_000_000, "volatility": 0.011},
    "ULTRACEMCO":  {"price": 10500.0, "vol_base": 300_000,  "volatility": 0.012},
    "HINDUNILVR":  {"price": 2350.0, "vol_base": 1_500_000, "volatility": 0.010},
}


def generate_intraday_bars(
    symbol: str,
    num_bars: int = 100,
    interval_minutes: int = 5,
    trend: str = "random",  # "up", "down", "range", "random"
) -> pd.DataFrame:
    """
    Generate realistic 5-min OHLCV bars for a single symbol.
    Includes realistic patterns: trends, pullbacks, breakouts, ranges.
    """
    meta = SAMPLE_STOCKS.get(symbol, {"price": 1000.0, "vol_base": 2_000_000, "volatility": 0.015})
    base_price = meta["price"]
    vol_base = meta["vol_base"]
    vol_per_bar = vol_base / 75  # ~75 bars per session
    volatility = meta["volatility"]

    if trend == "random":
        trend = random.choice(["up", "down", "range", "breakout", "pullback"])

    # Build a price series with realistic micro-structure
    prices = [base_price]
    for i in range(num_bars - 1):
        pct = i / num_bars
        drift = 0.0
        if trend == "up":
            drift = volatility * 0.3
        elif trend == "down":
            drift = -volatility * 0.3
        elif trend == "breakout" and pct > 0.75:
            drift = volatility * 0.8
        elif trend == "pullback":
            if pct < 0.6:
                drift = volatility * 0.3
            else:
                drift = -volatility * 0.15
        elif trend == "range":
            drift = 0.0

        noise = np.random.normal(drift, volatility)
        new_price = prices[-1] * (1 + noise)
        prices.append(max(new_price, base_price * 0.8))  # floor

    # Build OHLCV from the close series
    now = dt.datetime.now()
    market_open = now.replace(hour=9, minute=15, second=0, microsecond=0)
    timestamps = [market_open + dt.timedelta(minutes=interval_minutes * i) for i in range(num_bars)]

    data = []
    for i, (ts, close) in enumerate(zip(timestamps, prices)):
        bar_vol = volatility * abs(np.random.normal(1, 0.4))
        high = close * (1 + bar_vol)
        low = close * (1 - bar_vol)
        open_price = close * (1 + np.random.normal(0, volatility * 0.3))
        open_price = max(low, min(high, open_price))

        # Last few bars: inject a volume surge for breakout scenarios
        vol_mult = 1.0
        if trend == "breakout" and i >= num_bars - 5:
            vol_mult = random.uniform(1.8, 3.5)

        volume = int(vol_per_bar * random.uniform(0.3, 2.0) * vol_mult)
        data.append({
            "open": round(open_price, 2),
            "high": round(high, 2),
            "low": round(low, 2),
            "close": round(close, 2),
            "volume": volume,
        })

    df = pd.DataFrame(data, index=pd.DatetimeIndex(timestamps, name="datetime"))
    return df


def generate_sample_dataset(symbols: List[str] | None = None, num_bars: int = 100) -> Dict[str, pd.DataFrame]:
    """
    Generate a full set of sample bars for the watchlist.
    Deliberately injects different market patterns to produce diverse signals.
    """
    if symbols is None:
        symbols = list(SAMPLE_STOCKS.keys())[:30]

    patterns = ["up", "down", "range", "breakout", "pullback"]
    result = {}
    for i, sym in enumerate(symbols):
        pattern = patterns[i % len(patterns)]
        result[sym] = generate_intraday_bars(sym, num_bars=num_bars, trend=pattern)

    logger.info("[DEMO MODE] Generated sample data for %d symbols", len(result))
    return result
