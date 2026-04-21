"""TFEX quantitative trading bot and toolkit.

A lightweight framework for SET:TFEX futures (S50, GF, USD, etc.) that covers:
    - Technical indicators
    - Trend-following strategies
    - Event-driven backtesting
    - Risk management (position sizing, stops, drawdown caps)
    - Live / paper automation runner
    - Custom strategies via user scripts
"""

from .data import Bar, CSVFeed, DataFeed
from .indicators import atr, donchian, ema, macd, rsi, sma
from .strategy import (
    DonchianBreakout,
    MovingAverageCross,
    Side,
    Signal,
    Strategy,
    TripleScreen,
)
from .risk import FixedFractional, RiskManager, VolatilityTargeted
from .backtest import BacktestResult, Backtester
from .broker import Broker, LiveBrokerStub, Order, PaperBroker, Position
from .bot import TradingBot
from .script import load_strategy_script
from .web import BotController, WebServer, build_controller_from_csv

__all__ = [
    "Bar",
    "CSVFeed",
    "DataFeed",
    "atr",
    "donchian",
    "ema",
    "macd",
    "rsi",
    "sma",
    "DonchianBreakout",
    "MovingAverageCross",
    "Side",
    "Signal",
    "Strategy",
    "TripleScreen",
    "FixedFractional",
    "RiskManager",
    "VolatilityTargeted",
    "BacktestResult",
    "Backtester",
    "Broker",
    "LiveBrokerStub",
    "Order",
    "PaperBroker",
    "Position",
    "TradingBot",
    "load_strategy_script",
    "BotController",
    "WebServer",
    "build_controller_from_csv",
]

__version__ = "0.1.0"
