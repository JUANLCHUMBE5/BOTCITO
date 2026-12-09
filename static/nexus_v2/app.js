const IS_PREVIEW_8082 = window.location.pathname.includes('preview-8082');
const state = {
  route: IS_PREVIEW_8082 ? 'terminal' : 'overview',
  data: null,
  portfolio: null,
  health: null,
  favorites: JSON.parse(localStorage.getItem('nx_favs') || '["USTECm","EURUSDm"]'),
  selectedSymbol: 'USTECm',
  searchQuery: '',
  evalPanelOpen: true,
  bottomTab: 'positions',
  labFilter: 'all',
};

const badge = (s) => `<span class="badge ${s || 'UNKNOWN'}">${s || 'UNKNOWN'}</span>`;

async function fetchAll() {
  if (document.hidden) return;
  try {
    const r = await fetch('/api/unified-status');
    state.data = await r.json();
    document.getElementById('lastUpdate').textContent = `Actualizado: ${new Date().toLocaleTimeString()}`;
    if (state.route === 'portfolio') {
      state.portfolio = await (await fetch('/api/portfolio?limit=50&offset=0')).json();
    } else if (state.route === 'health') {
      state.health = await (await fetch('/api/health')).json();
    }
    render();
  } catch (e) {
    document.getElementById('lastUpdate').textContent = 'Error de conexión';
  }
}

function svgChartPlaceholder(title, subtitle) {
  return `<div class="card"><h3>${title}</h3><div class="chart-box" style="height:260px;flex-direction:column;gap:8px;border:1px dashed var(--border);"><div style="font-size:15px;font-weight:600;">Sin datos suficientes</div><div class="muted">${subtitle}</div></div></div>`;
}

function renderOverview(d) {
  const op = d.operational;
  const sh = d.shadow_process;
  const a = d.arm_a_baseline || {};
  const b = d.arm_b_candidate || {};
  return `
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;">
      <div style="display:flex;gap:8px;">
        <button class="btn" onclick="window.setLabFilter('all')">Todos (3 Bots)</button>
        <button class="btn" onclick="window.setLabFilter('core6')">Core 6 Mercados</button>
        <button class="btn" onclick="window.setLabFilter('btc')">BTC Shadow</button>
      </div>
      <div class="muted">Ciclos Shadow: <b>${sh.cycle_count}</b> | Heartbeat: <b>${sh.last_heartbeat_utc || '-'}</b></div>
    </div>
    <div class="grid">
      <div class="card">
        <div class="muted">BOTXRP Operativo (8082) ${badge(op.status)}</div>
        <div class="kpi-val">$${op.balance_usd}</div>
        <div class="muted">Equity: $${op.equity_usd} | Modo: ${op.mode} | MT5: ${op.mt5_connected}</div>
      </div>
      <div class="card">
        <div class="muted">Arm A — Baseline (Shadow) ${badge(sh.status)}</div>
        <div class="kpi-val">${a.closed_trades ?? 0} cerradas</div>
        <div class="muted">Net P&L: $${a.net_pnl_usd ?? 0} | PF: ${fmtMetric(a.profit_factor, a.closed_trades)} | MDD: ${a.max_drawdown_pct ?? 0}%</div>
      </div>
      <div class="card">
        <div class="muted">Arm B — Candidato V3.1 (Shadow) ${badge(sh.status)}</div>
        <div class="kpi-val">${b.closed_trades ?? 0} cerradas</div>
        <div class="muted">Net P&L: $${b.net_pnl_usd ?? 0} | PF: ${fmtMetric(b.profit_factor, b.closed_trades)} | MDD: ${b.max_drawdown_pct ?? 0}%</div>
      </div>
    </div>
    <div class="grid">
      ${svgChartPlaceholder('Equity Curve Comparativa', 'Se mostrará automáticamente al registrar operaciones cerradas en Shadow.')}
      ${svgChartPlaceholder('Drawdown & P&L Acumulado (%)', 'Sin operaciones cerradas aún (0 / 30 mínimo preliminar).')}
    </div>
    <div class="card">
      <h3>Tabla Cuantitativa Comparativa (${state.labFilter.toUpperCase()})</h3>
      <table>
        <thead><tr><th>Brazo</th><th>Estado</th><th>Decisiones</th><th>Cerradas</th><th>Win Rate</th><th>Profit Factor</th><th>Expectancy</th><th>Net P&L</th><th>MDD %</th></tr></thead>
        <tbody>
          <tr><td>BOTXRP Operativo</td><td>${badge(op.status)}</td><td>-</td><td>${op.closed_trades}</td><td>${op.win_rate}%</td><td>N/A</td><td>N/A</td><td>$${op.today_pnl_usd}</td><td>0%</td></tr>
          <tr><td>Arm A — Baseline</td><td>${badge(sh.status)}</td><td>${a.decisions_seen ?? 0}</td><td>${a.closed_trades ?? 0}</td><td>${fmtMetric(a.wins, a.closed_trades)}</td><td>${fmtMetric(a.profit_factor, a.closed_trades)}</td><td>${fmtMetric(a.expectancy_r, a.closed_trades)}</td><td>$${a.net_pnl_usd ?? 0}</td><td>${a.max_drawdown_pct ?? 0}%</td></tr>
          <tr><td>Arm B — Candidato V3.1</td><td>${badge(sh.status)}</td><td>${b.decisions_seen ?? 0}</td><td>${b.closed_trades ?? 0}</td><td>${fmtMetric(b.wins, b.closed_trades)}</td><td>${fmtMetric(b.profit_factor, b.closed_trades)}</td><td>${fmtMetric(b.expectancy_r, b.closed_trades)}</td><td>$${b.net_pnl_usd ?? 0}</td><td>${b.max_drawdown_pct ?? 0}%</td></tr>
        </tbody>
      </table>
    </div>`;
}

function renderTerminal(d) {
  const syms = (d.operational.all_symbols || ['USTECm','EURUSDm','US500m','XAUUSDm','EURJPYm','US30m','BTCUSDTm'])
    .filter(s => s.toLowerCase().includes(state.searchQuery.toLowerCase()));
  return `
    <div class="card" style="display:flex; gap:12px; align-items:center; flex-wrap:wrap; justify-content:space-between;">
      <div style="display:flex; gap:10px; align-items:center; flex-wrap:wrap;">
        <input id="symSearch" class="input" placeholder="Buscar símbolo..." value="${state.searchQuery}" />
        ${syms.slice(0, 8).map(s => `<button class="btn" onclick="window.selectSym('${s}')">${state.favorites.includes(s)?'★ ':''}${s}</button>`).join('')}
      </div>
      <button class="btn" onclick="window.toggleEvalPanel()">${state.evalPanelOpen ? 'Ocultar Evaluación' : 'Mostrar Evaluación'}</button>
    </div>
    <div style="display:grid; grid-template-columns: ${state.evalPanelOpen ? '1fr 340px' : '1fr'}; gap:24px;">
      <div class="card">
        <div style="display:flex;justify-content:space-between;margin-bottom:12px;">
          <h3>Gráfico Principal — ${state.selectedSymbol} (M15 / H1 / H4)</h3>
          <span class="muted">Balance Demo: $${d.operational.balance_usd} | Modo: ${d.operational.mode}</span>
        </div>
        <div class="chart-box" style="height:460px;flex-direction:column;gap:8px;border:1px dashed var(--border);">
          <div style="font-size:16px;font-weight:600;">${state.selectedSymbol} — Vista Terminal</div>
          <div class="muted">EMA20 / EMA50 | ATR | RSI | SMC / BOS / Retest (Solo Lectura en Preview)</div>
        </div>
      </div>
      ${state.evalPanelOpen ? `<div class="card"><h3>Evaluación Técnica</h3><p class="muted">Estrategia: <b>${d.operational.strategy_mode}</b></p><p class="muted">Símbolos ejecución (8082): ${(d.operational.execution_symbols || []).join(', ')}</p><p class="muted">BTCUSDTm: <b>experimental_market_disabled:BTCUSDTm</b> (solo Shadow)</p></div>` : ''}
    </div>
    <div class="card">
      <div style="display:flex;gap:12px;margin-bottom:12px;">
        <button class="btn" onclick="window.setBottomTab('positions')">Posiciones Activas (${d.operational.open_positions})</button>
        <button class="btn" onclick="window.setBottomTab('history')">Historial (${d.operational.closed_trades})</button>
      </div>
      <div class="muted">${state.bottomTab === 'positions' ? 'Sin posiciones abiertas en MT5.' : 'Sin operaciones cerradas hoy.'}</div>
    </div>`;
}

function renderPortfolio() {
  const items = state.portfolio?.items || [];
  return `
    <div class="card">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:16px;">
        <h3>Historial Prospectivo Shadow (${state.portfolio?.total ?? 0})</h3>
        <button class="btn" onclick="window.exportCsv()">Exportar CSV</button>
      </div>
      <table>
        <thead><tr><th>Decision ID</th><th>Cuenta</th><th>Símbolo</th><th>Motor</th><th>Dir</th><th>Estado</th><th>Net USD</th><th>R</th></tr></thead>
        <tbody>${items.length ? items.map(i => `<tr><td>${i.decision_id}</td><td>${i.account_id}</td><td>${i.symbol}</td><td>${i.engine}</td><td>${i.direction}</td><td>${i.status}</td><td>${i.net_pnl_usd}</td><td>${i.pnl_r}</td></tr>`).join('') : '<tr><td colspan="8" class="muted">Sin operaciones cerradas aún.</td></tr>'}</tbody>
      </table>
    </div>`;
}

function renderStrategies(d) {
  const cfg = d.candidate_config?.strategy || {};
  return `
    <div class="grid">
      <div class="card"><h3>Motores Activos</h3><p>Trend Following + Zone BOS Retest</p><p class="muted">Router: AdaptiveStrategyRouter (strict_sessions=true)</p></div>
      <div class="card"><h3>Adaptive RR & Trailing M15</h3><p>RR: ${cfg.adaptive_rr?.min_rr ?? 2.0} – ${cfg.adaptive_rr?.max_rr ?? 4.0}</p><p class="muted">Trailing M15: ${(cfg.structural_trailing_m15?.enabled_symbols || []).join(', ')} (Excluido: US500m)</p></div>
    </div>`;
}

function renderRisk(d) {
  return `
    <div class="grid">
      <div class="card"><h3>Adaptive Position Scaling</h3><p>Motor: AdaptivePositionScalingEngine</p><p class="muted">Real Trading: ${d.candidate_config?.real_trading_enabled ? 'ON' : 'DISABLED'}</p></div>
      <div class="card"><h3>Límites y Protección</h3><p>Ejecución desde 8083: DESHABILITADA</p><p class="muted">Símbolos operativos (8082): ${(d.operational.execution_symbols || []).join(', ')}</p></div>
    </div>`;
}

function renderAI(d) {
  return `
    <div class="grid">
      <div class="card"><h3>RAG & ML</h3><p>RAG: <b>PASIVO</b> (581 arquetipos, sin autoridad de veto)</p><p>ML: <b>PASIVO</b> (sin autoridad operativa)</p></div>
      <div class="card"><h3>Trazabilidad Prospectiva</h3><p>Store: ProspectiveTraceStore (SQLite WAL)</p><p class="muted">Sin consultas LLM automáticas al abrir este módulo.</p></div>
    </div>`;
}

function fmtMetric(val, closed) {
  return closed > 0 ? val : 'N/A';
}

function renderShadow(d) {
  const a = d.arm_a_baseline || {};
  const b = d.arm_b_candidate || {};
  const btcA = d.btc_shadow_separate?.baseline_a || {};
  const btcB = d.btc_shadow_separate?.candidate_b || {};
  return `
    <div class="grid">
      <div class="card"><h3>BOTXRP Operativo (Demo) ${badge(d.operational.status)}</h3><p>Balance: <b>$${d.operational.balance_usd}</b> | Equity: <b>$${d.operational.equity_usd}</b></p><p class="muted">Abiertas: ${d.operational.open_positions} | Cerradas hoy: ${d.operational.closed_trades}</p></div>
      <div class="card"><h3>Arm A — Baseline (Core 6) ${badge(d.shadow_process.status)}</h3><p>Cerradas: <b>${a.closed_trades ?? 0}</b> | Net P&L: <b>$${a.net_pnl_usd ?? 0}</b></p><p class="muted">PF: ${fmtMetric(a.profit_factor, a.closed_trades)} | Exp: ${fmtMetric(a.expectancy_r, a.closed_trades)} | MDD: ${a.max_drawdown_pct ?? 0}%</p></div>
      <div class="card"><h3>Arm B — Candidato V3.1 (Core 6) ${badge(d.shadow_process.status)}</h3><p>Cerradas: <b>${b.closed_trades ?? 0}</b> | Net P&L: <b>$${b.net_pnl_usd ?? 0}</b></p><p class="muted">PF: ${fmtMetric(b.profit_factor, b.closed_trades)} | Exp: ${fmtMetric(b.expectancy_r, b.closed_trades)} | MDD: ${b.max_drawdown_pct ?? 0}%</p></div>
      <div class="card"><h3>BTCUSDTm Shadow (Separado) ${badge(d.shadow_process.status)}</h3><p>Arm A: <b>${btcA.closed_trades ?? 0}</b> cerradas ($${btcA.net_pnl_usd ?? 0}) | Arm B: <b>${btcB.closed_trades ?? 0}</b> cerradas ($${btcB.net_pnl_usd ?? 0})</p><p class="muted">Sin datos suficientes para comparación estadística aún.</p></div>
    </div>`;
}

function renderHealth(d) {
  const h = state.health || {};
  return `
    <div class="grid">
      <div class="card"><h3>Recursos & Procesos</h3><p>Shadow PID: <b>${d.shadow_process.pid}</b> | Heartbeat: ${d.shadow_process.last_heartbeat_utc}</p><p>Dashboard 8083 PID: <b>${h.dashboard_pid ?? '-'}</b> | RAM: <b>${h.dashboard_ram_mb ?? '-'} MB</b> | CPU: <b>${h.system_cpu_pct ?? '-'}%</b></p></div>
      <div class="card"><h3>Logs Recientes (Shadow)</h3><pre style="max-height:260px;overflow:auto;">${(h.shadow_log_tail || []).join('\n') || 'Sin logs'}</pre></div>
    </div>`;
}

function renderSettings() {
  return `<div class="card"><h3>Preferencias</h3><p class="muted">Tema actual: ${document.documentElement.getAttribute('data-theme')} | Refresco automático: 15s (pausado si la pestaña está oculta).</p></div>`;
}

function render() {
  if (!state.data) return;
  const el = document.getElementById('appContent');
  const map = {
    overview: () => renderOverview(state.data),
    terminal: () => renderTerminal(state.data),
    portfolio: () => renderPortfolio(),
    strategies: () => renderStrategies(state.data),
    risk: () => renderRisk(state.data),
    ai: () => renderAI(state.data),
    shadow: () => renderShadow(state.data),
    health: () => renderHealth(state.data),
    settings: () => renderSettings(),
  };
  el.innerHTML = (map[state.route] || map.overview)();
  const s = document.getElementById('symSearch');
  if (s) s.oninput = (e) => { state.searchQuery = e.target.value; render(); };
}

window.selectSym = (sym) => { state.selectedSymbol = sym; render(); };
window.toggleEvalPanel = () => { state.evalPanelOpen = !state.evalPanelOpen; render(); };
window.setBottomTab = (tab) => { state.bottomTab = tab; render(); };
window.setLabFilter = (f) => { state.labFilter = f; render(); };
window.exportCsv = () => {
  const items = state.portfolio?.items || [];
  const csv = ['decision_id,account_id,symbol,engine,direction,status,net_pnl_usd,pnl_r']
    .concat(items.map(i => `${i.decision_id},${i.account_id},${i.symbol},${i.engine},${i.direction},${i.status},${i.net_pnl_usd},${i.pnl_r}`)).join('\n');
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
  a.download = 'botxrp_shadow_portfolio.csv';
  a.click();
};

document.querySelectorAll('.nav-btn').forEach(b => {
  b.onclick = () => {
    document.querySelectorAll('.nav-btn').forEach(x => x.classList.remove('active'));
    b.classList.add('active');
    state.route = b.dataset.route;
    document.getElementById('pageTitle').textContent = b.innerText.trim();
    fetchAll();
  };
});
document.getElementById('toggleSidebar').onclick = () => document.getElementById('sidebar').classList.toggle('collapsed');
document.getElementById('themeBtn').onclick = () => {
  const cur = document.documentElement.getAttribute('data-theme');
  document.documentElement.setAttribute('data-theme', cur === 'dark' ? 'light' : 'dark');
};

fetchAll();
setInterval(fetchAll, 15000);
