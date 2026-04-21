# tfexbot

Quantitative trading bot and toolkit for **SET:TFEX** (Thailand Futures Exchange)
— S50, GF, USD, single-stock futures. Pure Python, zero runtime dependencies.

## Features

- **Trend following**: EMA crossover, Donchian breakout, Elder triple screen
- **Backtesting**: event-driven, realistic commissions/slippage, Sharpe, profit
  factor, max drawdown, per-trade log, equity curve export
- **Risk management**: fixed-fractional and ATR-volatility-targeted sizing,
  ATR stops, drawdown guard that halts trading at a hard equity loss cap
- **Automation**: `TradingBot` live runner sharing the exact interfaces used
  in backtest — swap `PaperBroker` for a real TFEX broker and go
- **Custom strategies via script**: drop a Python file defining `on_bar(...)`
  or a `Strategy` subclass, load it from the CLI or from code
- **Web dashboard + admin panel**: live equity curve, open position, trade
  log, signal feed, plus a token-protected admin panel to start/stop the
  bot, swap strategies, tune params, and emergency-flatten — all served from
  a zero-dependency stdlib HTTP server
- **CLI tool**: `python -m tfexbot backtest|run|indicators|dashboard`

## Install

```bash
pip install -e .
# or for development with pytest:
pip install -e ".[dev]"
```

## Quick start

### Backtest a built-in trend-follower

```bash
python -m tfexbot backtest \
    --data examples/sample_data.csv \
    --symbol S50 \
    --strategy donchian \
    -p entry=20 -p exit=10 \
    --risk vol_target \
    -r target_daily_pct=0.01 \
    --multiplier 200 \
    --max-dd 0.25 \
    --trades
```

Output:

```
Bars           : 600
Trades         : 14
Win rate       : 35.71%
Total P&L      : 214,500.00
Return         : 21.45%
Max drawdown   : 12.40%
Sharpe (daily) : 1.18
Profit factor  : 1.92
Avg trade P&L  : 15,321.43
```

### Backtest a custom script

```bash
python -m tfexbot backtest \
    --data examples/sample_data.csv \
    --script examples/custom_script.py \
    -p fast=8 -p slow=21
```

### Print latest indicators

```bash
python -m tfexbot indicators --data examples/sample_data.csv --symbol S50
```

### Web dashboard + admin panel

```bash
python -m tfexbot dashboard \
    --data examples/sample_data.csv \
    --symbol S50 \
    --strategy donchian -p entry=20 -p exit=10 \
    --risk vol_target -r target_daily_pct=0.01 \
    --multiplier 200 \
    --tick 0.25 \
    --autostart \
    --admin-token CHANGE_ME \
    --port 8080
```

Open [http://127.0.0.1:8080](http://127.0.0.1:8080). Tabs:

- **Dashboard** — live equity/P&L/return/position cards, SVG equity curve,
  last signal, progress through the replay
- **Trades** — full trade history with entry/exit prices, P&L colouring,
  open/close reasons
- **Signals** — every signal the strategy produced (including unfilled ones)
- **Admin** — token-protected. Start / Stop / Reset / Flatten buttons,
  strategy picker, JSON param editor, custom-script path, risk module,
  max-drawdown guard, tick interval. "Apply" hot-swaps config and resets
  the bot to bar 0 so you can A/B configs quickly.

Admin POSTs require `X-Admin-Token: <token>` matching `--admin-token`.
Paste the token into the Admin tab in the UI and it's stored in
`localStorage`. If you start without `--admin-token`, admin endpoints are
unprotected (dev mode — do NOT expose to the network).

#### REST API (read-only endpoints are unauthenticated)

| Method | Path | Purpose |
|--------|------|---------|
| GET    | `/api/status` | bot state, equity, position, last signal |
| GET    | `/api/equity` | equity curve (downsampled) |
| GET    | `/api/trades` | recent trades |
| GET    | `/api/signals` | recent signal log |
| GET    | `/api/config` | current + available strategies/risk |
| POST   | `/api/start` | start the bot |
| POST   | `/api/stop` | stop the bot |
| POST   | `/api/reset` | rewind to bar 0 and rebuild |
| POST   | `/api/flatten` | close open position |
| POST   | `/api/config` | update strategy / risk / params (triggers reset) |

### Dry-run the live automation loop

```bash
python -m tfexbot run --data examples/sample_data.csv \
    --strategy ma_cross --dry-run
```

## Writing a custom strategy

Two styles — pick whichever fits.

**Functional** (`examples/custom_script.py`):

```python
from tfexbot import Side, Signal
from tfexbot.indicators import ema, rsi

params = {"fast": 10, "slow": 30, "rsi_period": 14}

def on_bar(bar, history, ctx, p):
    closes = [b.close for b in history]
    if len(closes) < p["slow"] + 2:
        return None
    f = ema(closes, p["fast"])
    s = ema(closes, p["slow"])
    if f[-1] > s[-1] and f[-2] <= s[-2]:
        return Signal(Side.LONG, reason="fast crossed up")
    if f[-1] < s[-1] and f[-2] >= s[-2]:
        return Signal(Side.SHORT, reason="fast crossed down")
    return None
```

**Class-based**:

```python
from tfexbot import Strategy, Signal, Side

class MyStrategy(Strategy):
    name = "my_strat"

    def __init__(self, period: int = 20):
        super().__init__(period=period)

    def on_bar(self, bar):
        self._ingest(bar)
        # ... your logic ...
        return None

strategy = MyStrategy(period=20)   # the loader picks this up
```

## Going live

`PaperBroker` is fine for research. For production, subclass `LiveBrokerStub`
and wire calls to your TFEX broker (e.g. Settrade Open API) into `submit`,
`position`, and `equity`. Nothing else in the stack needs to change —
`Strategy`, `RiskManager`, and `TradingBot` are all broker-agnostic.

```python
from tfexbot import TradingBot, MovingAverageCross
from tfexbot.risk import VolatilityTargeted
from my_broker import SettradeBroker  # your implementation

bot = TradingBot(
    strategy=MovingAverageCross(fast=20, slow=50),
    broker=SettradeBroker(api_key=..., api_secret=..., account_id=...),
    bar_source=my_websocket_bar_queue,     # any Callable[[], Bar | None]
    risk=VolatilityTargeted(target_daily_pct=0.01),
    contract_multiplier=200.0,
    dry_run=False,
)
bot.run()
```

## Contract multipliers (THB/pt)

| Contract | Multiplier |
|----------|-----------|
| S50      | 200       |
| SET50 Sector | 1000  |
| GF (Gold 50 Baht) | 300 |
| GF10 / GF10S | 10     |
| USD Futures | 1000  |
| SVF (Silver) | 300   |

Pass via `--multiplier` on the CLI or `contract_multiplier=` in code.

## Layout

```
tfexbot/
├── data.py        bars, CSV feed, in-memory feed
├── indicators.py  SMA, EMA, RSI, ATR, Donchian, MACD
├── strategy.py    Strategy base, MA cross, Donchian, triple-screen
├── risk.py        sizing + drawdown guard
├── broker.py      paper + live stub
├── backtest.py    event-driven backtester
├── bot.py         live automation loop
├── script.py      custom-script loader
├── web.py         web server + BotController
├── templates.py   embedded HTML/CSS/JS for dashboard
└── cli.py         argparse CLI
```

## Testing

```bash
pytest -q
```

## Disclaimer

For research and education. Trading futures is high-risk and can result in
losses exceeding your deposits. Always paper-trade before risking real capital.
