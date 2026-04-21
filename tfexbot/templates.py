"""HTML templates for the tfexbot web dashboard.

Kept as a Python string so the server has zero filesystem dependencies.
"""

INDEX_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>tfexbot dashboard</title>
<style>
  :root {
    --bg: #0f1419;
    --panel: #161c24;
    --panel-2: #1d242e;
    --border: #252d38;
    --text: #dbe3ec;
    --muted: #7a8796;
    --accent: #4fb6ff;
    --green: #4ade80;
    --red: #f87171;
    --yellow: #fbbf24;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: var(--bg);
    color: var(--text);
    font-size: 14px;
  }
  header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 14px 24px;
    border-bottom: 1px solid var(--border);
    background: var(--panel);
  }
  header h1 { margin: 0; font-size: 18px; font-weight: 600; letter-spacing: 0.3px; }
  header h1 span { color: var(--accent); }
  .status-pill {
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 600;
    background: var(--panel-2);
    border: 1px solid var(--border);
  }
  .status-pill.running { background: rgba(74, 222, 128, 0.12); color: var(--green); border-color: rgba(74,222,128,0.35); }
  .status-pill.stopped { background: rgba(248, 113, 113, 0.12); color: var(--red); border-color: rgba(248,113,113,0.35); }
  .status-pill.halted { background: rgba(251, 191, 36, 0.12); color: var(--yellow); border-color: rgba(251,191,36,0.35); }
  main { padding: 20px 24px; max-width: 1400px; margin: 0 auto; }
  .tabs { display: flex; gap: 2px; margin-bottom: 16px; border-bottom: 1px solid var(--border); }
  .tab {
    padding: 10px 18px;
    cursor: pointer;
    border-bottom: 2px solid transparent;
    color: var(--muted);
    font-weight: 500;
  }
  .tab.active { color: var(--accent); border-color: var(--accent); }
  .tab-panel { display: none; }
  .tab-panel.active { display: block; }
  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
    gap: 12px;
    margin-bottom: 20px;
  }
  .card {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 14px 16px;
  }
  .card .label { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.5px; }
  .card .value { font-size: 22px; font-weight: 600; margin-top: 4px; font-variant-numeric: tabular-nums; }
  .value.green { color: var(--green); }
  .value.red { color: var(--red); }
  .panel {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 16px;
    margin-bottom: 16px;
  }
  .panel h2 { margin: 0 0 12px; font-size: 14px; font-weight: 600; color: var(--muted); text-transform: uppercase; letter-spacing: 0.6px; }
  table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); font-size: 13px; }
  th { color: var(--muted); font-weight: 500; text-transform: uppercase; font-size: 11px; letter-spacing: 0.5px; }
  tr:last-child td { border-bottom: none; }
  .pnl-pos { color: var(--green); }
  .pnl-neg { color: var(--red); }
  .chart { width: 100%; height: 260px; background: var(--panel-2); border-radius: 6px; }
  button {
    background: var(--panel-2);
    border: 1px solid var(--border);
    color: var(--text);
    padding: 8px 14px;
    border-radius: 6px;
    cursor: pointer;
    font-weight: 500;
    font-size: 13px;
  }
  button:hover { border-color: var(--accent); color: var(--accent); }
  button.primary { background: var(--accent); color: #0f1419; border-color: var(--accent); }
  button.danger { background: rgba(248,113,113,0.15); color: var(--red); border-color: rgba(248,113,113,0.4); }
  button:disabled { opacity: 0.4; cursor: not-allowed; }
  .btn-row { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
  label { display: block; font-size: 12px; color: var(--muted); margin-bottom: 4px; text-transform: uppercase; letter-spacing: 0.3px; }
  input, select, textarea {
    background: var(--panel-2);
    color: var(--text);
    border: 1px solid var(--border);
    padding: 8px 10px;
    border-radius: 6px;
    font-family: inherit;
    font-size: 13px;
    width: 100%;
  }
  textarea { font-family: ui-monospace, "SF Mono", Menlo, Consolas, monospace; min-height: 80px; }
  .form-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px; margin-bottom: 12px; }
  .form-grid.three { grid-template-columns: repeat(3, 1fr); }
  .msg { font-size: 12px; color: var(--muted); margin-left: 10px; }
  .msg.ok { color: var(--green); }
  .msg.err { color: var(--red); }
  .token-row { display: flex; gap: 8px; align-items: end; margin-bottom: 12px; }
  .token-row label { margin-bottom: 0; }
</style>
</head>
<body>

<header>
  <h1><span>tfex</span>bot dashboard</h1>
  <div>
    <span id="symbol" class="status-pill">—</span>
    <span id="status" class="status-pill stopped">STOPPED</span>
  </div>
</header>

<main>
  <div class="tabs">
    <div class="tab active" data-tab="dashboard">Dashboard</div>
    <div class="tab" data-tab="trades">Trades</div>
    <div class="tab" data-tab="signals">Signals</div>
    <div class="tab" data-tab="admin">Admin</div>
  </div>

  <!-- DASHBOARD -->
  <div class="tab-panel active" id="tab-dashboard">
    <div class="grid">
      <div class="card"><div class="label">Equity (THB)</div><div id="k-equity" class="value">—</div></div>
      <div class="card"><div class="label">P&amp;L</div><div id="k-pnl" class="value">—</div></div>
      <div class="card"><div class="label">Return</div><div id="k-ret" class="value">—</div></div>
      <div class="card"><div class="label">Position</div><div id="k-pos" class="value">—</div></div>
      <div class="card"><div class="label">Last price</div><div id="k-price" class="value">—</div></div>
      <div class="card"><div class="label">Trades</div><div id="k-trades" class="value">—</div></div>
      <div class="card"><div class="label">Progress</div><div id="k-prog" class="value">—</div></div>
      <div class="card"><div class="label">Last bar</div><div id="k-bar" class="value" style="font-size:13px;">—</div></div>
    </div>

    <div class="panel">
      <h2>Equity curve</h2>
      <svg id="chart" class="chart" viewBox="0 0 1000 260" preserveAspectRatio="none"></svg>
    </div>

    <div class="panel">
      <h2>Last signal</h2>
      <div id="last-signal" style="font-variant-numeric: tabular-nums;">—</div>
    </div>
  </div>

  <!-- TRADES -->
  <div class="tab-panel" id="tab-trades">
    <div class="panel">
      <h2>Recent trades</h2>
      <table id="trades-table">
        <thead><tr>
          <th>Entry</th><th>Side</th><th>Qty</th><th>Entry Px</th>
          <th>Exit</th><th>Exit Px</th><th>P&amp;L</th><th>Reason</th>
        </tr></thead>
        <tbody></tbody>
      </table>
    </div>
  </div>

  <!-- SIGNALS -->
  <div class="tab-panel" id="tab-signals">
    <div class="panel">
      <h2>Recent signals</h2>
      <table id="signals-table">
        <thead><tr><th>Timestamp</th><th>Side</th><th>Price</th><th>Reason</th></tr></thead>
        <tbody></tbody>
      </table>
    </div>
  </div>

  <!-- ADMIN -->
  <div class="tab-panel" id="tab-admin">
    <div class="panel">
      <h2>Authentication</h2>
      <div class="token-row">
        <div style="flex:1">
          <label>Admin token (stored locally, sent as <code>X-Admin-Token</code>)</label>
          <input id="admin-token" type="password" placeholder="leave blank if running in dev mode" />
        </div>
        <button onclick="saveToken()">Save</button>
      </div>
    </div>

    <div class="panel">
      <h2>Bot controls</h2>
      <div class="btn-row">
        <button class="primary" onclick="api('/api/start','POST')">Start</button>
        <button onclick="api('/api/stop','POST')">Stop</button>
        <button onclick="api('/api/reset','POST')">Reset</button>
        <button class="danger" onclick="api('/api/flatten','POST')">Flatten</button>
        <span id="ctl-msg" class="msg"></span>
      </div>
    </div>

    <div class="panel">
      <h2>Strategy</h2>
      <div class="form-grid">
        <div>
          <label>Strategy</label>
          <select id="f-strategy"></select>
        </div>
        <div>
          <label>Custom script path (overrides strategy)</label>
          <input id="f-script" placeholder="examples/custom_script.py" />
        </div>
      </div>
      <label>Strategy params (JSON)</label>
      <textarea id="f-strategy-params" placeholder='{"fast": 10, "slow": 30}'></textarea>
    </div>

    <div class="panel">
      <h2>Risk</h2>
      <div class="form-grid">
        <div>
          <label>Risk module</label>
          <select id="f-risk"></select>
        </div>
        <div>
          <label>Max drawdown (0..1)</label>
          <input id="f-maxdd" type="number" step="0.01" />
        </div>
      </div>
      <label>Risk params (JSON)</label>
      <textarea id="f-risk-params" placeholder='{"target_daily_pct": 0.01}'></textarea>
    </div>

    <div class="panel">
      <h2>Tick interval (seconds between bars)</h2>
      <input id="f-tick" type="number" step="0.05" style="max-width:200px;" />
    </div>

    <div class="btn-row">
      <button class="primary" onclick="applyConfig()">Apply configuration (resets bot)</button>
      <span id="cfg-msg" class="msg"></span>
    </div>
  </div>
</main>

<script>
let adminToken = localStorage.getItem("tfexbot_admin_token") || "";

function qs(sel) { return document.querySelector(sel); }
function qsa(sel) { return [...document.querySelectorAll(sel)]; }

qsa(".tab").forEach(t => t.addEventListener("click", () => {
  qsa(".tab").forEach(x => x.classList.remove("active"));
  qsa(".tab-panel").forEach(x => x.classList.remove("active"));
  t.classList.add("active");
  qs("#tab-" + t.dataset.tab).classList.add("active");
}));

function saveToken() {
  adminToken = qs("#admin-token").value;
  localStorage.setItem("tfexbot_admin_token", adminToken);
  flash("ctl-msg", "token saved", "ok");
}
qs("#admin-token").value = adminToken;

function flash(id, msg, cls) {
  const el = qs("#" + id);
  if (!el) return;
  el.textContent = msg;
  el.className = "msg " + (cls || "");
  setTimeout(() => { el.textContent = ""; el.className = "msg"; }, 3500);
}

async function api(path, method="GET", body=null) {
  const opts = { method, headers: {} };
  if (["POST","PUT","DELETE"].includes(method) && adminToken) {
    opts.headers["X-Admin-Token"] = adminToken;
  }
  if (body) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const r = await fetch(path, opts);
  if (r.status === 401) {
    flash("ctl-msg", "auth required — set admin token", "err");
    return null;
  }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) {
    flash("ctl-msg", j.error || ("HTTP " + r.status), "err");
    return null;
  }
  if (method !== "GET") flash("ctl-msg", "ok", "ok");
  return j;
}

function fmtMoney(v) {
  if (v == null) return "—";
  return v.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2});
}
function fmtPct(v) {
  if (v == null) return "—";
  return (v * 100).toFixed(2) + "%";
}

async function refreshStatus() {
  const s = await fetch("/api/status").then(r => r.json()).catch(() => null);
  if (!s) return;
  qs("#symbol").textContent = s.symbol;
  const st = qs("#status");
  if (s.halted) { st.textContent = "HALTED"; st.className = "status-pill halted"; }
  else if (s.running) { st.textContent = s.paused ? "PAUSED" : "RUNNING"; st.className = "status-pill running"; }
  else { st.textContent = "STOPPED"; st.className = "status-pill stopped"; }

  qs("#k-equity").textContent = fmtMoney(s.equity);
  const pnl = qs("#k-pnl");
  pnl.textContent = fmtMoney(s.pnl);
  pnl.className = "value " + (s.pnl >= 0 ? "green" : "red");
  const ret = qs("#k-ret");
  ret.textContent = fmtPct(s.return_pct);
  ret.className = "value " + (s.return_pct >= 0 ? "green" : "red");
  const pos = s.position;
  qs("#k-pos").textContent = pos.quantity === 0 ? "FLAT" : (pos.quantity > 0 ? "+" : "") + pos.quantity + " @ " + fmtMoney(pos.avg_price);
  qs("#k-price").textContent = s.last_price != null ? fmtMoney(s.last_price) : "—";
  qs("#k-trades").textContent = s.trade_count;
  qs("#k-prog").textContent = Math.round(s.progress * 100) + "% (" + s.bars_processed + "/" + s.bars_total + ")";
  qs("#k-bar").textContent = s.last_bar_ts || "—";

  const ls = s.last_signal;
  qs("#last-signal").innerHTML = ls
    ? `<strong>${ls.side}</strong> @ ${fmtMoney(ls.price)} — ${ls.reason}<br><span style="color:var(--muted);font-size:12px;">${ls.timestamp}</span>`
    : "—";
}

async function refreshChart() {
  const pts = await fetch("/api/equity").then(r => r.json()).catch(() => []);
  const svg = qs("#chart");
  if (!pts || pts.length < 2) { svg.innerHTML = ""; return; }
  const W = 1000, H = 260, pad = 8;
  const eq = pts.map(p => p.equity);
  const min = Math.min(...eq), max = Math.max(...eq);
  const span = max - min || 1;
  const baseline = pts[0].equity;
  const path = pts.map((p, i) => {
    const x = pad + (i / (pts.length - 1)) * (W - 2 * pad);
    const y = H - pad - ((p.equity - min) / span) * (H - 2 * pad);
    return (i === 0 ? "M" : "L") + x.toFixed(1) + "," + y.toFixed(1);
  }).join(" ");
  const last = pts[pts.length - 1];
  const up = last.equity >= baseline;
  const color = up ? "#4ade80" : "#f87171";
  const baseY = H - pad - ((baseline - min) / span) * (H - 2 * pad);
  svg.innerHTML = `
    <line x1="${pad}" y1="${baseY}" x2="${W-pad}" y2="${baseY}" stroke="#3a4555" stroke-dasharray="3,4" />
    <path d="${path}" fill="none" stroke="${color}" stroke-width="1.8" />
  `;
}

async function refreshTrades() {
  const rows = await fetch("/api/trades").then(r => r.json()).catch(() => []);
  const tbody = qs("#trades-table tbody");
  tbody.innerHTML = rows.slice().reverse().map(t => `
    <tr>
      <td>${t.entry_time || ""}</td>
      <td>${t.side}</td>
      <td>${t.contracts}</td>
      <td>${fmtMoney(t.entry_price)}</td>
      <td>${t.exit_time || "—"}</td>
      <td>${t.exit_price != null ? fmtMoney(t.exit_price) : "—"}</td>
      <td class="${t.pnl >= 0 ? 'pnl-pos' : 'pnl-neg'}">${fmtMoney(t.pnl)}</td>
      <td style="color:var(--muted);font-size:12px;">${t.reason_open || ""}</td>
    </tr>
  `).join("") || `<tr><td colspan="8" style="color:var(--muted);">no trades yet</td></tr>`;
}

async function refreshSignals() {
  const rows = await fetch("/api/signals").then(r => r.json()).catch(() => []);
  const tbody = qs("#signals-table tbody");
  tbody.innerHTML = rows.slice().reverse().map(s => `
    <tr>
      <td>${s.timestamp}</td>
      <td>${s.side}</td>
      <td>${fmtMoney(s.price)}</td>
      <td style="color:var(--muted);">${s.reason}</td>
    </tr>
  `).join("") || `<tr><td colspan="4" style="color:var(--muted);">no signals yet</td></tr>`;
}

async function loadConfig() {
  const c = await fetch("/api/config").then(r => r.json()).catch(() => null);
  if (!c) return;
  const fs = qs("#f-strategy");
  fs.innerHTML = c.available_strategies.map(n => `<option value="${n}" ${n===c.strategy_name?"selected":""}>${n}</option>`).join("");
  const fr = qs("#f-risk");
  fr.innerHTML = c.available_risk.map(n => `<option value="${n}" ${n===c.risk_name?"selected":""}>${n}</option>`).join("");
  qs("#f-script").value = c.custom_script || "";
  qs("#f-strategy-params").value = JSON.stringify(c.strategy_params, null, 2);
  qs("#f-risk-params").value = JSON.stringify(c.risk_params, null, 2);
  qs("#f-maxdd").value = c.max_dd_pct;
  qs("#f-tick").value = c.tick_interval;
}

async function applyConfig() {
  let sp, rp;
  try { sp = JSON.parse(qs("#f-strategy-params").value || "{}"); }
  catch (e) { flash("cfg-msg", "strategy params JSON invalid", "err"); return; }
  try { rp = JSON.parse(qs("#f-risk-params").value || "{}"); }
  catch (e) { flash("cfg-msg", "risk params JSON invalid", "err"); return; }

  const body = {
    strategy_name: qs("#f-strategy").value,
    strategy_params: sp,
    risk_name: qs("#f-risk").value,
    risk_params: rp,
    custom_script: qs("#f-script").value || null,
    max_dd_pct: parseFloat(qs("#f-maxdd").value) || 0.3,
    tick_interval: parseFloat(qs("#f-tick").value) || 0.0,
  };
  const out = await api("/api/config", "POST", body);
  if (out) flash("cfg-msg", "applied — bot reset", "ok");
}

async function tick() {
  await Promise.all([refreshStatus(), refreshChart(), refreshTrades(), refreshSignals()]);
}

loadConfig();
tick();
setInterval(tick, 2000);
</script>
</body>
</html>
"""
