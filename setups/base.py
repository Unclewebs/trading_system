"""
setups/base.py – Abstract interface for all trading setups.
"""
from __future__ import annotations
import abc
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple
import pandas as pd


@dataclass
class TradeSignal:
    symbol: str
    instrument_token: int
    side: str                      # BUY | SELL
    entry_price: float
    stop_price: float
    target_price: float
    reason: str
    confidence: float
    setup_name: str = ""
    extra: Dict[str, Any] = field(default_factory=dict)

    @property
    def risk(self) -> float:
        return abs(self.entry_price - self.stop_price)

    @property
    def reward(self) -> float:
        return abs(self.target_price - self.entry_price)

    @property
    def rr(self) -> float:
        r = self.risk
        return self.reward / r if r else 0


class BaseSetup(abc.ABC):
    name: str = "base"

    def __init__(self, config: dict):
        self.config = config

    @abc.abstractmethod
    def should_enter(self, bar_series: pd.DataFrame, context: Dict[str, Any]) -> Tuple[Optional[TradeSignal], float]:
        ...

    @abc.abstractmethod
    def compute_stop(self, entry_price: float, context: Dict[str, Any]) -> float:
        ...

    @abc.abstractmethod
    def compute_target(self, entry_price: float, context: Dict[str, Any]) -> float:
        ...
