from datetime import datetime

from tfexbot import Bar
from tfexbot.risk import DrawdownGuard, FixedFractional, VolatilityTargeted
from tfexbot.strategy import Side, Signal


def _bar(price: float = 1000.0) -> Bar:
    return Bar("S50", datetime(2024, 1, 1), price, price + 5, price - 5, price, 100.0)


def test_fixed_fractional_sizes_correctly():
    risk = FixedFractional(risk_pct=0.01, stop_points=10.0, max_contracts=20)
    sig = Signal(Side.LONG)
    d = risk.size(sig, _bar(), [], equity=1_000_000, contract_multiplier=200)
    # risk budget 10,000 THB; per-contract risk 2,000 THB -> 5 contracts.
    assert d.contracts == 5
    assert d.stop == 990.0


def test_flat_signal_returns_zero():
    risk = FixedFractional()
    d = risk.size(Signal(Side.FLAT), _bar(), [], equity=100_000, contract_multiplier=200)
    assert d.contracts == 0


def test_vol_targeted_warms_up():
    risk = VolatilityTargeted(atr_period=14)
    d = risk.size(Signal(Side.LONG), _bar(), [_bar()] * 5, 500_000, 200)
    assert d.contracts == 0


def test_drawdown_guard_trips():
    g = DrawdownGuard(max_dd_pct=0.1)
    assert not g.update(100_000)
    assert not g.update(105_000)
    assert g.update(92_000)
    assert g.tripped
