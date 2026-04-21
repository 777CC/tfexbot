"""Broker abstractions: paper broker for backtesting, live stub for real routing.

The live stub is intentionally minimal — plug in a real TFEX broker API
(Settrade Open API, etc.) by subclassing `Broker`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional


class OrderSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP = "STOP"


@dataclass
class Order:
    symbol: str
    side: OrderSide
    quantity: int
    type: OrderType = OrderType.MARKET
    price: Optional[float] = None
    stop: Optional[float] = None
    client_id: Optional[str] = None


@dataclass
class Fill:
    order: Order
    price: float
    quantity: int
    timestamp: datetime
    commission: float = 0.0


@dataclass
class Position:
    symbol: str
    quantity: int = 0  # signed: + long, - short
    avg_price: float = 0.0

    @property
    def is_flat(self) -> bool:
        return self.quantity == 0


class Broker:
    """Broker interface. Subclass to integrate with a real API."""

    def submit(self, order: Order) -> Fill:  # pragma: no cover - interface
        raise NotImplementedError

    def position(self, symbol: str) -> Position:  # pragma: no cover
        raise NotImplementedError

    def equity(self) -> float:  # pragma: no cover
        raise NotImplementedError


@dataclass
class PaperBroker(Broker):
    """In-memory broker that fills market orders at the given price.

    Realistic enough for strategy research on TFEX: supports commissions
    (broker fee + exchange fee + clearing fee + VAT) and contract multipliers.
    """

    starting_cash: float = 1_000_000.0
    commission_per_contract: float = 85.0  # approx round-trip in THB for S50
    contract_multiplier: float = 200.0  # S50 = 200 THB/pt; override per contract
    slippage_points: float = 0.0

    cash: float = field(init=False)
    positions: Dict[str, Position] = field(default_factory=dict)
    fills: List[Fill] = field(default_factory=list)
    mark_prices: Dict[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.cash = self.starting_cash

    def mark(self, symbol: str, price: float) -> None:
        self.mark_prices[symbol] = price

    def position(self, symbol: str) -> Position:
        return self.positions.setdefault(symbol, Position(symbol=symbol))

    def submit(self, order: Order, ts: Optional[datetime] = None) -> Fill:
        ref_price = self.mark_prices.get(order.symbol)
        if ref_price is None:
            raise RuntimeError(f"no mark price for {order.symbol}")
        slip = self.slippage_points if order.side == OrderSide.BUY else -self.slippage_points
        fill_price = ref_price + slip
        qty = order.quantity
        commission = self.commission_per_contract * qty

        pos = self.position(order.symbol)
        signed = qty if order.side == OrderSide.BUY else -qty
        # Realize PnL on reducing/closing trades.
        if pos.quantity != 0 and ((pos.quantity > 0) != (signed > 0)):
            closing = min(abs(signed), abs(pos.quantity))
            direction = 1 if pos.quantity > 0 else -1
            pnl = (fill_price - pos.avg_price) * direction * closing * self.contract_multiplier
            self.cash += pnl
            new_qty = pos.quantity + signed
            if (pos.quantity > 0 and new_qty < 0) or (pos.quantity < 0 and new_qty > 0):
                pos.avg_price = fill_price  # flipped through zero
            pos.quantity = new_qty
        else:
            new_qty = pos.quantity + signed
            if new_qty != 0:
                pos.avg_price = (
                    (pos.avg_price * pos.quantity + fill_price * signed) / new_qty
                    if pos.quantity != 0
                    else fill_price
                )
            pos.quantity = new_qty

        self.cash -= commission
        fill = Fill(order=order, price=fill_price, quantity=qty, timestamp=ts or datetime.now(), commission=commission)
        self.fills.append(fill)
        return fill

    def equity(self) -> float:
        unrealized = 0.0
        for pos in self.positions.values():
            mark = self.mark_prices.get(pos.symbol)
            if mark is None or pos.quantity == 0:
                continue
            unrealized += (mark - pos.avg_price) * pos.quantity * self.contract_multiplier
        return self.cash + unrealized


class LiveBrokerStub(Broker):
    """Placeholder for a real TFEX broker (e.g. Settrade Open API).

    Fill in `submit`, `position`, `equity` with HTTP calls to the vendor's
    API. Keep the interface identical to `PaperBroker` so strategies migrate
    from sim to production unchanged.
    """

    def __init__(self, api_key: str, api_secret: str, account_id: str) -> None:
        self.api_key = api_key
        self.api_secret = api_secret
        self.account_id = account_id

    def submit(self, order: Order) -> Fill:  # pragma: no cover
        raise NotImplementedError("wire in your TFEX broker API here")

    def position(self, symbol: str) -> Position:  # pragma: no cover
        raise NotImplementedError

    def equity(self) -> float:  # pragma: no cover
        raise NotImplementedError
