"""Live / paper automation runner.

The `TradingBot` reuses exactly the same Strategy + RiskManager + Broker
interfaces as the backtester. Point it at a streaming source (polling a REST
endpoint, a websocket, or a queue) and it will generate signals and route
orders in real time.

TFEX trading sessions (Asia/Bangkok):
    Pre-open      09:15 - 09:45
    Morning       09:45 - 12:30
    Afternoon     14:15 - 16:55
    Night session 18:50 - 03:00 (next day) for some contracts
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, time as dtime
from typing import Callable, List, Optional

from .broker import Broker, Order, OrderSide, PaperBroker
from .data import Bar
from .risk import DrawdownGuard, FixedFractional, RiskManager
from .strategy import Side, Signal, Strategy


log = logging.getLogger("tfexbot")


TradingSession = tuple[dtime, dtime]
DEFAULT_SESSIONS: List[TradingSession] = [
    (dtime(9, 45), dtime(12, 30)),
    (dtime(14, 15), dtime(16, 55)),
    (dtime(18, 50), dtime(23, 59)),
]


def in_session(now: datetime, sessions: List[TradingSession] = DEFAULT_SESSIONS) -> bool:
    t = now.time()
    for start, end in sessions:
        if start <= t <= end:
            return True
    return False


@dataclass
class TradingBot:
    """Runs a strategy against a live (or paper) broker.

    `bar_source` is any callable returning the next `Bar` or `None` when
    there is no new data (e.g. polling). The bot sleeps `poll_interval`
    seconds between empty polls.
    """

    strategy: Strategy
    broker: Broker
    bar_source: Callable[[], Optional[Bar]]
    risk: RiskManager = field(default_factory=FixedFractional)
    contract_multiplier: float = 200.0
    poll_interval: float = 5.0
    sessions: List[TradingSession] = field(default_factory=lambda: list(DEFAULT_SESSIONS))
    drawdown_guard: Optional[DrawdownGuard] = None
    dry_run: bool = False
    on_event: Callable[[str, dict], None] = field(default=lambda *a, **k: None)
    _running: bool = False

    def stop(self) -> None:
        self._running = False

    def run(self, max_iterations: Optional[int] = None) -> None:
        self.strategy.on_start()
        self._running = True
        iterations = 0
        while self._running:
            if max_iterations is not None and iterations >= max_iterations:
                return
            iterations += 1
            bar = self.bar_source()
            if bar is None:
                time.sleep(self.poll_interval)
                continue

            if not in_session(bar.timestamp, self.sessions):
                log.debug("bar at %s outside session — skipping signal generation", bar.timestamp)

            if isinstance(self.broker, PaperBroker):
                self.broker.mark(bar.symbol, bar.close)

            equity = self.broker.equity()
            if self.drawdown_guard and self.drawdown_guard.update(equity):
                log.warning("drawdown guard tripped — flattening and stopping")
                self._flatten(bar)
                self.on_event("halt", {"ts": bar.timestamp, "equity": equity})
                self._running = False
                return

            signal = self.strategy.on_bar(bar)
            if signal is None or not in_session(bar.timestamp, self.sessions):
                continue

            decision = self.risk.size(
                signal, bar, self.strategy.history, equity, self.contract_multiplier
            )
            desired = decision.contracts
            if signal.side == Side.SHORT:
                desired = -desired
            elif signal.side == Side.FLAT:
                desired = 0
            self._apply_target(bar, desired, signal)

    def _apply_target(self, bar: Bar, desired: int, signal: Signal) -> None:
        pos = self.broker.position(bar.symbol)
        delta = desired - pos.quantity
        if delta == 0:
            return
        side = OrderSide.BUY if delta > 0 else OrderSide.SELL
        order = Order(symbol=bar.symbol, side=side, quantity=abs(delta))
        log.info(
            "signal=%s side=%s qty=%s dry_run=%s reason=%s",
            signal.side.value,
            side.value,
            abs(delta),
            self.dry_run,
            signal.reason,
        )
        self.on_event(
            "signal",
            {
                "ts": bar.timestamp,
                "symbol": bar.symbol,
                "side": side.value,
                "qty": abs(delta),
                "reason": signal.reason,
            },
        )
        if self.dry_run:
            return
        self.broker.submit(order)
        self.strategy.position_side = signal.side

    def _flatten(self, bar: Bar) -> None:
        pos = self.broker.position(bar.symbol)
        if pos.quantity == 0:
            return
        side = OrderSide.SELL if pos.quantity > 0 else OrderSide.BUY
        self.broker.submit(Order(symbol=bar.symbol, side=side, quantity=abs(pos.quantity)))
