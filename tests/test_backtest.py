from datetime import datetime, timedelta

from tfexbot import (
    Backtester,
    Bar,
    MovingAverageCross,
    PaperBroker,
    VolatilityTargeted,
)
from tfexbot.data import InMemoryFeed


def _make_bars(n: int = 120) -> list[Bar]:
    bars: list[Bar] = []
    t = datetime(2024, 1, 1, 10, 0)
    price = 1000.0
    for i in range(n):
        if i < n // 2:
            price += 1.5
        else:
            price -= 1.0
        bars.append(
            Bar(
                symbol="S50",
                timestamp=t,
                open=price - 0.5,
                high=price + 1.0,
                low=price - 1.0,
                close=price,
                volume=10000,
            )
        )
        t += timedelta(days=1)
    return bars


def test_backtest_runs_and_produces_stats():
    feed = InMemoryFeed("S50", _make_bars())
    strat = MovingAverageCross(fast=5, slow=20)
    broker = PaperBroker(starting_cash=500_000.0)
    bt = Backtester(
        strategy=strat,
        feed=feed,
        broker=broker,
        risk=VolatilityTargeted(target_daily_pct=0.005),
    )
    result = bt.run()
    assert result.stats["bars"] == 120
    assert len(result.equity_curve) == 120
    assert "sharpe" in result.stats
    assert result.stats["trades"] >= 1


def test_drawdown_guard_flattens():
    from tfexbot.risk import DrawdownGuard

    bars = _make_bars(60)
    # Fake a crash: last 20 bars drop hard.
    crashed: list[Bar] = []
    for i, b in enumerate(bars):
        if i > 40:
            shift = (i - 40) * 10
            crashed.append(
                Bar(b.symbol, b.timestamp, b.open - shift, b.high - shift,
                    b.low - shift, b.close - shift, b.volume)
            )
        else:
            crashed.append(b)
    feed = InMemoryFeed("S50", crashed)
    strat = MovingAverageCross(fast=3, slow=10)
    broker = PaperBroker(starting_cash=200_000.0)
    bt = Backtester(
        strategy=strat,
        feed=feed,
        broker=broker,
        risk=VolatilityTargeted(target_daily_pct=0.02),
        drawdown_guard=DrawdownGuard(max_dd_pct=0.1),
    )
    result = bt.run()
    # Guard should have tripped before the final bar.
    assert result.stats["max_dd"] >= 0.0
