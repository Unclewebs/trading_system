"""
broker/order_state.py – Local order & position ledger (in-memory).
"""
from __future__ import annotations
import datetime as dt
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger("trading.broker.order_state")


@dataclass
class Trade:
    trade_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    symbol: str = ""
    instrument_token: int = 0
    side: str = "BUY"
    qty: int = 0
    entry_price: float = 0.0
    stop_price: float = 0.0
    target_price: float = 0.0
    order_id: str = ""
    stop_order_id: str = ""
    status: str = "PENDING"
    entry_time: Optional[dt.datetime] = None
    exit_time: Optional[dt.datetime] = None
    exit_price: float = 0.0
    pnl: float = 0.0
    bars_held: int = 0
    partial_exited: bool = False
    setup_name: str = ""
    reason: str = ""
    extra: Dict[str, Any] = field(default_factory=dict)


class OrderStateManager:
    def __init__(self):
        self._trades: Dict[str, Trade] = {}
        self._by_symbol: Dict[str, str] = {}

    def open_trade(self, trade: Trade):
        trade.status = "OPEN"
        trade.entry_time = trade.entry_time or dt.datetime.now()
        self._trades[trade.trade_id] = trade
        self._by_symbol[trade.symbol] = trade.trade_id
        logger.info("Trade opened: %s %s %s x%d @ %.2f", trade.trade_id, trade.side, trade.symbol, trade.qty, trade.entry_price)

    def close_trade(self, trade_id: str, exit_price: float, reason: str = ""):
        trade = self._trades.get(trade_id)
        if not trade: return
        trade.exit_price = exit_price
        trade.exit_time = dt.datetime.now()
        trade.status = "CLOSED"
        trade.reason = reason
        trade.pnl = (exit_price - trade.entry_price) * trade.qty if trade.side == "BUY" else (trade.entry_price - exit_price) * trade.qty
        self._by_symbol.pop(trade.symbol, None)
        logger.info("Trade closed: %s %s PnL=%.2f (%s)", trade.trade_id, trade.symbol, trade.pnl, reason)

    def update_stop(self, trade_id: str, new_stop: float):
        trade = self._trades.get(trade_id)
        if trade: trade.stop_price = new_stop

    def update_target(self, trade_id: str, new_target: float):
        trade = self._trades.get(trade_id)
        if trade: trade.target_price = new_target

    def mark_partial_exit(self, trade_id: str, closed_qty: int, exit_price: float):
        trade = self._trades.get(trade_id)
        if not trade: return
        trade.partial_exited = True
        partial_pnl = (exit_price - trade.entry_price) * closed_qty if trade.side == "BUY" else (trade.entry_price - exit_price) * closed_qty
        trade.pnl += partial_pnl
        trade.qty -= closed_qty
        if trade.qty <= 0:
            self.close_trade(trade_id, exit_price, "full partial exit")

    def increment_bars(self, trade_id: str):
        trade = self._trades.get(trade_id)
        if trade: trade.bars_held += 1

    @property
    def open_trades(self) -> List[Trade]:
        return [t for t in self._trades.values() if t.status == "OPEN"]

    @property
    def closed_trades(self) -> List[Trade]:
        return [t for t in self._trades.values() if t.status == "CLOSED"]

    @property
    def open_count(self) -> int:
        return len(self.open_trades)

    def get_trade(self, trade_id: str) -> Optional[Trade]:
        return self._trades.get(trade_id)

    def get_open_for_symbol(self, symbol: str) -> Optional[Trade]:
        tid = self._by_symbol.get(symbol)
        return self._trades.get(tid) if tid else None

    def has_open_position(self, symbol: str) -> bool:
        return symbol in self._by_symbol

    def realised_pnl(self) -> float:
        return sum(t.pnl for t in self.closed_trades)

    def unrealised_pnl(self, price_map: Dict[str, float]) -> float:
        total = 0.0
        for t in self.open_trades:
            px = price_map.get(t.symbol, t.entry_price)
            total += (px - t.entry_price) * t.qty if t.side == "BUY" else (t.entry_price - px) * t.qty
        return total

    def total_pnl(self, price_map: Dict[str, float]) -> float:
        return self.realised_pnl() + self.unrealised_pnl(price_map)

    def all_trades_as_dicts(self) -> List[dict]:
        import dataclasses
        return [dataclasses.asdict(t) for t in self._trades.values()]
