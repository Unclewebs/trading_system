"""
broker/kite_api.py – Order placement, modification, cancellation with safety checks.
"""
from __future__ import annotations
import datetime as dt
import logging
import time
from typing import Any, Dict, Optional
import pytz
from kiteconnect import KiteConnect

logger = logging.getLogger("trading.broker.kite_api")


class KiteBroker:
    def __init__(self, kite_client: KiteConnect, config: dict):
        self.kite = kite_client
        self.config = config
        self.exec_cfg = config.get("execution", {})
        self.session_cfg = config.get("session", {})
        self._order_timestamps: list[float] = []

    def place_order(
        self, symbol: str, qty: int, transaction_type: str,
        order_type: str = "LIMIT", product: str = "MIS",
        price: Optional[float] = None, trigger_price: Optional[float] = None,
        exchange: str = "NSE", tag: str = "DAYBOT",
    ) -> Optional[str]:
        if not self._market_open():
            logger.warning("Order rejected: market closed")
            return None
        if not self._rate_limit_ok():
            logger.warning("Order rejected: rate limit")
            return None
        if self.exec_cfg.get("dry_run", True):
            logger.info("[DRY-RUN] %s %s %d x %s @ %s trig=%s", transaction_type, symbol, qty, order_type, price, trigger_price)
            return f"DRY-{int(time.time()*1000)}"
        try:
            order_id = self.kite.place_order(
                variety=self.kite.VARIETY_REGULAR, exchange=exchange,
                tradingsymbol=symbol, transaction_type=transaction_type,
                quantity=qty, order_type=order_type, product=product,
                price=price, trigger_price=trigger_price, tag=tag,
            )
            self._record_order_time()
            logger.info("Order placed: id=%s %s %s %d @ %s", order_id, transaction_type, symbol, qty, price)
            return str(order_id)
        except Exception as exc:
            logger.error("Order failed: %s", exc)
            return None

    def modify_order(self, order_id: str, new_qty: Optional[int] = None,
                     new_price: Optional[float] = None, new_trigger: Optional[float] = None) -> bool:
        if self.exec_cfg.get("dry_run", True):
            logger.info("[DRY-RUN] Modify %s -> qty=%s price=%s trigger=%s", order_id, new_qty, new_price, new_trigger)
            return True
        kwargs: Dict[str, Any] = {"variety": self.kite.VARIETY_REGULAR, "order_id": order_id}
        if new_qty is not None: kwargs["quantity"] = new_qty
        if new_price is not None: kwargs["price"] = new_price
        if new_trigger is not None: kwargs["trigger_price"] = new_trigger
        try:
            self.kite.modify_order(**kwargs)
            return True
        except Exception as exc:
            logger.error("Modify failed %s: %s", order_id, exc)
            return False

    def cancel_order(self, order_id: str) -> bool:
        if self.exec_cfg.get("dry_run", True):
            logger.info("[DRY-RUN] Cancel %s", order_id)
            return True
        try:
            self.kite.cancel_order(variety=self.kite.VARIETY_REGULAR, order_id=order_id)
            return True
        except Exception as exc:
            logger.error("Cancel failed %s: %s", order_id, exc)
            return False

    def get_orders(self) -> list:
        try: return self.kite.orders() or []
        except Exception: return []

    def get_positions(self) -> dict:
        try: return self.kite.positions() or {"day": [], "net": []}
        except Exception: return {"day": [], "net": []}

    def _market_open(self) -> bool:
        tz = pytz.timezone(self.session_cfg.get("timezone", "Asia/Kolkata"))
        now = dt.datetime.now(tz).time()
        mkt_open = dt.datetime.strptime(self.session_cfg.get("market_open", "09:15"), "%H:%M").time()
        mkt_close = dt.datetime.strptime(self.session_cfg.get("market_close", "15:30"), "%H:%M").time()
        return mkt_open <= now <= mkt_close

    def _rate_limit_ok(self) -> bool:
        limit = self.exec_cfg.get("rate_limit_orders_per_sec", 3)
        now = time.time()
        self._order_timestamps = [t for t in self._order_timestamps if now - t < 1.0]
        return len(self._order_timestamps) < limit

    def _record_order_time(self):
        self._order_timestamps.append(time.time())
