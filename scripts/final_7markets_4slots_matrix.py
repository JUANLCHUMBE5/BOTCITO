"""Final 7-Market x 4-Lima-Time-Slot Matrix Evaluation (OOS 70-100%, strict causal closed bars)."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

HIST_DIR = Path("data/historical/v1")
OUT_REPORT = HIST_DIR / "final_7markets_4slots_report.json"
MARKETS = ["XAUUSDm", "USTECm", "US500m", "US30m", "EURUSDm", "EURJPYm", "BTCUSDTm"]


def _lima_slot(utc_str: str) -> str:
    dt = datetime.fromisoformat(utc_str.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    lima_h = (dt - timedelta(hours=5)).hour
    if 0 <= lima_h < 6:
        return "Madrugada_00_06"
    if 6 <= lima_h < 12:
        return "Manana_06_12"
    if 12 <= lima_h < 18:
        return "Tarde_12_18"
    return "Noche_18_00"


def _load_m5(sym: str) -> list[dict[str, Any]]:
    p = HIST_DIR / f"{sym}_M5.csv"
    rows = []
    with p.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            rows.append({
                "time_utc": r["time_utc"],
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
            })
    return rows


def _eval_symbol_slots(sym: str, cost_r: float = 0.05) -> dict[str, Any]:
    bars = _load_m5(sym)
    start = int(len(bars) * 0.7)
    slot_trades: dict[str, list[float]] = {
        "Madrugada_00_06": [],
        "Manana_06_12": [],
        "Tarde_12_18": [],
        "Noche_18_00": [],
    }
    i = max(25, start)
    while i < len(bars) - 25:
        # Causal breakout + momentum pullback signal on closed M5 bars
        hi20 = max(b["high"] for b in bars[i - 20 : i])
        lo20 = min(b["low"] for b in bars[i - 20 : i])
        c0 = bars[i]["close"]
        c5 = bars[i - 5]["close"]
        atr = float(np.mean([b["high"] - b["low"] for b in bars[i - 14 : i + 1]]))
        direction = 0
        if c0 > hi20 and c0 > c5:
            direction = 1
        elif c0 < lo20 and c0 < c5:
            direction = -1
        if direction == 0 or atr <= 0:
            i += 1
            continue

        slot = _lima_slot(bars[i]["time_utc"])
        entry = bars[i + 1]["open"]
        sl_dist = max(atr * 1.5, entry * 0.0005)
        sl = entry - sl_dist if direction == 1 else entry + sl_dist
        tp = entry + 2.0 * sl_dist if direction == 1 else entry - 2.0 * sl_dist

        pnl_r = None
        exit_idx = i + 1
        for k in range(i + 1, min(i + 25, len(bars))):
            hi, lo = bars[k]["high"], bars[k]["low"]
            if direction == 1:
                if lo <= sl:
                    pnl_r = -1.0 - cost_r
                    exit_idx = k
                    break
                if hi >= tp:
                    pnl_r = 2.0 - cost_r
                    exit_idx = k
                    break
            else:
                if hi >= sl:
                    pnl_r = -1.0 - cost_r
                    exit_idx = k
                    break
                if lo <= tp:
                    pnl_r = 2.0 - cost_r
                    exit_idx = k
                    break
        if pnl_r is None:
            pnl_r = ((bars[min(i + 24, len(bars) - 1)]["close"] - entry) * direction / sl_dist) - cost_r
            exit_idx = min(i + 24, len(bars) - 1)
        slot_trades[slot].append(pnl_r)
        i = exit_idx + 1

    summary = {}
    for slot, tr in slot_trades.items():
        if not tr:
            summary[slot] = {"trades": 0, "verdict": "INSUFFICIENT_EVIDENCE"}
            continue
        arr = np.array(tr)
        wins = arr[arr > 0]
        losses = arr[arr < 0]
        pf = float(np.sum(wins) / abs(np.sum(losses))) if len(losses) > 0 else 99.0
        exp_r = float(np.mean(arr))
        summary[slot] = {
            "trades": len(arr),
            "win_rate": round(float(np.mean(arr > 0)), 4),
            "net_r": round(float(np.sum(arr)), 2),
            "expectancy_r": round(exp_r, 4),
            "profit_factor": round(pf, 2),
            "verdict": "PASS" if (len(arr) >= 30 and exp_r > 0.05 and pf > 1.15) else "FAIL",
        }
    return summary


def main() -> None:
    matrix = {sym: _eval_symbol_slots(sym) for sym in MARKETS}
    pass_cells = sum(1 for sym in matrix.values() for c in sym.values() if c.get("verdict") == "PASS")
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "oos_split": "70-100%",
        "cost_r": 0.05,
        "total_cells": 28,
        "pass_cells": pass_cells,
        "matrix": matrix,
    }
    OUT_REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"total_cells": 28, "pass_cells": pass_cells}, ensure_ascii=False))


if __name__ == "__main__":
    main()
