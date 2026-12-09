"""Read-only audit of historical RAG memories, prospective_trace.db, and exit manager config."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RAG_PATH = Path("data/memory/rag_trade_memory.json")
TRACE_DB = Path("data/prospective_trace.db")
SETTINGS_PATH = Path("config/settings.json")
OUT_PATH = Path("data/historical/v1/smart_exit_historical_audit.json")


def main() -> None:
    rag_raw = json.loads(RAG_PATH.read_text(encoding="utf-8"))
    entries = rag_raw if isinstance(rag_raw, list) else rag_raw.get("trades", [])

    total = len(entries)
    with_mfe = sum(1 for e in entries if e.get("mfe_usd") is not None)
    with_mae = sum(1 for e in entries if e.get("mae_usd") is not None)
    with_pnl_r = sum(1 for e in entries if e.get("pnl_r") is not None)
    with_risk = sum(1 for e in entries if float(e.get("risk_usd") or 0.0) > 0)
    wins = sum(1 for e in entries if float(e.get("pnl_usd") or 0.0) > 0)
    losses = sum(1 for e in entries if float(e.get("pnl_usd") or 0.0) < 0)

    trace_stats: dict[str, Any] = {"exists": TRACE_DB.exists(), "decisions": 0, "closed": 0}
    if TRACE_DB.exists():
        conn = sqlite3.connect(str(TRACE_DB))
        try:
            cur = conn.cursor()
            tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "prospective_traces" in tables:
                trace_stats["decisions"] = cur.execute("SELECT COUNT(*) FROM prospective_traces").fetchone()[0]
                trace_stats["closed"] = cur.execute(
                    "SELECT COUNT(*) FROM prospective_traces WHERE status IN ('CLOSED','MANUAL_CLOSED')"
                ).fetchone()[0]
        finally:
            conn.close()

    cfg = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    strat = cfg.get("strategy", {})
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "rag_audit": {
            "total_records": total,
            "with_mfe_usd": with_mfe,
            "with_mae_usd": with_mae,
            "with_pnl_r": with_pnl_r,
            "with_risk_usd_gt_0": with_risk,
            "wins": wins,
            "losses": losses,
            "note": "MFE/MAE ausentes en RAG historico (no inventados; ahora capturados en vivo por prospective_trace.db).",
        },
        "prospective_trace_db": trace_stats,
        "exit_config_snapshot": {
            "breakeven_trigger_pct": strat.get("breakeven_trigger_pct"),
            "trailing_activation_pct": strat.get("trailing_activation_pct"),
            "trailing_distance_pct": strat.get("trailing_distance_pct"),
            "profit_lock_r_multiple": strat.get("profit_lock_r_multiple"),
            "profit_lock_retain_ratio": strat.get("profit_lock_retain_ratio"),
            "atr_take_profit_multiplier_ignored": strat.get("atr_take_profit_multiplier"),
            "breakeven_offset_pct_ignored": strat.get("breakeven_offset_pct"),
            "trailing_dynamic_giveback_enabled_ignored": strat.get("trailing_dynamic_giveback_enabled"),
        },
    }
    OUT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"rag_total": total, "with_mfe": with_mfe, "trace_decisions": trace_stats["decisions"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
