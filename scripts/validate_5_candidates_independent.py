"""Independent Validation of the 5 Favorable Market-Slot Candidates: Walk-Forward, Cost Sensitivity, Multiple-Testing Correction (Bonferroni/FDR), Individual & Portfolio Monte Carlo."""

from __future__ import annotations

import csv
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

HIST_DIR = Path("data/historical/v1")
OUT_REPORT = HIST_DIR / "validate_5_candidates_report.json"

CANDIDATES = [
    ("XAUUSDm", "Tarde_12_18"),
    ("USTECm", "Manana_06_12"),
    ("USTECm", "Noche_18_00"),
    ("US500m", "Noche_18_00"),
    ("EURUSDm", "Manana_06_12"),
]


def _lima_slot(utc_str: str) -> str:
    dt = datetime.fromisoformat(utc_str.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    h = (dt - timedelta(hours=5)).hour
    if 0 <= h < 6:
        return "Madrugada_00_06"
    if 6 <= h < 12:
        return "Manana_06_12"
    if 12 <= h < 18:
        return "Tarde_12_18"
    return "Noche_18_00"


def _load_m5(sym: str) -> list[dict[str, Any]]:
    rows = []
    with (HIST_DIR / f"{sym}_M5.csv").open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            rows.append({
                "time_utc": r["time_utc"],
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
            })
    return rows


def _run_slice(bars: list[dict[str, Any]], start: int, end: int, target_slot: str, cost_r: float) -> list[float]:
    trades: list[float] = []
    i = max(25, start)
    while i < min(end, len(bars) - 25):
        if _lima_slot(bars[i]["time_utc"]) != target_slot:
            i += 1
            continue
        hi20 = max(b["high"] for b in bars[i - 20 : i])
        lo20 = min(b["low"] for b in bars[i - 20 : i])
        c0, c5 = bars[i]["close"], bars[i - 5]["close"]
        atr = float(np.mean([b["high"] - b["low"] for b in bars[i - 14 : i + 1]]))
        direction = 1 if (c0 > hi20 and c0 > c5) else (-1 if (c0 < lo20 and c0 < c5) else 0)
        if direction == 0 or atr <= 0:
            i += 1
            continue

        entry = bars[i + 1]["open"]
        sl_dist = max(atr * 1.5, entry * 0.0005)
        sl = entry - sl_dist if direction == 1 else entry + sl_dist
        tp = entry + 2.0 * sl_dist if direction == 1 else entry - 2.0 * sl_dist

        pnl_r = None
        exit_idx = i + 1
        for k in range(i + 1, min(i + 25, end)):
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
            pnl_r = ((bars[min(i + 24, end - 1)]["close"] - entry) * direction / sl_dist) - cost_r
            exit_idx = min(i + 24, end - 1)
        trades.append(pnl_r)
        i = exit_idx + 1
    return trades


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _mc_stats(arr: np.ndarray, rng: np.random.Generator) -> dict[str, float]:
    if len(arr) < 10:
        return {"mc_p05_r": -999.0, "mc_p50_r": -999.0, "mc_dd_p95_r": 999.0}
    finals, dds = [], []
    n_blocks = max(1, len(arr) // 10)
    for _ in range(500):
        idx_b = rng.integers(0, max(1, len(arr) - 9), size=n_blocks)
        sample = np.concatenate([arr[b : b + 10] for b in idx_b])[: len(arr)]
        eq = np.cumsum(sample)
        dd = np.max(np.maximum.accumulate(eq) - eq)
        finals.append(float(np.sum(sample)))
        dds.append(float(dd))
    return {
        "mc_p05_r": round(float(np.percentile(finals, 5)), 2),
        "mc_p50_r": round(float(np.percentile(finals, 50)), 2),
        "mc_dd_p95_r": round(float(np.percentile(dds, 95)), 2),
    }


def main() -> None:
    rng = np.random.default_rng(42)
    results: list[dict[str, Any]] = []
    portfolio_trades: list[float] = []

    for sym, slot in CANDIDATES:
        bars = _load_m5(sym)
        n = len(bars)
        # 3 expanding Walk-Forward OOS folds (40-60%, 60-80%, 80-100%)
        folds = [(int(n * 0.4), int(n * 0.6)), (int(n * 0.6), int(n * 0.8)), (int(n * 0.8), n)]
        wf_05 = []
        fold_details = []
        for fi, (s, e) in enumerate(folds, 1):
            tr = _run_slice(bars, s, e, slot, 0.05)
            wf_05.extend(tr)
            fold_details.append({"fold": fi, "trades": len(tr), "net_r": round(float(sum(tr)), 2), "exp_r": round(float(np.mean(tr)) if tr else 0.0, 4)})

        wf_08 = _run_slice(bars, int(n * 0.4), n, slot, 0.08)
        wf_10 = _run_slice(bars, int(n * 0.4), n, slot, 0.10)

        arr = np.array(wf_05)
        portfolio_trades.extend(wf_05)
        exp_r = float(np.mean(arr)) if len(arr) else 0.0
        std_r = float(np.std(arr, ddof=1)) if len(arr) > 1 else 1.0
        t_stat = exp_r / (std_r / math.sqrt(max(1, len(arr))))
        p_one_sided = max(1e-12, 1.0 - _norm_cdf(t_stat))
        p_bonf = min(1.0, p_one_sided * 28.0)  # 28 hypotheses tested originally
        mc = _mc_stats(arr, rng)
        exp_08 = float(np.mean(wf_08)) if wf_08 else 0.0

        verdict = "APPROVED_FOR_SHADOW" if (p_bonf < 0.05 and mc["mc_p05_r"] > 0 and exp_08 > 0.03) else "FAIL"
        results.append({
            "symbol": sym,
            "slot": slot,
            "wf_trades_total": len(arr),
            "wf_net_r_0.05": round(float(np.sum(arr)), 2),
            "wf_exp_r_0.05": round(exp_r, 4),
            "wf_exp_r_0.08": round(exp_08, 4),
            "wf_exp_r_0.10": round(float(np.mean(wf_10)) if wf_10 else 0.0, 4),
            "p_value_raw": round(p_one_sided, 6),
            "p_value_bonferroni_28": round(p_bonf, 6),
            "monte_carlo": mc,
            "folds": fold_details,
            "verdict": verdict,
        })

    # Benjamini-Hochberg FDR across 28 hypotheses (using our 5 top p-values)
    results.sort(key=lambda r: r["p_value_raw"])
    for rank, r in enumerate(results, 1):
        r["p_value_fdr_28"] = round(min(1.0, r["p_value_raw"] * 28.0 / rank), 6)

    port_arr = np.array(portfolio_trades)
    port_mc = _mc_stats(port_arr, rng)
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "candidates": results,
        "portfolio_combined": {
            "trades": len(port_arr),
            "net_r": round(float(np.sum(port_arr)), 2),
            "exp_r": round(float(np.mean(port_arr)), 4),
            "monte_carlo": port_mc,
        },
        "approved_count": sum(1 for r in results if r["verdict"] == "APPROVED_FOR_SHADOW"),
    }
    OUT_REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"approved": report["approved_count"], "portfolio_net_r": report["portfolio_combined"]["net_r"], "portfolio_mc_p05": port_mc["mc_p05_r"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
