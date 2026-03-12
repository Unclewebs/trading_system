# Day-Trading AI System

An automated intraday trading system built on top of **Zerodha Kite Connect**. It scans a dynamically built watchlist, detects trade setups via technical indicators, enforces risk management, places orders, and manages open positions — all within a single market session.

---

## Table of Contents

1. [Architecture Overview](#architecture-overview)
2. [Project Structure](#project-structure)
3. [Root-Level Files](#root-level-files)
4. [Folder Details](#folder-details)
   - [broker/](#broker)
   - [indicators/](#indicators)
   - [setups/](#setups)
   - [filters/](#filters)
   - [management/](#management)
   - [observability/](#observability)
   - [logs/](#logs)
5. [Configuration Reference](#configuration-reference)
6. [Prerequisites](#prerequisites)
7. [Installation & Setup](#installation--setup)
8. [Running the System](#running-the-system)
9. [Dry-Run Mode](#dry-run-mode)
10. [Webhook / Status Endpoint](#webhook--status-endpoint)

---

## Architecture Overview

```
┌──────────────┐   ticks   ┌──────────────┐  bars  ┌───────────┐
│  Kite WS /   │ ────────► │  DataSource  │ ─────► │  Setups   │
│  Historical  │           │  (TickStore) │        │  Engine   │
└──────────────┘           └──────────────┘        └─────┬─────┘
                                                         │ signals
        ┌────────────┐    ┌──────────┐    ┌──────────────▼──────┐
        │  Filters   │◄───│  Risk    │◄───│   TradingEngine     │
        │  (PA/Vol/  │    │  Module  │    │   (main.py)         │
        │  Breakout) │    └──────────┘    └──────────┬──────────┘
        └────────────┘                               │ orders
                              ┌───────────────┐      │
                              │  KiteBroker   │◄─────┘
                              │  (order API)  │
                              └───────┬───────┘
                                      │
              ┌───────────────────────▼─────────────────┐
              │  Management (trailing / breakeven / exit)│
              └───────────────────────┬─────────────────┘
                                      │
              ┌───────────────────────▼───────────┐
              │  Observability (Ledger + Logger)  │
              └───────────────────────────────────┘
```

**Lifecycle of a single session:**

1. Wait for pre-market time (default 09:00 IST).
2. Build a watchlist of liquid NSE equities filtered by price, volume, and liquidity score.
3. Subscribe to live tick data via Kite WebSocket.
4. At market open (09:15), enter the main loop — scan every bar interval (default 5 min):
   - Compute indicators for each watchlist symbol.
   - Run each setup (Momentum Breakout, VWAP Reversion, Trend Pullback, Range Play).
   - Pass signals through confirmation filters (price-action, volume, breakout).
   - Execute risk checks (position sizing, daily-loss cap, max open trades).
   - Place orders via `KiteBroker`.
   - Manage open positions — trailing stops, breakeven moves, partial exits, forced exits.
5. At `force_exit_by` time (15:20), flatten all remaining positions.
6. Persist final state to the SQLite ledger and shut down.

---

## Project Structure

```
trading_system/
├── config.yaml              # Master configuration file
├── main.py                  # Entry point — TradingEngine & main loop
├── data_source.py           # Real-time tick streaming & historical bars
├── universe.py              # Watchlist / universe construction
├── risk.py                  # Position sizing & daily-loss-cap logic
├── stops_and_targets.py     # Distance / R-multiple / PnL helpers
├── webhook_listener.py      # Optional HTTP status & alert endpoint
├── requirements.txt         # Python dependencies
│
├── broker/                  # Broker integration (Zerodha Kite)
│   ├── auth.py              # Authentication & token management
│   ├── kite_api.py          # Order placement / modification / cancellation
│   └── order_state.py       # In-memory trade & position ledger
│
├── indicators/              # Technical indicator calculations
│   ├── core.py              # EMA, SMA, ATR, VWAP, Bollinger Bands
│   └── rsi.py               # Relative Strength Index
│
├── setups/                  # Trade setup detection strategies
│   ├── base.py              # Abstract BaseSetup & TradeSignal dataclass
│   ├── momentum_breakout.py # High-volume breakout above resistance
│   ├── vwap_reversion.py    # Mean-reversion towards session VWAP
│   ├── trend_pullback.py    # Buy dips in uptrends (EMA pullback)
│   └── range_play.py        # Trade boundaries of consolidation ranges
│
├── filters/                 # Signal confirmation filters
│   ├── breakouts.py         # Breakout price-level confirmation
│   ├── price_action.py      # Candlestick body & wick validation
│   └── volume.py            # Volume-above-average confirmation
│
├── management/              # Open-position management
│   ├── trailing.py          # ATR-based & MA-based trailing stops
│   ├── breakeven.py         # Move stop to break-even after N-R profit
│   └── exit_rules.py        # Stop/target/time exit logic & partial exits
│
├── observability/           # Logging & trade journaling
│   ├── logger.py            # Structured JSON logging setup
│   └── ledger.py            # SQLite trade journal (upsert, daily PnL)
│
└── logs/                    # Runtime log output directory
```

---

## Root-Level Files

| File | Purpose |
|---|---|
| **config.yaml** | Central YAML configuration — broker credentials, account risk parameters, indicator settings, setup parameters, session times, execution options, and logging settings. |
| **main.py** | Application entry point. Contains `TradingEngine` which orchestrates the full session: pre-market setup → main loop (scan, filter, risk-check, order, manage) → end-of-day flatten. |
| **data_source.py** | Wraps Kite Connect's WebSocket (`KiteTicker`) for live tick streaming and the historical-data API for building OHLCV bar series. Includes a thread-safe `TickStore`. |
| **universe.py** | Builds the daily watchlist by fetching all NSE equity instruments, filtering by price range, average volume, and a computed liquidity score, then flagging pre-market gappers. |
| **risk.py** | Computes per-trade position size from account equity, risk-per-trade %, and stop distance. Enforces daily-loss cap and max-open-trades limit. |
| **stops_and_targets.py** | Pure utility functions — stop/target distance, reward-risk ratio, R-multiple, tick rounding, and simple PnL calculation. |
| **webhook_listener.py** | Optional lightweight HTTP server (port 5555) exposing `/status` and `/trades` GET endpoints and a `/callback` POST endpoint for external alerts. |
| **requirements.txt** | Python package dependencies for the project. |

---

## Folder Details

### `broker/`

Handles all interaction with the Zerodha Kite Connect API.

| File | Description |
|---|---|
| **auth.py** | Manages the Kite Connect OAuth flow. Can run interactively (`python -m broker.auth`) to open a browser, capture the `request_token` via a local callback server, generate a session, and persist the `access_token` back to `config.yaml`. |
| **kite_api.py** | `KiteBroker` class — places, modifies, and cancels orders with built-in guards: market-hours check, rate limiting (orders/sec), and a **dry-run mode** that logs simulated orders without touching the exchange. |
| **order_state.py** | `OrderStateManager` — in-memory registry of all `Trade` objects. Tracks open/closed status, partial exits, stop/target updates, bars held, and realised PnL. |

### `indicators/`

Stateless technical indicator functions that operate on pandas DataFrames / Series.

| File | Indicators |
|---|---|
| **core.py** | EMA, SMA, ATR (Wilder smoothing), session VWAP, Bollinger Bands. |
| **rsi.py** | Relative Strength Index (Wilder's smoothed). |

### `setups/`

Each file implements a specific trade setup strategy by extending the abstract `BaseSetup` class.

| File | Strategy | Entry Logic (simplified) |
|---|---|---|
| **base.py** | Abstract interface | Defines `TradeSignal` dataclass and `BaseSetup` ABC with `should_enter`, `compute_stop`, `compute_target`. |
| **momentum_breakout.py** | Momentum Breakout | Price closes above the 20-bar high with fast EMA > slow EMA and volume surge ≥ 1.5× average. |
| **vwap_reversion.py** | VWAP Reversion | Price is ≥ 2 ATR away from session VWAP with a reversal candle (bullish bar for longs, bearish for shorts). |
| **trend_pullback.py** | Trend Pullback | All three EMAs (9/20/50) stacked bullish; price pulls back to the fast EMA zone with a close back above it. |
| **range_play.py** | Range Play | Price is within a tight consolidation range (< 3 ATR wide) and bounces off range low or rejects range high. |

All setups produce a `TradeSignal` with entry, stop, and target prices plus a confidence score.

### `filters/`

Post-signal confirmation filters. A signal must pass **all enabled filters** before an order is placed.

| File | What it checks |
|---|---|
| **price_action.py** | Candle body ≥ 40% of full range; direction matches signal side; no excessive opposing wicks. |
| **volume.py** | Current bar volume ≥ 1× the 20-bar average; optional spike cap. |
| **breakouts.py** | If a breakout level exists, confirms price closed beyond it with candle body strength ≥ 30%. |

### `management/`

Manages open positions after entry.

| File | Responsibility |
|---|---|
| **trailing.py** | Moves the stop-loss upward (for longs) using either ATR-trail or MA-trail method. Only tightens, never widens. |
| **breakeven.py** | Once unrealised profit reaches a configurable R-multiple (default 1.0R), moves the stop to entry price + buffer. |
| **exit_rules.py** | Checks whether to fully exit (stop hit, target hit, max-bars exceeded, session force-exit). Also computes partial exit quantity (leave a "runner" portion). |

### `observability/`

Logging and persistent trade journaling.

| File | Description |
|---|---|
| **logger.py** | Configures Python logging with a JSON formatter for file output and a human-readable formatter for the console. Log level and file path are driven by `config.yaml`. |
| **ledger.py** | `Ledger` class backed by SQLite (WAL mode). Upserts every trade on each loop tick so the journal survives crashes. Provides a `daily_pnl()` query. |

### `logs/`

Runtime directory where `trading.log` (and any rotated files) are written. Created automatically on first run.

---

## Configuration Reference

All configuration lives in `config.yaml`. Key sections:

| Section | Purpose |
|---|---|
| `broker` | Kite Connect API key, secret, access/request tokens, redirect URL. |
| `account` | Starting capital, max position size, risk per trade (%), daily loss cap (%), max open trades. |
| `universe` | Exchange, watchlist limit, min/max price, min average volume, liquidity score threshold, gap %. |
| `data` | Bar interval (`5minute`), lookback bars, stream mode (`websocket`), poll interval. |
| `indicators` | Periods for EMA (fast/slow/trend), ATR, RSI; RSI overbought/oversold thresholds; VWAP window. |
| `setups` | Per-setup tuning — volume surge multiplier, breakout margin, ATR stop multiplier, R:R ratio, etc. |
| `filters` | Toggle volume confirmation, min candle body %, RSI confirmation. |
| `management` | Trail method (`atr`/`ma`), trail multiplier, breakeven trigger R, runner %, max hold bars. |
| `execution` | Order type (`LIMIT`/`MARKET`), product type (`MIS`), slippage buffer, rate limit, **dry_run** flag. |
| `logging` | Log level, log file path, JSON format toggle. |
| `ledger` | SQLite database path. |
| `webhook` | Enable/disable, host, port. |
| `session` | Pre-market start, market open/close, no-new-entry cut-off, force-exit time, timezone. |

---

## Prerequisites

- **Python 3.10+**
- A **Zerodha Kite Connect** developer account with a valid API key and secret.
- Network access to Kite Connect APIs (`api.kite.trade`).

---

## Installation & Setup

### 1. Clone the repository

```bash
git clone <repo-url> trading_system
cd trading_system
```

### 2. Create a virtual environment

```bash
python -m venv venv

# Windows
venv\Scripts\activate

# macOS / Linux
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure credentials

Open `config.yaml` and fill in your Kite Connect credentials:

```yaml
broker:
  api_key: "YOUR_API_KEY"
  api_secret: "YOUR_API_SECRET"
```

### 5. Authenticate (first-time / daily)

Kite Connect access tokens expire daily. Run the interactive auth helper to log in via the browser and save a fresh token:

```bash
python -m broker.auth
```

This will:
1. Open the Kite login page in your default browser.
2. Capture the `request_token` from the redirect callback.
3. Generate a session and write the `access_token` back into `config.yaml`.

---

## Running the System

### Start the trading engine

```bash
python main.py
```

Or with a custom config path:

```bash
python main.py --config path/to/config.yaml
```

**What happens:**

1. Logging is initialised (console + `logs/trading.log`).
2. The engine authenticates with Kite Connect.
3. Waits until pre-market time (09:00 IST).
4. Builds the universe/watchlist and subscribes to WebSocket ticks.
5. At 09:15, the main loop starts — scanning for setups, placing orders, and managing trades every 5 minutes.
6. At 15:20, all open positions are force-closed.
7. The session summary (total PnL) is logged and the process exits.

### Monitor in real time

- **Console output** — human-readable logs with timestamps.
- **Log file** — structured JSON in `logs/trading.log`.
- **Webhook** (if enabled) — `GET http://127.0.0.1:5555/status` and `GET http://127.0.0.1:5555/trades`.

---

## Dry-Run Mode

By default, `config.yaml` ships with `dry_run: true` under the `execution` section:

```yaml
execution:
  dry_run: true
```

In dry-run mode, the system runs the full pipeline — data, indicators, setups, filters, risk — but **no real orders are sent** to the exchange. Simulated order IDs prefixed with `DRY-` are logged instead. This is recommended for testing and validation before going live.

Set `dry_run: false` to enable live order execution.

---

## Webhook / Status Endpoint

When `webhook.enabled` is `true` in the config, a lightweight HTTP server starts on `127.0.0.1:5555`:

| Endpoint | Method | Description |
|---|---|---|
| `/status` | GET | Returns current engine status as JSON. |
| `/trades` | GET | Returns the list of trades (open + closed) as JSON. |
| `/callback` | POST | Receives external alert payloads (e.g., from TradingView). |

---

> **Disclaimer:** This system is for educational and research purposes. Automated trading involves significant financial risk. Always test thoroughly in dry-run mode before deploying with real capital.
