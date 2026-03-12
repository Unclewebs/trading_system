"""
main.py – Master control loop for the day-trading system.

Usage:  python main.py
        python main.py --config path/to/config.yaml
"""
from __future__ import annotations
import argparse
import datetime as dt
import logging
import sys
import time
from pathlib import Path

import pytz
import yaml

from broker.auth import authenticate, load_config
from broker.kite_api import KiteBroker
from broker.order_state import OrderStateManager, Trade
from data_source import DataSource
from observability.ledger import Ledger
from observability.logger import setup_logging
from universe import Universe

from setups.momentum_breakout import MomentumBreakout
from setups.vwap_reversion import VWAPReversion
from setups.trend_pullback import TrendPullback
from setups.range_play import RangePlay

from filters import price_action as pa_filter
from filters import volume as vol_filter
from filters import breakouts as bo_filter

import risk as risk_mod
from management.trailing import update_trailing_stop
from management.breakeven import check_breakeven
from management.exit_rules import should_exit, partial_exit_qty

logger = logging.getLogger("trading.main")

SETUP_CLASSES = [MomentumBreakout, VWAPReversion, TrendPullback, RangePlay]


class TradingEngine:
    def __init__(self, config: dict):
        self.config = config
        self.tz = pytz.timezone(config["session"].get("timezone", "Asia/Kolkata"))

        self.kite = authenticate(config)
        self.broker = KiteBroker(self.kite, config)
        self.universe = Universe(self.kite, config)
        self.data_source = DataSource(self.kite, config)
        self.state = OrderStateManager()
        self.ledger = Ledger(config)
        self.setups = [cls(config) for cls in SETUP_CLASSES]

        self.session_cfg = config["session"]
        self.bar_interval = config["data"].get("bar_interval", "5minute")
        self.loop_delay = self._interval_seconds(self.bar_interval)

    def run(self):
        logger.info("=" * 60)
        logger.info("Trading engine starting")
        logger.info("=" * 60)
        self._wait_for_pre_market()
        self._pre_market_setup()
        try:
            self._main_loop()
        except KeyboardInterrupt:
            logger.info("Interrupted by user")
        finally:
            self._end_of_day()

    def _wait_for_pre_market(self):
        pre_start = dt.datetime.strptime(self.session_cfg.get("pre_market_start", "09:00"), "%H:%M").time()
        while True:
            now = dt.datetime.now(self.tz).time()
            if now >= pre_start:
                break
            logger.info("Waiting for pre-market (%s) ...", pre_start)
            time.sleep(30)

    def _pre_market_setup(self):
        logger.info("Building universe & watchlist ...")
        self.universe.build_watchlist()
        tokens = self.universe.tokens
        if not tokens:
            logger.error("Empty watchlist — aborting")
            sys.exit(1)
        logger.info("Subscribing to %d tokens ...", len(tokens))
        if self.config["data"].get("stream_mode") == "websocket":
            self.data_source.stream_ticks(tokens)
        logger.info("Pre-market setup complete")

    def _main_loop(self):
        mkt_open = dt.datetime.strptime(self.session_cfg.get("market_open", "09:15"), "%H:%M").time()
        no_new_after = dt.datetime.strptime(self.session_cfg.get("no_new_entry_after", "15:00"), "%H:%M").time()
        force_exit = dt.datetime.strptime(self.session_cfg.get("force_exit_by", "15:20"), "%H:%M").time()

        while dt.datetime.now(self.tz).time() < mkt_open:
            time.sleep(5)
        logger.info("Market open — entering main loop")

        while True:
            now = dt.datetime.now(self.tz)
            if now.time() >= force_exit:
                logger.info("Force-exit time reached")
                break

            price_map = {}
            for sym_meta in self.universe.watchlist:
                symbol, token = sym_meta.tradingsymbol, sym_meta.instrument_token
                bars = self.data_source.build_bar_series(token)
                if bars.empty:
                    continue
                last_price = float(bars["close"].iloc[-1])
                price_map[symbol] = last_price

                self._manage_open_trade(symbol, token, bars, last_price)

                if now.time() < no_new_after and not self.state.has_open_position(symbol):
                    self._scan_for_entry(sym_meta, bars)

            self._persist_state()
            pnl = self.state.total_pnl(price_map)
            logger.info("Loop tick | open=%d | PnL=%.2f | time=%s", self.state.open_count, pnl, now.strftime("%H:%M:%S"))
            time.sleep(self.loop_delay)

    def _scan_for_entry(self, sym_meta, bars):
        symbol, token = sym_meta.tradingsymbol, sym_meta.instrument_token
        context = {"symbol": symbol, "instrument_token": token, "exchange": sym_meta.exchange}

        for setup in self.setups:
            signal, confidence = setup.should_enter(bars, context)
            if signal is None or confidence < 0.4:
                continue
            if not pa_filter.apply_filter(bars, signal, self.config):
                continue
            if self.config["filters"].get("require_volume_confirm", True):
                if not vol_filter.apply_filter(bars, signal, self.config):
                    continue
            if not bo_filter.apply_filter(bars, signal, self.config):
                continue

            equity = self.config["account"]["capital"]
            rc = risk_mod.risk_check(signal, equity, self.state.realised_pnl(), self.state.open_count, self.config)
            if not rc["passed"]:
                logger.info("Risk reject %s: %s", symbol, rc["reason"])
                continue

            qty = rc["qty"]
            order_id = self.broker.place_order(
                symbol=symbol, qty=qty, transaction_type=signal.side,
                order_type=self.config["execution"].get("order_type", "LIMIT"),
                product=self.config["execution"].get("product_type", "MIS"),
                price=signal.entry_price, exchange=sym_meta.exchange,
            )
            if order_id:
                trade = Trade(symbol=symbol, instrument_token=token, side=signal.side,
                              qty=qty, entry_price=signal.entry_price, stop_price=signal.stop_price,
                              target_price=signal.target_price, order_id=order_id,
                              setup_name=signal.setup_name, reason=signal.reason)
                self.state.open_trade(trade)
                logger.info("ENTRY: %s %s %d x %.2f | SL=%.2f TP=%.2f | %s",
                            signal.side, symbol, qty, signal.entry_price, signal.stop_price, signal.target_price, signal.reason)
                break

    def _manage_open_trade(self, symbol, token, bars, last_price):
        trade = self.state.get_open_for_symbol(symbol)
        if not trade:
            return
        trade_dict = {"symbol": trade.symbol, "side": trade.side, "entry_price": trade.entry_price,
                      "stop_price": trade.stop_price, "target_price": trade.target_price,
                      "qty": trade.qty, "partial_exited": trade.partial_exited}

        do_exit, reason = should_exit(trade_dict, last_price, trade.bars_held, self.config)
        if do_exit:
            self._close_position(trade, last_price, reason)
            return

        pqty = partial_exit_qty(trade_dict, last_price, self.config)
        if pqty > 0:
            self.broker.place_order(symbol=symbol, qty=pqty,
                                    transaction_type="SELL" if trade.side == "BUY" else "BUY",
                                    order_type="MARKET", product=self.config["execution"].get("product_type", "MIS"))
            self.state.mark_partial_exit(trade.trade_id, pqty, last_price)

        be_stop = check_breakeven(trade_dict, last_price, self.config)
        if be_stop is not None:
            self.state.update_stop(trade.trade_id, be_stop)

        new_stop = update_trailing_stop(trade_dict, bars, self.config)
        if new_stop is not None:
            self.state.update_stop(trade.trade_id, new_stop)

        self.state.increment_bars(trade.trade_id)

    def _close_position(self, trade: Trade, price: float, reason: str):
        exit_side = "SELL" if trade.side == "BUY" else "BUY"
        self.broker.place_order(symbol=trade.symbol, qty=trade.qty, transaction_type=exit_side,
                                order_type="MARKET", product=self.config["execution"].get("product_type", "MIS"))
        self.state.close_trade(trade.trade_id, price, reason)
        t = self.state.get_trade(trade.trade_id)
        logger.info("EXIT: %s %s @ %.2f | PnL=%.2f | %s", trade.symbol, exit_side, price, t.pnl if t else 0, reason)

    def _end_of_day(self):
        logger.info("End-of-day: closing all remaining positions ...")
        for trade in list(self.state.open_trades):
            tick = self.data_source.tick_store.latest(trade.instrument_token)
            price = tick["last_price"] if tick else trade.entry_price
            self._close_position(trade, price, "EOD flatten")
        self._persist_state()
        logger.info("=" * 60)
        logger.info("Session complete | Total PnL = %.2f INR", self.state.realised_pnl())
        logger.info("=" * 60)
        self.data_source.stop_stream()
        self.ledger.close()

    def _persist_state(self):
        for td in self.state.all_trades_as_dicts():
            self.ledger.upsert_trade(td)

    @staticmethod
    def _interval_seconds(interval: str) -> int:
        return {"minute": 60, "3minute": 180, "5minute": 300, "10minute": 600, "15minute": 900, "30minute": 1800, "60minute": 3600}.get(interval, 300)


def main():
    parser = argparse.ArgumentParser(description="Day-Trading AI System")
    parser.add_argument("--config", type=str, default="config.yaml")
    args = parser.parse_args()
    config_path = Path(args.config)
    if not config_path.exists():
        print(f"Config file not found: {config_path}")
        sys.exit(1)
    with open(config_path, "r") as f:
        config = yaml.safe_load(f)
    setup_logging(config)
    engine = TradingEngine(config)
    engine.run()


if __name__ == "__main__":
    main()
