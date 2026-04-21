"""Risk management: position sizing, stop placement, drawdown caps.

Separating risk from signal generation is deliberate — swap risk modules
without touching strategy code.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Protocol

from .data import Bar
from .indicators import atr
from .strategy import Side, Signal


@dataclass
class SizingDecision:
    contracts: int
    stop: Optional[float]
    notes: str = ""


class RiskManager(Protocol):
    """Takes a signal + account state and returns how many contracts to hold."""

    def size(
        self,
        signal: Signal,
        bar: Bar,
        history: List[Bar],
        equity: float,
        contract_multiplier: float,
    ) -> SizingDecision: ...


@dataclass
class FixedFractional:
    """Risk a fixed fraction of equity per trade, stop sized in points.

    Example: equity 1,000,000 THB, risk_pct 0.01, stop distance 10 points on
    S50M (multiplier 200 THB/pt) -> risk budget 10,000 THB -> 10,000 / (10*200)
    = 5 contracts.
    """

    risk_pct: float = 0.01
    stop_points: float = 10.0
    max_contracts: int = 50

    def size(
        self,
        signal: Signal,
        bar: Bar,
        history: List[Bar],
        equity: float,
        contract_multiplier: float,
    ) -> SizingDecision:
        if signal.side == Side.FLAT:
            return SizingDecision(0, None, "flat")
        risk_budget = equity * self.risk_pct
        stop_dist = self.stop_points
        per_contract_risk = stop_dist * contract_multiplier
        if per_contract_risk <= 0:
            return SizingDecision(0, None, "invalid risk")
        contracts = int(risk_budget // per_contract_risk)
        contracts = max(1, min(contracts, self.max_contracts)) if contracts > 0 else 0
        stop = signal.stop
        if stop is None:
            stop = (
                bar.close - stop_dist if signal.side == Side.LONG else bar.close + stop_dist
            )
        return SizingDecision(contracts, stop, f"fixed-fractional {self.risk_pct:.2%}")


@dataclass
class VolatilityTargeted:
    """Scale position so expected daily P&L volatility ~ target_daily_pct.

    Uses N-day ATR as volatility proxy. Good default for TFEX index futures
    where regime shifts are meaningful.
    """

    target_daily_pct: float = 0.01
    atr_period: int = 20
    atr_stop_mult: float = 2.0
    max_contracts: int = 50

    def size(
        self,
        signal: Signal,
        bar: Bar,
        history: List[Bar],
        equity: float,
        contract_multiplier: float,
    ) -> SizingDecision:
        if signal.side == Side.FLAT:
            return SizingDecision(0, None, "flat")
        if len(history) <= self.atr_period:
            return SizingDecision(0, None, "warmup")
        atr_series = atr(
            [b.high for b in history],
            [b.low for b in history],
            [b.close for b in history],
            self.atr_period,
        )
        a = atr_series[-1]
        if a is None or a <= 0:
            return SizingDecision(0, None, "atr unavailable")
        daily_budget = equity * self.target_daily_pct
        contracts = int(daily_budget // (a * contract_multiplier))
        contracts = max(1, min(contracts, self.max_contracts)) if contracts > 0 else 0
        stop_dist = a * self.atr_stop_mult
        stop = signal.stop
        if stop is None:
            stop = (
                bar.close - stop_dist
                if signal.side == Side.LONG
                else bar.close + stop_dist
            )
        return SizingDecision(
            contracts, stop, f"vol-target {self.target_daily_pct:.2%} ATR={a:.2f}"
        )


@dataclass
class DrawdownGuard:
    """Halts trading when equity falls more than `max_dd_pct` below peak."""

    max_dd_pct: float = 0.2
    _peak: float = 0.0
    tripped: bool = False

    def update(self, equity: float) -> bool:
        if equity > self._peak:
            self._peak = equity
        if self._peak > 0:
            dd = (self._peak - equity) / self._peak
            if dd >= self.max_dd_pct:
                self.tripped = True
        return self.tripped
