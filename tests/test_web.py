import json
import threading
import time
import urllib.request
from pathlib import Path

from tfexbot.web import WebServer, build_controller_from_csv


SAMPLE = Path(__file__).parents[1] / "examples" / "sample_data.csv"


def _start_server(admin_token: str = "") -> tuple[WebServer, threading.Thread, int]:
    ctrl = build_controller_from_csv(
        str(SAMPLE),
        symbol="S50",
        starting_cash=500_000.0,
        contract_multiplier=200.0,
        tick_interval=0.0,  # rip through bars as fast as possible
        strategy_name="donchian",
        strategy_params={"entry": 20, "exit": 10},
        risk_name="vol_target",
        risk_params={"target_daily_pct": 0.01},
    )
    server = WebServer(controller=ctrl, host="127.0.0.1", port=0, admin_token=admin_token)
    port = server._server.server_address[1]
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    return server, th, port


def _get(port: int, path: str, token: str = "") -> tuple[int, dict]:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}")
    if token:
        req.add_header("X-Admin-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=2) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


def _post(port: int, path: str, body: dict | None = None, token: str = "") -> tuple[int, dict]:
    data = json.dumps(body).encode() if body else b""
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method="POST")
    if data:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("X-Admin-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=2) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


def test_status_endpoint_reports_state():
    server, _, port = _start_server()
    try:
        status, data = _get(port, "/api/status")
        assert status == 200
        assert data["symbol"] == "S50"
        assert data["bars_total"] > 0
        assert not data["running"]
        assert data["config"]["strategy_name"] == "donchian"
    finally:
        server.shutdown()


def test_admin_token_enforced():
    server, _, port = _start_server(admin_token="secret")
    try:
        # GETs still work unauthenticated.
        assert _get(port, "/api/status")[0] == 200
        # POST without token rejected.
        assert _post(port, "/api/start")[0] == 401
        # POST with token accepted.
        assert _post(port, "/api/start", token="secret")[0] == 200
        time.sleep(0.5)
        assert _post(port, "/api/stop", token="secret")[0] == 200
    finally:
        server.shutdown()


def test_config_hot_swap():
    server, _, port = _start_server()
    try:
        code, out = _post(
            port,
            "/api/config",
            body={
                "strategy_name": "ma_cross",
                "strategy_params": {"fast": 5, "slow": 20},
                "risk_name": "fixed",
                "risk_params": {"risk_pct": 0.01, "stop_points": 10},
                "max_dd_pct": 0.2,
                "tick_interval": 0.0,
            },
        )
        assert code == 200
        assert out["config"]["strategy_name"] == "ma_cross"
        assert out["config"]["risk_name"] == "fixed"
        # Invalid strategy returns 400.
        code, err = _post(port, "/api/config", body={"strategy_name": "nope"})
        assert code == 400
        assert "error" in err
    finally:
        server.shutdown()
