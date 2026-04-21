"""Trading strategies — focus on trend-following for TFEX futures.

A `Strategy` receives bars one at a time (`on_bar`) and returns `Signal`s.
The backtester and live bot both drive strategies the same way, so a strategy
written for backtest is automatically production-capable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional

from .data import Bar
from .indicators import atr, donchian, ema, macd, sma


class Side(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"
    FLAT = "FLAT"


@dataclass
class Signal:
    """Desired exposure after the current bar.

    `side` is the target position direction. `strength` is 0..1 and is used by
    the risk manager to scale size. `stop` and `target` are optional absolute
    prices.
    """

    side: Side
    strength: float = 1.0
    stop: Optional[float] = None
    target: Optional[float] = None
    reason: str = ""


class Strategy:
    """Subclass and override `on_bar` (and optionally `on_start`).

    Strategies maintain rolling price history via `self.history`. This keeps
    indicator code stateless and easy to reason about.
    """

    name: str = "strategy"

    def __init__(self, **params) -> None:
        self.params: Dict[str, object] = dict(params)
        self.history: List[Bar] = []
        self.position_side: Side = Side.FLAT

    # ---- lifecycle hooks ----
    def on_start(self) -> None:
        pass

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        raise NotImplementedError

    # ---- conveniences exposed to subclasses ----
    @property
    def closes(self) -> List[float]:
        return [b.close for b in self.history]

    @property
    def highs(self) -> List[float]:
        return [b.high for b in self.history]

    @property
    def lows(self) -> List[float]:
        return [b.low for b in self.history]

    def _ingest(self, bar: Bar) -> None:
        self.history.append(bar)


class MovingAverageCross(Strategy):
    """Classic fast/slow EMA crossover trend follower.

    Long when fast EMA > slow EMA, short when it's below. Optional ATR-based
    trailing stop computed by the risk manager (see `risk.py`).
    """

    name = "ma_cross"

    def __init__(self, fast: int = 20, slow: int = 50, allow_short: bool = True) -> None:
        super().__init__(fast=fast, slow=slow, allow_short=allow_short)
        if fast >= slow:
            raise ValueError("fast period must be less than slow period")

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        self._ingest(bar)
        closes = self.closes
        fast = self.params["fast"]
        slow = self.params["slow"]
        if len(closes) < slow + 1:
            return None
        fast_series = ema(closes, fast)
        slow_series = ema(closes, slow)
        f_now, f_prev = fast_series[-1], fast_series[-2]
        s_now, s_prev = slow_series[-1], slow_series[-2]
        if None in (f_now, f_prev, s_now, s_prev):
            return None
        crossed_up = f_prev <= s_prev and f_now > s_now
        crossed_dn = f_prev >= s_prev and f_now < s_now
        if crossed_up:
            return Signal(Side.LONG, reason=f"EMA{fast} crossed above EMA{slow}")
        if crossed_dn and self.params["allow_short"]:
            return Signal(Side.SHORT, reason=f"EMA{fast} crossed below EMA{slow}")
        if crossed_dn and not self.params["allow_short"]:
            return Signal(Side.FLAT, reason="exit long on bearish cross")
        return None


class DonchianBreakout(Strategy):
    """Turtle-style breakout: enter on N-day high/low, exit on opposite M-day.

    Works well on TFEX S50 and GF which exhibit sustained directional moves.
    """

    name = "donchian_breakout"

    def __init__(self, entry: int = 20, exit: int = 10, allow_short: bool = True) -> None:
        super().__init__(entry=entry, exit=exit, allow_short=allow_short)

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        self._ingest(bar)
        entry = self.params["entry"]
        exit_p = self.params["exit"]
        if len(self.history) < entry + 1:
            return None
        # Use bands computed up to the PREVIOUS bar to avoid look-ahead.
        hi_entry, lo_entry = donchian(self.highs[:-1], self.lows[:-1], entry)
        hi_exit, lo_exit = donchian(self.highs[:-1], self.lows[:-1], exit_p)
        upper_e, lower_e = hi_entry[-1], lo_entry[-1]
        upper_x, lower_x = hi_exit[-1], lo_exit[-1]
        if upper_e is None:
            return None
        price = bar.close
        if self.position_side in (Side.FLAT, Side.SHORT) and price > upper_e:
            return Signal(Side.LONG, stop=lower_x, reason=f"break above {entry}-day high")
        if self.position_side in (Side.FLAT, Side.LONG) and price < lower_e:
            if self.params["allow_short"]:
                return Signal(
                    Side.SHORT, stop=upper_x, reason=f"break below {entry}-day low"
                )
            return Signal(Side.FLAT, reason="exit long on downside break")
        # Channel exits
        if self.position_side == Side.LONG and lower_x is not None and price < lower_x:
            return Signal(Side.FLAT, reason=f"long exit at {exit_p}-day low")
        if self.position_side == Side.SHORT and upper_x is not None and price > upper_x:
            return Signal(Side.FLAT, reason=f"short exit at {exit_p}-day high")
        return None


class TripleScreen(Strategy):
    """Elder's Triple Screen adapted for daily TFEX bars.

    Screen 1: weekly-trend proxy via long EMA slope (trend filter).
    Screen 2: daily oscillator pullback (MACD histogram turning).
    Screen 3: breakout of prior bar's extreme (entry trigger).
    """

    name = "triple_screen"

    def __init__(
        self,
        trend_period: int = 50,
        macd_fast: int = 12,
        macd_slow: int = 26,
        macd_signal: int = 9,
    ) -> None:
        super().__init__(
            trend_period=trend_period,
            macd_fast=macd_fast,
            macd_slow=macd_slow,
            macd_signal=macd_signal,
        )

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        self._ingest(bar)
        closes = self.closes
        tp = self.params["trend_period"]
        if len(closes) < tp + 5:
            return None
        trend = sma(closes, tp)
        if trend[-1] is None or trend[-3] is None:
            return None
        slope_up = trend[-1] > trend[-3]
        slope_dn = trend[-1] < trend[-3]
        _, _, hist = macd(
            closes,
            self.params["macd_fast"],
            self.params["macd_slow"],
            self.params["macd_signal"],
        )
        if hist[-2] is None or hist[-1] is None:
            return None
        prev_bar = self.history[-2]
        if slope_up and hist[-2] < 0 and hist[-1] > hist[-2] and bar.high > prev_bar.high:
            return Signal(Side.LONG, reason="triple-screen long")
        if slope_dn and hist[-2] > 0 and hist[-1] < hist[-2] and bar.low < prev_bar.low:
            return Signal(Side.SHORT, reason="triple-screen short")
        return None


@dataclass
class CallableStrategy(Strategy):
    """Adapts a plain function into a Strategy. Used by the script loader."""

    func: Optional[object] = None
    ctx: Dict[str, object] = field(default_factory=dict)
    name: str = "custom_script"

    def __init__(self, func, **params) -> None:
        Strategy.__init__(self, **params)
        self.func = func
        self.ctx = {}
        self.name = getattr(func, "__name__", "custom_script")

    def on_bar(self, bar: Bar) -> Optional[Signal]:
        self._ingest(bar)
        return self.func(bar, self.history, self.ctx, self.params)
