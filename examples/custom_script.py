"""Example custom-script strategy.

Load with the CLI:

    python -m tfexbot backtest --data examples/sample_data.csv \
        --symbol S50 --script examples/custom_script.py

Or programmatically:

    from tfexbot import load_strategy_script
    strat = load_strategy_script("examples/custom_script.py", fast=8, slow=21)
"""

from tfexbot import Side, Signal
from tfexbot.indicators import ema, rsi


params = {"fast": 10, "slow": 30, "rsi_period": 14, "rsi_floor": 35, "rsi_ceil": 65}


def on_bar(bar, history, ctx, p):
    closes = [b.close for b in history]
    if len(closes) < max(p["slow"], p["rsi_period"]) + 2:
        return None

    fast = ema(closes, p["fast"])
    slow = ema(closes, p["slow"])
    r = rsi(closes, p["rsi_period"])

    if None in (fast[-1], fast[-2], slow[-1], slow[-2], r[-1]):
        return None

    crossed_up = fast[-2] <= slow[-2] and fast[-1] > slow[-1]
    crossed_dn = fast[-2] >= slow[-2] and fast[-1] < slow[-1]

    # Only take crosses that line up with RSI bias — filters most whipsaws.
    if crossed_up and r[-1] > p["rsi_floor"]:
        return Signal(Side.LONG, reason=f"EMA cross up; RSI={r[-1]:.1f}")
    if crossed_dn and r[-1] < p["rsi_ceil"]:
        return Signal(Side.SHORT, reason=f"EMA cross down; RSI={r[-1]:.1f}")
    return None
