"""Run a full trend-following backtest on S50 sample bars.

    python examples/trend_following.py
"""

from pathlib import Path

from tfexbot import (
    Backtester,
    CSVFeed,
    DonchianBreakout,
    PaperBroker,
    VolatilityTargeted,
)
from tfexbot.risk import DrawdownGuard


def main() -> None:
    data = Path(__file__).parent / "sample_data.csv"
    feed = CSVFeed(data, symbol="S50")
    strategy = DonchianBreakout(entry=20, exit=10)
    broker = PaperBroker(
        starting_cash=1_000_000.0,
        contract_multiplier=200.0,  # S50 = 200 THB / pt
        commission_per_contract=85.0,
        slippage_points=0.1,
    )
    risk = VolatilityTargeted(target_daily_pct=0.01, atr_period=20, atr_stop_mult=2.0)
    bt = Backtester(
        strategy=strategy,
        feed=feed,
        broker=broker,
        risk=risk,
        drawdown_guard=DrawdownGuard(max_dd_pct=0.25),
        contract_multiplier=200.0,
    )
    result = bt.run()
    print(result.summary())


if __name__ == "__main__":
    main()
