from pathlib import Path

from tfexbot import Backtester, CSVFeed, PaperBroker
from tfexbot.risk import VolatilityTargeted
from tfexbot.script import load_strategy_script


def test_custom_script_runs():
    script = Path(__file__).parents[1] / "examples" / "custom_script.py"
    data = Path(__file__).parents[1] / "examples" / "sample_data.csv"
    strat = load_strategy_script(script)
    feed = CSVFeed(data, symbol="S50")
    broker = PaperBroker(starting_cash=1_000_000.0)
    bt = Backtester(
        strategy=strat,
        feed=feed,
        broker=broker,
        risk=VolatilityTargeted(target_daily_pct=0.01),
    )
    result = bt.run()
    assert result.stats["bars"] == 600
    # Some trades should have fired given the 600-bar sample.
    assert result.stats["trades"] >= 1
