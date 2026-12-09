"""One-shot local maintenance script to safely restart main.py (8082) when MT5 has 0 open positions & 0 pending orders."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import MetaTrader5 as mt5

REPO_ROOT = Path(__file__).resolve().parent.parent
LOCK_FILE = REPO_ROOT / "logs" / "maintenance_restart_8082.lock"
STATUS_FILE = REPO_ROOT / "logs" / "maintenance_restart_8082.json"
BACKUP_DIR = REPO_ROOT / "backups" / "telemetry_activation_20261209"
SETTINGS_FILE = REPO_ROOT / "config" / "settings.json"
PYTHON_EXE = REPO_ROOT / ".venv" / "Scripts" / "python.exe"
MAIN_PY = REPO_ROOT / "main.py"
TRACE_DB = REPO_ROOT / "data" / "prospective_trace.db"


def _write_status(payload: dict[str, Any]) -> None:
    STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    STATUS_FILE.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def _find_main_py_pids() -> list[int]:
    """Find python.exe PIDs running main.py (excluding dashboard 8083 / uvicorn)."""
    ps = (
        "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
        "Where-Object { $_.CommandLine -like '*main.py*' -and $_.CommandLine -notlike '*8083*' -and $_.CommandLine -notlike '*uvicorn*' } | "
        "Select-Object -ExpandProperty ProcessId"
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, check=False)
    pids = []
    for line in res.stdout.splitlines():
        line = line.strip()
        if line.isdigit():
            pids.append(int(line))
    return pids


def _check_mt5_and_safety() -> dict[str, Any]:
    cfg = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    trading_mode = str(cfg.get("trading_mode", "")).strip().lower()
    backup_ok = (BACKUP_DIR / "execution.py.bak").exists() and (BACKUP_DIR / "trader.py.bak").exists()
    if not mt5.initialize():
        return {"ok": False, "error": "mt5_initialize_failed", "trading_mode": trading_mode, "backup_ok": backup_ok}
    try:
        info = mt5.account_info()
        pos = mt5.positions_total()
        ords = mt5.orders_total()
        return {
            "ok": True,
            "trading_mode": trading_mode,
            "demo_account": getattr(info, "trade_mode", None) == 0,
            "login": getattr(info, "login", None),
            "balance": getattr(info, "balance", None),
            "equity": getattr(info, "equity", None),
            "positions_total": pos,
            "orders_total": ords,
            "backup_ok": backup_ok,
            "safe_to_restart": (trading_mode == "demo" and getattr(info, "trade_mode", None) == 0 and pos == 0 and ords == 0 and backup_ok),
        }
    finally:
        mt5.shutdown()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--poll-seconds", type=int, default=60)
    args = parser.parse_args()

    if args.dry_run:
        state = _check_mt5_and_safety()
        state["main_py_pids"] = _find_main_py_pids()
        state["dry_run"] = True
        print(json.dumps(state, ensure_ascii=False))
        return

    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    if LOCK_FILE.exists():
        print(json.dumps({"status": "ALREADY_LOCKED", "lock": str(LOCK_FILE)}))
        return
    LOCK_FILE.write_text(str(os.getpid()), encoding="utf-8")

    try:
        while True:
            state = _check_mt5_and_safety()
            pids = _find_main_py_pids()
            state["main_py_pids"] = pids
            state["status"] = "WAITING_SAFE_WINDOW" if not state.get("safe_to_restart") else "RESTARTING_8082"
            _write_status(state)
            if state.get("safe_to_restart"):
                break
            time.sleep(max(15, args.poll_seconds))

        for pid in pids:
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, check=False)
        time.sleep(3)

        DETACHED = 0x00000008 | 0x00000200
        proc = subprocess.Popen(
            [str(PYTHON_EXE), str(MAIN_PY)],
            cwd=str(REPO_ROOT),
            creationflags=DETACHED,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(15)
        new_pids = _find_main_py_pids()
        _write_status({
            "status": "COMPLETED" if new_pids else "RESTART_FAILED",
            "spawned_pid": proc.pid,
            "verified_pids": new_pids,
            "trace_db_exists": TRACE_DB.exists(),
        })
    finally:
        if LOCK_FILE.exists():
            LOCK_FILE.unlink()


if __name__ == "__main__":
    main()
