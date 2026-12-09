"""Nexus Quantum V2 — Read-only Unified Monitoring Platform on localhost:8083."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
from typing import Any
from urllib.request import urlopen

from fastapi import FastAPI, Query, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
import psutil
import uvicorn


EXP_ROOT = Path(__file__).resolve().parents[2]
SHADOW_STATUS_PATH = EXP_ROOT / "data" / "shadow_comparative_status.json"
SHADOW_TRACE_DB_PATH = EXP_ROOT / "data" / "shadow_comparative_v31_clean.db"
CANDIDATE_CONFIG_PATH = EXP_ROOT / "config" / "candidate_shadow_v31.json"
SHADOW_LOG_PATH = EXP_ROOT / "logs" / "shadow_comparative_v31.log"
STATIC_DIR = EXP_ROOT / "static" / "nexus_v2"
WEB_DIR = EXP_ROOT / "web"
OPERATIONAL_STATUS_URL = "http://127.0.0.1:8082/api/status"

app = FastAPI(title="Nexus Quantum V2 (Read-Only)", docs_url=None, redoc_url=None)
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
if WEB_DIR.exists():
    app.mount("/preview-8082", StaticFiles(directory=str(WEB_DIR), html=True), name="preview8082")


def _fetch_operational_status(url: str = OPERATIONAL_STATUS_URL, timeout_s: float = 2.0) -> dict[str, Any]:
    try:
        with urlopen(url, timeout=timeout_s) as resp:
            if resp.status == 200:
                return {"status": "ONLINE", "data": json.loads(resp.read().decode("utf-8"))}
            return {"status": "UNKNOWN", "data": {}}
    except Exception as exc:
        return {"status": "OFFLINE", "error": str(exc), "data": {}}


def _read_shadow_status(path: Path = SHADOW_STATUS_PATH) -> dict[str, Any]:
    if not path.exists():
        return {"status": "OFFLINE", "data": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        hb = data.get("last_heartbeat_utc")
        status = "UNKNOWN"
        if hb:
            dt = datetime.fromisoformat(str(hb).replace("Z", "+00:00"))
            age_s = (datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds()
            status = "ONLINE" if age_s <= 45.0 else "STALE"
        return {"status": status, "data": data}
    except Exception as exc:
        return {"status": "UNKNOWN", "error": str(exc), "data": {}}


def _tail_lines(path: Path, n: int = 25) -> list[str]:
    if not path.exists():
        return []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return lines[-n:]
    except Exception:
        return []


def build_unified_snapshot(
    op_url: str = OPERATIONAL_STATUS_URL,
    shadow_path: Path = SHADOW_STATUS_PATH,
) -> dict[str, Any]:
    """Build read-only unified snapshot for Operational, Arm A Baseline, and Arm B Candidate."""
    op = _fetch_operational_status(op_url)
    sh = _read_shadow_status(shadow_path)
    op_d = op.get("data", {})
    sh_d = sh.get("data", {})
    core6 = sh_d.get("arms_core6", {})
    btc = sh_d.get("arms_btc_shadow", {})
    cand_cfg = {}
    if CANDIDATE_CONFIG_PATH.exists():
        try:
            cand_cfg = json.loads(CANDIDATE_CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            cand_cfg = {}

    return {
        "read_only": True,
        "execute_orders": False,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "operational": {
            "status": op["status"],
            "mode": op_d.get("mode", "UNKNOWN"),
            "mt5_connected": op_d.get("mt5_connected", False),
            "balance_usd": op_d.get("total_balance", 0.0),
            "equity_usd": op_d.get("total_equity", 0.0),
            "today_pnl_usd": op_d.get("today_pnl", 0.0),
            "open_positions": len(op_d.get("open_positions", [])),
            "closed_trades": op_d.get("today_trades_count", 0),
            "win_rate": op_d.get("win_rate", 0.0),
            "strategy_mode": op_d.get("strategy_mode", "UNKNOWN"),
            "execution_symbols": op_d.get("execution_symbols", []),
            "all_symbols": op_d.get("symbols", []),
        },
        "shadow_process": {
            "status": sh["status"],
            "pid": sh_d.get("pid"),
            "started_at_utc": sh_d.get("started_at_utc"),
            "last_heartbeat_utc": sh_d.get("last_heartbeat_utc"),
            "cycle_count": sh_d.get("cycle_count", 0),
            "open_virtual_positions": sh_d.get("open_virtual_positions", 0),
            "shadow_only": sh_d.get("shadow_only", True),
            "execute_orders": sh_d.get("execute_orders", False),
        },
        "arm_a_baseline": core6.get("baseline_a", {}),
        "arm_b_candidate": core6.get("candidate_b", {}),
        "btc_shadow_separate": {
            "baseline_a": btc.get("baseline_a", {}),
            "candidate_b": btc.get("candidate_b", {}),
        },
        "candidate_config": cand_cfg,
    }


@app.get("/api/unified-status")
def api_unified_status() -> dict[str, Any]:
    return build_unified_snapshot()


@app.get("/api/portfolio")
def api_portfolio(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)) -> dict[str, Any]:
    if not SHADOW_TRACE_DB_PATH.exists():
        return {"total": 0, "items": []}
    try:
        conn = sqlite3.connect(f"file:{SHADOW_TRACE_DB_PATH}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        total = conn.execute("SELECT COUNT(*) FROM prospective_traces").fetchone()[0]
        rows = conn.execute(
            "SELECT decision_id, account_id, symbol, direction, status, bar_timestamp_utc, net_pnl_usd, pnl_r "
            "FROM prospective_traces ORDER BY bar_timestamp_utc DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        conn.close()
        return {"total": total, "items": [dict(r) for r in rows]}
    except Exception as exc:
        return {"total": 0, "items": [], "error": str(exc)}


@app.get("/api/health")
def api_health() -> dict[str, Any]:
    proc = psutil.Process(os.getpid())
    mem_mb = round(proc.memory_info().rss / (1024 * 1024), 1)
    cpu_pct = round(psutil.cpu_percent(interval=None), 1)
    return {
        "dashboard_pid": os.getpid(),
        "dashboard_ram_mb": mem_mb,
        "system_cpu_pct": cpu_pct,
        "system_ram_pct": round(psutil.virtual_memory().percent, 1),
        "shadow_log_tail": _tail_lines(SHADOW_LOG_PATH, 20),
    }


ALLOWED_8082_GET_PREFIXES = ("status", "candles", "bars", "signals", "positions", "history", "news", "metrics", "symbols")


@app.get("/api/{path:path}")
def proxy_8082_readonly(path: str, request: Request) -> Response:
    """Read-only GET proxy to 8082 API with explicit allowlist."""
    top = path.split("/", 1)[0]
    if top not in ALLOWED_8082_GET_PREFIXES:
        return Response(content=json.dumps({"error": f"endpoint_not_allowlisted:{path}"}), status_code=403, media_type="application/json")
    qs = f"?{request.url.query}" if request.url.query else ""
    target = f"http://127.0.0.1:8082/api/{path}{qs}"
    try:
        with urlopen(target, timeout=5.0) as resp:
            return Response(content=resp.read(), status_code=resp.status, media_type=resp.headers.get("content-type", "application/json"))
    except Exception as exc:
        return Response(content=json.dumps({"error": str(exc)}), status_code=502, media_type="application/json")


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    html_file = STATIC_DIR / "index.html"
    if html_file.exists():
        return html_file.read_text(encoding="utf-8")
    return "<h1>Nexus Quantum V2</h1><p>Static assets not found.</p>"


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8083, log_level="warning")
