"""Technical indicators implemented in pure Python.

All functions take a list of floats (or tuples for multi-series indicators)
and return a list of the same length, left-padded with `None` until the
indicator has enough data to compute a value.
"""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple


Number = Optional[float]


def sma(values: Sequence[float], period: int) -> List[Number]:
    if period <= 0:
        raise ValueError("period must be positive")
    out: List[Number] = [None] * len(values)
    if len(values) < period:
        return out
    window_sum = sum(values[:period])
    out[period - 1] = window_sum / period
    for i in range(period, len(values)):
        window_sum += values[i] - values[i - period]
        out[i] = window_sum / period
    return out


def ema(values: Sequence[float], period: int) -> List[Number]:
    if period <= 0:
        raise ValueError("period must be positive")
    out: List[Number] = [None] * len(values)
    if len(values) < period:
        return out
    k = 2.0 / (period + 1)
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    prev = seed
    for i in range(period, len(values)):
        prev = values[i] * k + prev * (1 - k)
        out[i] = prev
    return out


def rsi(values: Sequence[float], period: int = 14) -> List[Number]:
    """Wilder's RSI."""
    out: List[Number] = [None] * len(values)
    if len(values) <= period:
        return out
    gains = 0.0
    losses = 0.0
    for i in range(1, period + 1):
        delta = values[i] - values[i - 1]
        if delta >= 0:
            gains += delta
        else:
            losses -= delta
    avg_gain = gains / period
    avg_loss = losses / period
    out[period] = 100.0 if avg_loss == 0 else 100.0 - 100.0 / (1 + avg_gain / avg_loss)
    for i in range(period + 1, len(values)):
        delta = values[i] - values[i - 1]
        gain = max(delta, 0.0)
        loss = max(-delta, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        if avg_loss == 0:
            out[i] = 100.0
        else:
            rs = avg_gain / avg_loss
            out[i] = 100.0 - 100.0 / (1 + rs)
    return out


def atr(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    period: int = 14,
) -> List[Number]:
    """Wilder's Average True Range — the workhorse of risk sizing."""
    n = len(closes)
    if not (len(highs) == len(lows) == n):
        raise ValueError("highs, lows, closes must be equal length")
    out: List[Number] = [None] * n
    if n <= period:
        return out
    trs: List[float] = [highs[0] - lows[0]]
    for i in range(1, n):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
        trs.append(tr)
    seed = sum(trs[1 : period + 1]) / period
    out[period] = seed
    prev = seed
    for i in range(period + 1, n):
        prev = (prev * (period - 1) + trs[i]) / period
        out[i] = prev
    return out


def donchian(
    highs: Sequence[float], lows: Sequence[float], period: int = 20
) -> Tuple[List[Number], List[Number]]:
    """Donchian channel — returns (upper, lower) bands over `period` bars."""
    n = len(highs)
    upper: List[Number] = [None] * n
    lower: List[Number] = [None] * n
    for i in range(period - 1, n):
        window_h = highs[i - period + 1 : i + 1]
        window_l = lows[i - period + 1 : i + 1]
        upper[i] = max(window_h)
        lower[i] = min(window_l)
    return upper, lower


def macd(
    values: Sequence[float],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> Tuple[List[Number], List[Number], List[Number]]:
    """Return (macd_line, signal_line, histogram)."""
    fast_ema = ema(values, fast)
    slow_ema = ema(values, slow)
    line: List[Number] = [
        (f - s) if (f is not None and s is not None) else None
        for f, s in zip(fast_ema, slow_ema)
    ]
    # EMA of macd_line over the defined segment
    defined = [v for v in line if v is not None]
    sig_defined = ema(defined, signal)
    sig: List[Number] = [None] * len(values)
    offset = len(values) - len(defined)
    for i, v in enumerate(sig_defined):
        sig[offset + i] = v
    hist: List[Number] = [
        (m - s) if (m is not None and s is not None) else None
        for m, s in zip(line, sig)
    ]
    return line, sig, hist
