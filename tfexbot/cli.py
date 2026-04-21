"""Command-line tool for tfexbot.

Usage:
    python -m tfexbot backtest --data path.csv --symbol S50 --strategy ma_cross
    python -m tfexbot backtest --data path.csv --symbol S50 --script my_strat.py
    python -m tfexbot run --script my_strat.py --symbol S50 --dry-run
    python -m tfexbot indicators --data path.csv --symbol S50
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional

from .backtest import Backtester
from .broker import PaperBroker
from .data import CSVFeed
from .risk import DrawdownGuard, FixedFractional, VolatilityTargeted
from .script import load_strategy_script
from .strategy import DonchianBreakout, MovingAverageCross, Strategy, TripleScreen


BUILTIN_STRATEGIES = {
    "ma_cross": MovingAverageCross,
    "donchian": DonchianBreakout,
    "triple_screen": TripleScreen,
}

BUILTIN_RISK = {
    "fixed": FixedFractional,
    "vol_target": VolatilityTargeted,
}


def _parse_kv(args: list[str]) -> dict:
    out: dict = {}
    for a in args:
        if "=" not in a:
            continue
        k, v = a.split("=", 1)
        try:
            out[k] = json.loads(v)
        except json.JSONDecodeError:
            out[k] = v
    return out


def _build_strategy(args: argparse.Namespace) -> Strategy:
    params = _parse_kv(args.param or [])
    if args.script:
        return load_strategy_script(args.script, **params)
    cls = BUILTIN_STRATEGIES.get(args.strategy)
    if cls is None:
        raise SystemExit(f"unknown strategy '{args.strategy}'. "
                         f"Options: {', '.join(BUILTIN_STRATEGIES)}")
    return cls(**params)


def _build_risk(args: argparse.Namespace):
    params = _parse_kv(args.risk_param or [])
    cls = BUILTIN_RISK.get(args.risk)
    if cls is None:
        raise SystemExit(f"unknown risk '{args.risk}'. Options: {', '.join(BUILTIN_RISK)}")
    return cls(**params)


def cmd_backtest(args: argparse.Namespace) -> int:
    feed = CSVFeed(args.data, symbol=args.symbol)
    strat = _build_strategy(args)
    broker = PaperBroker(
        starting_cash=args.cash,
        contract_multiplier=args.multiplier,
        commission_per_contract=args.commission,
        slippage_points=args.slippage,
    )
    risk = _build_risk(args)
    guard = DrawdownGuard(max_dd_pct=args.max_dd) if args.max_dd > 0 else None
    bt = Backtester(
        strategy=strat,
        feed=feed,
        broker=broker,
        risk=risk,
        drawdown_guard=guard,
        contract_multiplier=args.multiplier,
    )
    result = bt.run()
    print(result.summary())
    if args.trades:
        print("\nTrades:")
        for t in result.trades:
            print(
                f"  {t.entry_time} {t.side.value:5} x{t.contracts:3} "
                f"@ {t.entry_price:.2f} -> {t.exit_time} @ "
                f"{(t.exit_price or 0):.2f}  P&L={t.pnl:,.2f}  ({t.reason_open})"
            )
    if args.equity_csv:
        with open(args.equity_csv, "w") as fh:
            fh.write("timestamp,equity,position,price\n")
            for p in result.equity_curve:
                fh.write(f"{p.timestamp.isoformat()},{p.equity},{p.position},{p.price}\n")
        print(f"\nEquity curve written to {args.equity_csv}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    from .bot import TradingBot
    from .data import Bar
    from datetime import datetime

    strat = _build_strategy(args)
    broker = PaperBroker(
        starting_cash=args.cash,
        contract_multiplier=args.multiplier,
        commission_per_contract=args.commission,
    )
    risk = _build_risk(args)

    # Demo source: read CSV row-by-row as if it were live data.
    if args.data:
        feed = list(CSVFeed(args.data, symbol=args.symbol))
        idx = {"i": 0}

        def src() -> Optional[Bar]:
            if idx["i"] >= len(feed):
                return None
            b = feed[idx["i"]]
            idx["i"] += 1
            return b

        source = src
    else:
        raise SystemExit("--data is required for the CLI `run` demo. "
                         "Subclass TradingBot with a live source for production.")

    bot = TradingBot(
        strategy=strat,
        broker=broker,
        bar_source=source,
        risk=risk,
        contract_multiplier=args.multiplier,
        poll_interval=0.0,
        dry_run=args.dry_run,
        sessions=[],  # disable session gating for the demo
    )
    # Keep running until source is exhausted.
    bot.run(max_iterations=len(feed) + 5 if args.data else None)
    print(f"final equity: {broker.equity():,.2f}")
    return 0


def cmd_dashboard(args: argparse.Namespace) -> int:
    from .web import BotController, WebServer, build_controller_from_csv

    params = _parse_kv(args.param or [])
    risk_params = _parse_kv(args.risk_param or [])

    ctrl = build_controller_from_csv(
        args.data,
        symbol=args.symbol,
        starting_cash=args.cash,
        contract_multiplier=args.multiplier,
        commission=args.commission,
        tick_interval=args.tick,
        strategy_name=args.strategy,
        strategy_params=params,
        risk_name=args.risk,
        risk_params=risk_params,
        max_dd_pct=args.max_dd,
    )
    if args.script:
        ctrl.update_config(custom_script=args.script, strategy_params=params)
    if args.autostart:
        ctrl.start()

    server = WebServer(
        controller=ctrl,
        host=args.host,
        port=args.port,
        admin_token=args.admin_token or "",
    )
    print(f"tfexbot dashboard -> http://{args.host}:{args.port}")
    if not args.admin_token:
        print("WARNING: --admin-token not set; admin endpoints are unprotected")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nshutting down...")
        ctrl.stop()
        server.shutdown()
    return 0


def cmd_indicators(args: argparse.Namespace) -> int:
    from .indicators import atr, ema, rsi, sma

    feed = CSVFeed(args.data, symbol=args.symbol)
    bars = list(feed)
    closes = [b.close for b in bars]
    highs = [b.high for b in bars]
    lows = [b.low for b in bars]
    out = {
        "last_close": closes[-1] if closes else None,
        "sma20": sma(closes, 20)[-1] if closes else None,
        "ema50": ema(closes, 50)[-1] if closes else None,
        "rsi14": rsi(closes, 14)[-1] if closes else None,
        "atr14": atr(highs, lows, closes, 14)[-1] if closes else None,
    }
    print(json.dumps(out, indent=2, default=str))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser("tfexbot", description="TFEX quantitative trading toolkit")
    sub = p.add_subparsers(dest="cmd", required=True)

    common_strategy = argparse.ArgumentParser(add_help=False)
    common_strategy.add_argument("--strategy", default="ma_cross",
                                 choices=list(BUILTIN_STRATEGIES))
    common_strategy.add_argument("--script", help="path to a custom strategy .py")
    common_strategy.add_argument("--param", "-p", action="append",
                                 help="strategy param, e.g. -p fast=10")
    common_strategy.add_argument("--risk", default="vol_target",
                                 choices=list(BUILTIN_RISK))
    common_strategy.add_argument("--risk-param", "-r", action="append")
    common_strategy.add_argument("--symbol", default="S50")
    common_strategy.add_argument("--cash", type=float, default=1_000_000.0)
    common_strategy.add_argument("--multiplier", type=float, default=200.0,
                                 help="THB per point (S50=200, GF10=10, USD=1000)")
    common_strategy.add_argument("--commission", type=float, default=85.0)

    bt = sub.add_parser("backtest", parents=[common_strategy],
                        help="run an offline backtest")
    bt.add_argument("--data", required=True)
    bt.add_argument("--slippage", type=float, default=0.0)
    bt.add_argument("--max-dd", type=float, default=0.3,
                    help="drawdown cap; 0 to disable")
    bt.add_argument("--trades", action="store_true",
                    help="print each trade")
    bt.add_argument("--equity-csv", help="write equity curve to CSV")
    bt.set_defaults(func=cmd_backtest)

    run = sub.add_parser("run", parents=[common_strategy],
                         help="run the live automation loop (demo via CSV)")
    run.add_argument("--data", help="CSV to replay as a 'live' feed")
    run.add_argument("--dry-run", action="store_true")
    run.set_defaults(func=cmd_run)

    ind = sub.add_parser("indicators", help="print latest indicator snapshot")
    ind.add_argument("--data", required=True)
    ind.add_argument("--symbol", default="S50")
    ind.set_defaults(func=cmd_indicators)

    dash = sub.add_parser(
        "dashboard",
        parents=[common_strategy],
        help="serve the web dashboard + admin panel",
    )
    dash.add_argument("--data", required=True, help="CSV bars replayed as a live stream")
    dash.add_argument("--host", default="127.0.0.1")
    dash.add_argument("--port", type=int, default=8080)
    dash.add_argument("--admin-token", default="",
                      help="bearer token required for admin POSTs")
    dash.add_argument("--tick", type=float, default=0.25,
                      help="seconds between bars in the replay")
    dash.add_argument("--max-dd", type=float, default=0.3)
    dash.add_argument("--autostart", action="store_true",
                      help="start the bot immediately on boot")
    dash.set_defaults(func=cmd_dashboard)
    return p


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
