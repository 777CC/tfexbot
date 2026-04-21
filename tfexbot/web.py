"""Web dashboard + admin panel for tfexbot.

Zero-dependency implementation using stdlib http.server. Exposes:

    GET  /                 -> HTML dashboard + admin panel
    GET  /api/status       -> bot state, equity, position, last signal, stats
    GET  /api/equity       -> equity curve points (downsampled)
    GET  /api/trades       -> recent trades
    GET  /api/signals      -> recent signal log
    GET  /api/config       -> current strategy + risk params
    POST /api/config       -> update strategy + risk (admin)
    POST /api/start        -> start the bot (admin)
    POST /api/stop         -> stop the bot (admin)
    POST /api/flatten      -> flatten all positions (admin)

Admin endpoints require header `X-Admin-Token: <token>` matching the token
passed to `WebServer(admin_token=...)`. If the token is empty all endpoints
are unauthenticated (dev mode).
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlparse

from .backtest import Trade
from .broker import Order, OrderSide, PaperBroker
from .data import Bar, CSVFeed, InMemoryFeed
from .risk import DrawdownGuard, FixedFractional, RiskManager, VolatilityTargeted
from .script import load_strategy_script
from .strategy import DonchianBreakout, MovingAverageCross, Side, Signal, Strategy, TripleScreen
from .templates import INDEX_HTML


log = logging.getLogger("tfexbot.web")


STRATEGY_REGISTRY: Dict[str, type] = {
    "ma_cross": MovingAverageCross,
    "donchian": DonchianBreakout,
    "triple_screen": TripleScreen,
}

RISK_REGISTRY: Dict[str, type] = {
    "fixed": FixedFractional,
    "vol_target": VolatilityTargeted,
}


@dataclass
class SignalRecord:
    timestamp: str
    side: str
    reason: str
    price: float


@dataclass
class TradeRecord:
    symbol: str
    side: str
    entry_time: str
    exit_time: Optional[str]
    entry_price: float
    exit_price: Optional[float]
    contracts: int
    pnl: float
    reason_open: str
    reason_close: str


class BotController:
    """Runs a strategy against a bar stream in a background thread.

    The controller owns the PaperBroker, the Strategy, and a bar iterator.
    It's the single source of truth for the dashboard — all web queries hit
    the locked state store here.
    """

    def __init__(
        self,
        bars: List[Bar],
        symbol: str,
        starting_cash: float = 1_000_000.0,
        contract_multiplier: float = 200.0,
        commission: float = 85.0,
        tick_interval: float = 0.25,
        strategy_name: str = "donchian",
        strategy_params: Optional[Dict[str, Any]] = None,
        risk_name: str = "vol_target",
        risk_params: Optional[Dict[str, Any]] = None,
        max_dd_pct: float = 0.3,
    ) -> None:
        self._bars = bars
        self.symbol = symbol
        self.starting_cash = starting_cash
        self.contract_multiplier = contract_multiplier
        self.commission = commission
        self.tick_interval = tick_interval
        self._lock = threading.RLock()
        self._thread: Optional[threading.Thread] = None
        self._stop_flag = threading.Event()
        self._running = False
        self._paused = False
        self._idx = 0
        self._custom_strategy: Optional[Strategy] = None
        self._custom_script: Optional[str] = None

        self.strategy_name = strategy_name
        self.strategy_params = dict(strategy_params or {})
        self.risk_name = risk_name
        self.risk_params = dict(risk_params or {})
        self.max_dd_pct = max_dd_pct

        self.broker = PaperBroker(
            starting_cash=starting_cash,
            contract_multiplier=contract_multiplier,
            commission_per_contract=commission,
        )
        self.strategy: Strategy = self._build_strategy()
        self.risk: RiskManager = self._build_risk()
        self.dd_guard = DrawdownGuard(max_dd_pct=self.max_dd_pct)

        self.equity_curve: List[Dict[str, Any]] = []
        self.trades: List[TradeRecord] = []
        self.signals: List[SignalRecord] = []
        self._open_trade: Optional[Trade] = None
        self.last_bar: Optional[Bar] = None
        self.halted = False

    # ---- builders ----
    def _build_strategy(self) -> Strategy:
        if self._custom_script:
            return load_strategy_script(self._custom_script, **self.strategy_params)
        cls = STRATEGY_REGISTRY.get(self.strategy_name)
        if cls is None:
            raise ValueError(f"unknown strategy '{self.strategy_name}'")
        return cls(**self.strategy_params)

    def _build_risk(self) -> RiskManager:
        cls = RISK_REGISTRY.get(self.risk_name)
        if cls is None:
            raise ValueError(f"unknown risk '{self.risk_name}'")
        return cls(**self.risk_params)

    # ---- admin ops ----
    def start(self) -> None:
        with self._lock:
            if self._running:
                return
            self._stop_flag.clear()
            self._running = True
            self._paused = False
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
            log.info("bot started")

    def stop(self) -> None:
        with self._lock:
            self._stop_flag.set()
            self._running = False
            log.info("bot stopped")

    def pause(self, flag: bool = True) -> None:
        with self._lock:
            self._paused = flag

    def reset(self) -> None:
        """Rewind to bar 0 and rebuild broker/strategy. Stops first if running."""
        self.stop()
        if self._thread:
            self._thread.join(timeout=2.0)
        with self._lock:
            self._idx = 0
            self.broker = PaperBroker(
                starting_cash=self.starting_cash,
                contract_multiplier=self.contract_multiplier,
                commission_per_contract=self.commission,
            )
            self.strategy = self._build_strategy()
            self.risk = self._build_risk()
            self.dd_guard = DrawdownGuard(max_dd_pct=self.max_dd_pct)
            self.equity_curve.clear()
            self.trades.clear()
            self.signals.clear()
            self._open_trade = None
            self.last_bar = None
            self.halted = False

    def update_config(
        self,
        strategy_name: Optional[str] = None,
        strategy_params: Optional[Dict[str, Any]] = None,
        risk_name: Optional[str] = None,
        risk_params: Optional[Dict[str, Any]] = None,
        custom_script: Optional[str] = None,
        max_dd_pct: Optional[float] = None,
        tick_interval: Optional[float] = None,
    ) -> None:
        with self._lock:
            if strategy_name is not None:
                self.strategy_name = strategy_name
            if strategy_params is not None:
                self.strategy_params = dict(strategy_params)
            if risk_name is not None:
                self.risk_name = risk_name
            if risk_params is not None:
                self.risk_params = dict(risk_params)
            if custom_script is not None:
                self._custom_script = custom_script or None
            if max_dd_pct is not None:
                self.max_dd_pct = max_dd_pct
            if tick_interval is not None:
                self.tick_interval = max(0.0, tick_interval)
        # Reset after unlocking so the background thread can exit.
        self.reset()

    def flatten(self) -> None:
        with self._lock:
            if self.last_bar is None:
                return
            pos = self.broker.position(self.symbol)
            if pos.quantity == 0:
                return
            side = OrderSide.SELL if pos.quantity > 0 else OrderSide.BUY
            self.broker.submit(
                Order(symbol=self.symbol, side=side, quantity=abs(pos.quantity)),
                ts=self.last_bar.timestamp,
            )
            self._close_open_trade(self.last_bar, "manual flatten")
            log.info("flattened position")

    # ---- main loop ----
    def _run(self) -> None:
        while not self._stop_flag.is_set():
            if self._paused:
                time.sleep(0.2)
                continue
            with self._lock:
                if self._idx >= len(self._bars):
                    self._running = False
                    break
                bar = self._bars[self._idx]
                self._idx += 1
                self._process_bar(bar)
            if self.tick_interval > 0:
                self._stop_flag.wait(self.tick_interval)

    def _process_bar(self, bar: Bar) -> None:
        self.last_bar = bar
        self.broker.mark(self.symbol, bar.close)
        equity = self.broker.equity()

        if self.dd_guard.update(equity) and not self.halted:
            self.halted = True
            pos = self.broker.position(self.symbol)
            if pos.quantity != 0:
                side = OrderSide.SELL if pos.quantity > 0 else OrderSide.BUY
                self.broker.submit(
                    Order(symbol=self.symbol, side=side, quantity=abs(pos.quantity)),
                    ts=bar.timestamp,
                )
                self._close_open_trade(bar, "drawdown halt")

        if not self.halted:
            signal = self.strategy.on_bar(bar)
            if signal is not None:
                self._record_signal(bar, signal)
                decision = self.risk.size(
                    signal, bar, self.strategy.history, equity, self.contract_multiplier
                )
                desired = decision.contracts
                if signal.side == Side.SHORT:
                    desired = -desired
                elif signal.side == Side.FLAT:
                    desired = 0
                self._apply_target(bar, desired, signal)

        pos = self.broker.position(self.symbol)
        self.equity_curve.append(
            {
                "ts": bar.timestamp.isoformat(),
                "equity": round(self.broker.equity(), 2),
                "position": pos.quantity,
                "price": bar.close,
            }
        )

    def _apply_target(self, bar: Bar, desired: int, signal: Signal) -> None:
        pos = self.broker.position(self.symbol)
        delta = desired - pos.quantity
        if delta == 0:
            return
        side = OrderSide.BUY if delta > 0 else OrderSide.SELL
        self.broker.submit(
            Order(symbol=self.symbol, side=side, quantity=abs(delta)),
            ts=bar.timestamp,
        )
        # Close previous trade record on side flip / exit.
        if self._open_trade and (
            desired == 0
            or (self._open_trade.side == Side.LONG and desired < 0)
            or (self._open_trade.side == Side.SHORT and desired > 0)
        ):
            self._close_open_trade(bar, signal.reason)
        if desired != 0 and self._open_trade is None:
            self._open_trade = Trade(
                symbol=self.symbol,
                side=signal.side,
                entry_time=bar.timestamp,
                entry_price=bar.close,
                contracts=abs(desired),
                reason_open=signal.reason,
            )
        self.strategy.position_side = signal.side

    def _close_open_trade(self, bar: Bar, reason: str) -> None:
        t = self._open_trade
        if t is None:
            return
        t.exit_time = bar.timestamp
        t.exit_price = bar.close
        t.pnl = (
            (bar.close - t.entry_price)
            * (1 if t.side == Side.LONG else -1)
            * t.contracts
            * self.contract_multiplier
        )
        t.reason_close = reason
        self.trades.append(
            TradeRecord(
                symbol=t.symbol,
                side=t.side.value,
                entry_time=t.entry_time.isoformat(),
                exit_time=t.exit_time.isoformat(),
                entry_price=t.entry_price,
                exit_price=t.exit_price,
                contracts=t.contracts,
                pnl=round(t.pnl, 2),
                reason_open=t.reason_open,
                reason_close=t.reason_close,
            )
        )
        self._open_trade = None

    def _record_signal(self, bar: Bar, sig: Signal) -> None:
        self.signals.append(
            SignalRecord(
                timestamp=bar.timestamp.isoformat(),
                side=sig.side.value,
                reason=sig.reason,
                price=bar.close,
            )
        )
        if len(self.signals) > 500:
            del self.signals[: len(self.signals) - 500]

    # ---- read-only views for the API ----
    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            pos = self.broker.position(self.symbol)
            last_sig = asdict(self.signals[-1]) if self.signals else None
            last_trade = asdict(self.trades[-1]) if self.trades else None
            equity = self.broker.equity()
            pnl = equity - self.starting_cash
            progress = self._idx / len(self._bars) if self._bars else 1.0
            return {
                "running": self._running,
                "paused": self._paused,
                "halted": self.halted,
                "symbol": self.symbol,
                "bars_processed": self._idx,
                "bars_total": len(self._bars),
                "progress": round(progress, 4),
                "equity": round(equity, 2),
                "starting_cash": self.starting_cash,
                "pnl": round(pnl, 2),
                "return_pct": round(pnl / self.starting_cash, 4) if self.starting_cash else 0,
                "position": {
                    "symbol": pos.symbol,
                    "quantity": pos.quantity,
                    "avg_price": round(pos.avg_price, 2),
                },
                "last_price": self.last_bar.close if self.last_bar else None,
                "last_bar_ts": self.last_bar.timestamp.isoformat() if self.last_bar else None,
                "trade_count": len(self.trades),
                "signal_count": len(self.signals),
                "last_signal": last_sig,
                "last_trade": last_trade,
                "config": self.config(),
            }

    def config(self) -> Dict[str, Any]:
        return {
            "strategy_name": self.strategy_name,
            "strategy_params": dict(self.strategy_params),
            "risk_name": self.risk_name,
            "risk_params": dict(self.risk_params),
            "custom_script": self._custom_script,
            "max_dd_pct": self.max_dd_pct,
            "tick_interval": self.tick_interval,
            "contract_multiplier": self.contract_multiplier,
            "starting_cash": self.starting_cash,
            "available_strategies": list(STRATEGY_REGISTRY),
            "available_risk": list(RISK_REGISTRY),
        }

    def equity_points(self, limit: int = 500) -> List[Dict[str, Any]]:
        with self._lock:
            n = len(self.equity_curve)
            if n <= limit:
                return list(self.equity_curve)
            step = max(1, n // limit)
            return self.equity_curve[::step]

    def recent_trades(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._lock:
            return [asdict(t) for t in self.trades[-limit:]]

    def recent_signals(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._lock:
            return [asdict(s) for s in self.signals[-limit:]]


class _Handler(BaseHTTPRequestHandler):
    server_version = "tfexbot/0.1"

    def log_message(self, fmt: str, *args: Any) -> None:  # silence default access log
        log.debug("%s - %s", self.address_string(), fmt % args)

    # injected by the server
    controller: BotController
    admin_token: str

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, body: str) -> None:
        data = body.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _require_admin(self) -> bool:
        if not self.admin_token:
            return True
        token = self.headers.get("X-Admin-Token", "")
        if token != self.admin_token:
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "admin token required"})
            return False
        return True

    def _read_json(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            return {}

    # ---- routing ----
    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/" or path == "/index.html":
            self._send_html(INDEX_HTML)
            return
        if path == "/api/status":
            self._send_json(HTTPStatus.OK, self.controller.snapshot())
            return
        if path == "/api/equity":
            self._send_json(HTTPStatus.OK, self.controller.equity_points())
            return
        if path == "/api/trades":
            self._send_json(HTTPStatus.OK, self.controller.recent_trades())
            return
        if path == "/api/signals":
            self._send_json(HTTPStatus.OK, self.controller.recent_signals())
            return
        if path == "/api/config":
            self._send_json(HTTPStatus.OK, self.controller.config())
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path in ("/api/start", "/api/stop", "/api/flatten", "/api/config", "/api/reset"):
            if not self._require_admin():
                return
        if path == "/api/start":
            self.controller.start()
            self._send_json(HTTPStatus.OK, {"ok": True, "running": True})
            return
        if path == "/api/stop":
            self.controller.stop()
            self._send_json(HTTPStatus.OK, {"ok": True, "running": False})
            return
        if path == "/api/reset":
            self.controller.reset()
            self._send_json(HTTPStatus.OK, {"ok": True})
            return
        if path == "/api/flatten":
            self.controller.flatten()
            self._send_json(HTTPStatus.OK, {"ok": True})
            return
        if path == "/api/config":
            body = self._read_json()
            try:
                self.controller.update_config(
                    strategy_name=body.get("strategy_name"),
                    strategy_params=body.get("strategy_params"),
                    risk_name=body.get("risk_name"),
                    risk_params=body.get("risk_params"),
                    custom_script=body.get("custom_script"),
                    max_dd_pct=body.get("max_dd_pct"),
                    tick_interval=body.get("tick_interval"),
                )
            except Exception as e:  # noqa: BLE001 - surface config errors to the UI
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
                return
            self._send_json(HTTPStatus.OK, {"ok": True, "config": self.controller.config()})
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})


class WebServer:
    """Thin wrapper around ThreadingHTTPServer wired to a controller."""

    def __init__(
        self,
        controller: BotController,
        host: str = "127.0.0.1",
        port: int = 8080,
        admin_token: str = "",
    ) -> None:
        self.controller = controller
        self.host = host
        self.port = port
        self.admin_token = admin_token
        handler_cls = type(
            "BoundHandler",
            (_Handler,),
            {"controller": controller, "admin_token": admin_token},
        )
        self._server = ThreadingHTTPServer((host, port), handler_cls)

    def serve_forever(self) -> None:
        log.info("dashboard listening on http://%s:%d", self.host, self.port)
        if not self.admin_token:
            log.warning("admin token is empty — admin endpoints are UNPROTECTED (dev mode)")
        self._server.serve_forever()

    def shutdown(self) -> None:
        self._server.shutdown()
        self._server.server_close()


def build_controller_from_csv(
    path: str,
    symbol: str = "S50",
    **kwargs: Any,
) -> BotController:
    bars = list(CSVFeed(path, symbol=symbol))
    return BotController(bars=bars, symbol=symbol, **kwargs)
