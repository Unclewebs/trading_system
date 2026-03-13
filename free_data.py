"""
free_data.py – Fetch NSE intraday data using yfinance (no API key required).
"""
from __future__ import annotations
import datetime as dt
import logging
import os
import ssl
from typing import List, Optional

import numpy as np
import pandas as pd

# ── Fix SSL issues in corporate / restricted networks ──
# Disable SSL verification for yfinance's underlying HTTP layer
os.environ["PYTHONHTTPSVERIFY"] = "0"
os.environ["CURL_CA_BUNDLE"] = ""
os.environ["REQUESTS_CA_BUNDLE"] = ""

# Use Windows system certificate store
try:
    import truststore
    truststore.inject_into_ssl()
except Exception:
    pass

import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Patch yfinance session to skip SSL verification
import yfinance as yf
try:
    yf.utils.get_all_by_isin  # trigger import
except AttributeError:
    pass

# Monkey-patch requests Session used by yfinance to disable SSL verify
import requests as _requests
_orig_send = _requests.Session.send
def _patched_send(self, request, **kwargs):
    kwargs["verify"] = False
    return _orig_send(self, request, **kwargs)
_requests.Session.send = _patched_send

# Also patch curl_cffi if available (used by newer yfinance)
try:
    import curl_cffi.requests as _curl_requests
    _orig_curl_get = _curl_requests.Session.get
    def _patched_curl_get(self, url, **kwargs):
        kwargs["verify"] = False
        return _orig_curl_get(self, url, **kwargs)
    _curl_requests.Session.get = _patched_curl_get

    _orig_curl_request = _curl_requests.Session.request
    def _patched_curl_request(self, method, url, **kwargs):
        kwargs["verify"] = False
        return _orig_curl_request(self, method, url, **kwargs)
    _curl_requests.Session.request = _patched_curl_request
except ImportError:
    pass

logger = logging.getLogger("trading.free_data")

# Map of popular NSE symbols to their Yahoo Finance tickers
# Yahoo uses ".NS" suffix for NSE stocks
_WATCHLIST_DEFAULT = [
    "RELIANCE", "TCS", "HDFCBANK", "INFY", "ICICIBANK",
    "HINDUNILVR", "SBIN", "BHARTIARTL", "KOTAKBANK", "ITC",
    "LT", "AXISBANK", "BAJFINANCE", "MARUTI", "HCLTECH",
    "SUNPHARMA", "TITAN", "ASIANPAINT", "ULTRACEMCO", "WIPRO",
    "TATAMOTORS", "TATASTEEL", "POWERGRID", "NTPC", "ADANIENT",
    "JSWSTEEL", "TECHM", "INDUSINDBK", "COALINDIA", "DRREDDY",
]


def nse_to_yahoo(symbol: str) -> str:
    """Convert NSE symbol to Yahoo Finance ticker."""
    return f"{symbol}.NS"


def get_watchlist(config: dict) -> List[str]:
    """Return the watchlist from config or use defaults."""
    custom = config.get("manual_watchlist", [])
    if custom:
        return custom
    return _WATCHLIST_DEFAULT[:config.get("universe", {}).get("watchlist_limit", 30)]


def fetch_intraday_bars(symbol: str, interval: str = "5m", period: str = "5d") -> pd.DataFrame:
    """
    Fetch intraday OHLCV bars from Yahoo Finance.
    interval: 1m, 2m, 5m, 15m, 30m, 60m, 90m
    period: 1d, 5d, 1mo (max 60 days for intraday)
    """
    yahoo_ticker = nse_to_yahoo(symbol)
    try:
        df = yf.download(yahoo_ticker, period=period, interval=interval,
                         progress=False, auto_adjust=True, timeout=10)
        if df is None or df.empty:
            logger.warning("No data for %s", symbol)
            return pd.DataFrame()
        # Flatten MultiIndex columns if present
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = [c[0] if isinstance(c, tuple) else c for c in df.columns]
        df.columns = [c.lower().strip() for c in df.columns]
        # Keep only OHLCV columns
        cols = ["open", "high", "low", "close", "volume"]
        df = df[[c for c in cols if c in df.columns]]
        df.index.name = "datetime"
        return df
    except Exception as exc:
        logger.error("Failed to fetch %s: %s", symbol, exc)
        return pd.DataFrame()


def fetch_daily_bars(symbol: str, period: str = "3mo") -> pd.DataFrame:
    """Fetch daily OHLCV bars for longer-term analysis."""
    yahoo_ticker = nse_to_yahoo(symbol)
    try:
        df = yf.download(yahoo_ticker, period=period, interval="1d",
                         progress=False, auto_adjust=True, timeout=10)
        if df is None or df.empty:
            return pd.DataFrame()
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = [c[0] if isinstance(c, tuple) else c for c in df.columns]
        df.columns = [c.lower().strip() for c in df.columns]
        cols = ["open", "high", "low", "close", "volume"]
        df = df[[c for c in cols if c in df.columns]]
        df.index.name = "datetime"
        return df
    except Exception as exc:
        logger.error("Failed to fetch daily %s: %s", symbol, exc)
        return pd.DataFrame()


def get_current_price(symbol: str) -> Optional[float]:
    """Get the latest available price for a symbol."""
    yahoo_ticker = nse_to_yahoo(symbol)
    try:
        df = yf.download(yahoo_ticker, period="1d", interval="1m",
                         progress=False, auto_adjust=True, timeout=10)
        if df is not None and not df.empty:
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = [c[0] if isinstance(c, tuple) else c for c in df.columns]
            df.columns = [c.lower().strip() for c in df.columns]
            return float(df["close"].iloc[-1])
        return None
    except Exception:
        return None


def _yahoo_accessible() -> bool:
    """Quick check: can we reach Yahoo Finance at all? Times out in 3 seconds."""
    import requests as _req
    try:
        resp = _req.get("https://query1.finance.yahoo.com/v7/finance/quote?symbols=RELIANCE.NS",
                        timeout=3, verify=False)
        return resp.status_code == 200 and "chart" not in resp.text[:100].lower() or resp.status_code == 200
    except Exception:
        return False


def bulk_fetch(symbols: List[str], interval: str = "5m", period: str = "5d") -> dict[str, pd.DataFrame]:
    """Fetch bars for multiple symbols at once. Returns {symbol: DataFrame}."""
    results = {}

    # Quick connectivity check first
    if not _yahoo_accessible():
        logger.warning("Yahoo Finance not accessible — returning empty (caller should use sample data)")
        return results

    yahoo_tickers = [nse_to_yahoo(s) for s in symbols]
    ticker_str = " ".join(yahoo_tickers)
    try:
        df = yf.download(ticker_str, period=period, interval=interval,
                         progress=False, auto_adjust=True, group_by="ticker",
                         timeout=30)
        if df is None or df.empty:
            logger.warning("Bulk download returned no data")
            return results
        for sym in symbols:
            ytk = nse_to_yahoo(sym)
            try:
                if isinstance(df.columns, pd.MultiIndex):
                    sdf = df[ytk].copy() if ytk in df.columns.get_level_values(0) else None
                else:
                    sdf = df.copy()  # single ticker case
                if sdf is None or sdf.empty:
                    continue
                sdf.columns = [c.lower().strip() for c in sdf.columns]
                cols = ["open", "high", "low", "close", "volume"]
                sdf = sdf[[c for c in cols if c in sdf.columns]].dropna()
                sdf.index.name = "datetime"
                if not sdf.empty:
                    results[sym] = sdf
            except Exception as exc:
                logger.warning("Parse error for %s: %s", sym, exc)
    except Exception as exc:
        logger.error("Bulk download failed: %s — falling back to one-by-one", exc)
        for sym in symbols:
            df = fetch_intraday_bars(sym, interval, period)
            if not df.empty:
                results[sym] = df
    logger.info("Fetched data for %d / %d symbols", len(results), len(symbols))
    return results
