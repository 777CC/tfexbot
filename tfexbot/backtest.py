"""Event-driven backtester.

Feeds bars to the strategy, applies the risk manager, routes orders through
the PaperBroker, and computes performance stats. Next-bar-open fills are
approximated by filling at the same bar's close with optional slippage — to
avoid look-ahead, strategies should only act on signals returned *from* a bar,
not on future data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from math import sqrt
from typing import Callable, Dict, List, Optional

from .broker import Order, OrderSide, PaperBroker
from .data import Bar, DataFeed
from .risk import DrawdownGuard, FixedFractional, RiskManager
from .strategy import Side, Signal, Strategy


@dataclass
class EquityPoint:
    timestamp: datetime
    equity: float
    position: int
    price: float


@dataclass
class Trade:
    symbol: str
    side: Side
    entry_time: datetime
    entry_price: float
    exit_time: Optional[datetime] = None
    exit_price: Optional[float] = None
    contracts: int = 0
    pnl: float = 0.0
    reason_open: str = ""
    reason_close: str = ""


@dataclass
class BacktestResult:
    equity_curve: List[EquityPoint]
    trades: List[Trade]
    stats: Dict[str, float]

    def summary(self) -> str:
        s = self.stats
        lines = [
            f"Bars           : {int(s.get('bars', 0))}",
            f"Trades         : {int(s.get('trades', 0))}",
            f"Win rate       : {s.get('win_rate', 0):.2%}",
            f"Total P&L      : {s.get('total_pnl', 0):,.2f}",
            f"Return         : {s.get('return_pct', 0):.2%}",
            f"Max drawdown   : {s.get('max_dd', 0):.2%}",
            f"Sharpe (daily) : {s.get('sharpe', 0):.2f}",
            f"Profit factor  : {s.get('profit_factor', 0):.2f}",
            f"Avg trade P&L  : {s.get('avg_trade', 0):,.2f}",
        ]
        return "\n".join(lines)


class Backtester:
    def __init__(
        self,
        strategy: Strategy,
        feed: DataFeed,
        broker: Optional[PaperBroker] = None,
        risk: Optional[RiskManager] = None,
        drawdown_guard: Optional[DrawdownGuard] = None,
        contract_multiplier: float = 200.0,
        on_event: Optional[Callable[[str, Dict], None]] = None,
    ) -> None:
        self.strategy = strategy
        self.feed = feed
        self.broker = broker or PaperBroker(contract_multiplier=contract_multiplier)
        self.risk = risk or FixedFractional()
        self.dd_guard = drawdown_guard
        self.contract_multiplier = contract_multiplier
        self.on_event = on_event or (lambda *a, **kw: None)

    def _ensure_position(self, symbol: str, desired: int, bar: Bar, reason: str) -> None:
        pos = self.broker.position(symbol)
        delta = desired - pos.quantity
        if delta == 0:
            return
        side = OrderSide.BUY if delta > 0 else OrderSide.SELL
        order = Order(symbol=symbol, side=side, quantity=abs(delta))
        self.broker.submit(order, ts=bar.timestamp)
        self.on_event("fill", {"ts": bar.timestamp, "side": side.value, "qty": abs(delta), "reason": reason})

    def run(self) -> BacktestResult:
        self.strategy.on_start()
        symbol = self.feed.symbol
        equity_curve: List[EquityPoint] = []
        trades: List[Trade] = []
        open_trade: Optional[Trade] = None
        halted = False
        bar_count = 0

        for bar in self.feed:
            bar_count += 1
            self.broker.mark(symbol, bar.close)
            equity = self.broker.equity()

            if self.dd_guard and self.dd_guard.update(equity) and not halted:
                halted = True
                self.on_event("halt", {"ts": bar.timestamp, "equity": equity})
                # Flatten any open position on halt.
                self._ensure_position(symbol, 0, bar, "drawdown halt")
                if open_trade and open_trade.exit_time is None:
                    open_trade.exit_time = bar.timestamp
                    open_trade.exit_price = bar.close
                    open_trade.pnl = (
                        (bar.close - open_trade.entry_price)
                        * (1 if open_trade.side == Side.LONG else -1)
                        * open_trade.contracts
                        * self.contract_multiplier
                    )
                    open_trade.reason_close = "drawdown halt"
                    trades.append(open_trade)
                    open_trade = None

            signal = None if halted else self.strategy.on_bar(bar)

            if signal is not None:
                decision = self.risk.size(
                    signal, bar, self.strategy.history, equity, self.contract_multiplier
                )
                desired_contracts = decision.contracts
                if signal.side == Side.SHORT:
                    desired_contracts = -desired_contracts
                elif signal.side == Side.FLAT:
                    desired_contracts = 0

                pos_before = self.broker.position(symbol).quantity
                if desired_contracts != pos_before:
                    self._ensure_position(symbol, desired_contracts, bar, signal.reason)
                    # Close previous trade record on side change.
                    if open_trade and (
                        desired_contracts == 0
                        or (open_trade.side == Side.LONG and desired_contracts < 0)
                        or (open_trade.side == Side.SHORT and desired_contracts > 0)
                    ):
                        open_trade.exit_time = bar.timestamp
                        open_trade.exit_price = bar.close
                        open_trade.pnl = (
                            (bar.close - open_trade.entry_price)
                            * (1 if open_trade.side == Side.LONG else -1)
                            * open_trade.contracts
                            * self.contract_multiplier
                        )
                        open_trade.reason_close = signal.reason
                        trades.append(open_trade)
                        open_trade = None
                    # Open new trade record.
                    if desired_contracts != 0 and open_trade is None:
                        open_trade = Trade(
                            symbol=symbol,
                            side=signal.side,
                            entry_time=bar.timestamp,
                            entry_price=bar.close,
                            contracts=abs(desired_contracts),
                            reason_open=signal.reason,
                        )
                    self.strategy.position_side = signal.side

            pos = self.broker.position(symbol)
            equity_curve.append(
                EquityPoint(
                    timestamp=bar.timestamp,
                    equity=self.broker.equity(),
                    position=pos.quantity,
                    price=bar.close,
                )
            )

        # If still open at end, mark exit at final bar.
        if open_trade and open_trade.exit_time is None and equity_curve:
            last = equity_curve[-1]
            open_trade.exit_time = last.timestamp
            open_trade.exit_price = last.price
            open_trade.pnl = (
                (last.price - open_trade.entry_price)
                * (1 if open_trade.side == Side.LONG else -1)
                * open_trade.contracts
                * self.contract_multiplier
            )
            open_trade.reason_close = "end of data"
            trades.append(open_trade)

        stats = self._stats(equity_curve, trades)
        stats["bars"] = bar_count
        return BacktestResult(equity_curve=equity_curve, trades=trades, stats=stats)

    def _stats(self, curve: List[EquityPoint], trades: List[Trade]) -> Dict[str, float]:
        if not curve:
            return {}
        starting = self.broker.starting_cash
        ending = curve[-1].equity
        returns: List[float] = []
        for i in range(1, len(curve)):
            prev = curve[i - 1].equity
            if prev > 0:
                returns.append((curve[i].equity - prev) / prev)
        peak = starting
        max_dd = 0.0
        for p in curve:
            peak = max(peak, p.equity)
            if peak > 0:
                max_dd = max(max_dd, (peak - p.equity) / peak)
        # Sharpe (naive; assumes ~252 trading days/yr).
        sharpe = 0.0
        if returns:
            mean = sum(returns) / len(returns)
            var = sum((r - mean) ** 2 for r in returns) / max(1, len(returns) - 1)
            sd = sqrt(var)
            if sd > 0:
                sharpe = (mean / sd) * sqrt(252)
        wins = [t.pnl for t in trades if t.pnl > 0]
        losses = [t.pnl for t in trades if t.pnl < 0]
        pf = (sum(wins) / abs(sum(losses))) if losses else (float("inf") if wins else 0.0)
        return {
            "trades": float(len(trades)),
            "win_rate": (len(wins) / len(trades)) if trades else 0.0,
            "total_pnl": ending - starting,
            "return_pct": (ending / starting - 1) if starting > 0 else 0.0,
            "max_dd": max_dd,
            "sharpe": sharpe,
            "profit_factor": pf,
            "avg_trade": (sum(t.pnl for t in trades) / len(trades)) if trades else 0.0,
        }
