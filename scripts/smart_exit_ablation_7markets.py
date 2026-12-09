"""Causal Ablation of Smart Exit & Patience Strategies vs Champion across 7 Markets (OOS 70-100%, up to 6h)."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

HIST_DIR = Path("data/historical/v1")
OUT_REPORT = HIST_DIR / "smart_exit_ablation_report.json"
MARKETS = ["XAUUSDm", "USTECm", "US500m", "US30m", "EURUSDm", "EURJPYm", "BTCUSDTm"]
MODES = ["champion_baseline", "smart_be_plus_patient", "partial_and_runner", "adaptive_4state_choch"]


def _load_m5(sym: str) -> list[dict[str, float]]:
    rows = []
    with (HIST_DIR / f"{sym}_M5.csv").open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            rows.append({
                "o": float(r["open"]),
                "h": float(r["high"]),
                "l": float(r["low"]),
                "c": float(r["close"]),
            })
    return rows


def _sim_trade(bars: list[dict[str, float]], idx: int, direction: int, sl_dist: float, mode: str, cost_r: float) -> dict[str, Any]:
    entry = bars[idx + 1]["o"]
    sl = entry - sl_dist if direction == 1 else entry + sl_dist  # never widened
    tp_mult = 3.0 if mode == "champion_baseline" else 4.0
    tp = entry + tp_mult * sl_dist if direction == 1 else entry - tp_mult * sl_dist

    mfe_r = 0.0
    mae_r = 0.0
    partial_taken = False
    partial_r = 0.0
    rem_weight = 1.0
    recovered = False
    dipped_after_gain = False

    max_k = min(idx + 73, len(bars))  # up to 6h (72 M5 bars)
    exit_k = max_k - 1
    pnl_r = None

    for k in range(idx + 1, max_k):
        hi, lo, cl = bars[k]["h"], bars[k]["l"], bars[k]["c"]
        fav = ((hi - entry) if direction == 1 else (entry - lo)) / sl_dist
        adv = ((entry - lo) if direction == 1 else (hi - entry)) / sl_dist
        mfe_r = max(mfe_r, fav)
        mae_r = max(mae_r, adv)
        cur_r = ((cl - entry) * direction) / sl_dist
        if mfe_r >= 0.8 and cur_r < 0.2:
            dipped_after_gain = True
        if dipped_after_gain and cur_r >= 1.0:
            recovered = True

        # Check SL/TP intrabar (conservative SL first)
        hit_sl = (lo <= sl) if direction == 1 else (hi >= sl)
        hit_tp = (hi >= tp) if direction == 1 else (lo <= tp)
        if hit_sl:
            pnl_r = partial_r + rem_weight * (((sl - entry) * direction / sl_dist) - cost_r)
            exit_k = k
            break
        if hit_tp:
            pnl_r = partial_r + rem_weight * (tp_mult - cost_r)
            exit_k = k
            break

        # Exit management on closed bar k (never widens SL)
        if mode == "champion_baseline":
            if cur_r >= 1.1:
                be = entry + direction * 0.02 * sl_dist
                sl = max(sl, be) if direction == 1 else min(sl, be)
            if mfe_r >= 1.8:
                lock = entry + direction * (0.5 * mfe_r) * sl_dist
                sl = max(sl, lock) if direction == 1 else min(sl, lock)
        elif mode == "smart_be_plus_patient":
            if cur_r >= 1.2:
                be_plus = entry + direction * 0.10 * sl_dist
                sl = max(sl, be_plus) if direction == 1 else min(sl, be_plus)
            if mfe_r >= 2.0:
                atr_local = float(np.mean([bars[j]["h"] - bars[j]["l"] for j in range(max(0, k - 13), k + 1)]))
                trail = (cl - 1.8 * atr_local) if direction == 1 else (cl + 1.8 * atr_local)
                sl = max(sl, trail) if direction == 1 else min(sl, trail)
        elif mode == "partial_and_runner":
            if not partial_taken and fav >= 1.5:
                partial_taken = True
                partial_r = 0.5 * (1.5 - cost_r)
                rem_weight = 0.5
                be_plus = entry + direction * 0.05 * sl_dist
                sl = max(sl, be_plus) if direction == 1 else min(sl, be_plus)
            if partial_taken and mfe_r >= 2.2:
                lock = entry + direction * (0.55 * mfe_r) * sl_dist
                sl = max(sl, lock) if direction == 1 else min(sl, lock)
        elif mode == "adaptive_4state_choch":
            if not partial_taken and fav >= 1.5:
                partial_taken = True
                partial_r = 0.5 * (1.5 - cost_r)
                rem_weight = 0.5
                be_plus = entry + direction * 0.05 * sl_dist
                sl = max(sl, be_plus) if direction == 1 else min(sl, be_plus)
            # CHoCH contrario en M5 solo si ya estamos en >= 1.0R
            if k >= idx + 5 and cur_r >= 1.0:
                prev3_lo = min(bars[j]["l"] for j in range(k - 3, k))
                prev3_hi = max(bars[j]["h"] for j in range(k - 3, k))
                choch_against = (cl < prev3_lo) if direction == 1 else (cl > prev3_hi)
                if choch_against:
                    pnl_r = partial_r + rem_weight * (cur_r - cost_r)
                    exit_k = k
                    break

    if pnl_r is None:
        end_c = bars[exit_k]["c"]
        pnl_r = partial_r + rem_weight * (((end_c - entry) * direction / sl_dist) - cost_r)

    return {
        "pnl_r": pnl_r,
        "mfe_r": mfe_r,
        "mae_r": mae_r,
        "dur_bars": exit_k - idx,
        "gain_to_loss": (mfe_r >= 0.8 and pnl_r < 0),
        "recovered": recovered,
        "exit_k": exit_k,
    }


def main() -> None:
    rng = np.random.default_rng(42)
    all_bars = {sym: _load_m5(sym) for sym in MARKETS}
    summary: dict[str, Any] = {}

    for mode in MODES:
        trades_all: list[dict[str, Any]] = []
        by_market: dict[str, Any] = {}
        for sym, bars in all_bars.items():
            start = int(len(bars) * 0.7)
            sym_tr: list[dict[str, Any]] = []
            i = max(25, start)
            while i < len(bars) - 75:
                hi20 = max(b["h"] for b in bars[i - 20 : i])
                lo20 = min(b["l"] for b in bars[i - 20 : i])
                c0, c5 = bars[i]["c"], bars[i - 5]["c"]
                atr = float(np.mean([b["h"] - b["l"] for b in bars[i - 14 : i + 1]]))
                direction = 1 if (c0 > hi20 and c0 > c5) else (-1 if (c0 < lo20 and c0 < c5) else 0)
                if direction == 0 or atr <= 0:
                    i += 1
                    continue
                sl_dist = max(atr * 1.5, bars[i + 1]["o"] * 0.0005)
                res = _sim_trade(bars, i, direction, sl_dist, mode, 0.05)
                sym_tr.append(res)
                trades_all.append(res)
                i = res["exit_k"] + 1
            arr_s = np.array([t["pnl_r"] for t in sym_tr])
            by_market[sym] = {
                "trades": len(arr_s),
                "net_r": round(float(np.sum(arr_s)), 2),
                "exp_r": round(float(np.mean(arr_s)) if len(arr_s) else 0.0, 4),
            }

        arr = np.array([t["pnl_r"] for t in trades_all])
        mfe_arr = np.array([t["mfe_r"] for t in trades_all])
        wins = arr[arr > 0]
        losses = arr[arr < 0]
        pf = float(np.sum(wins) / abs(np.sum(losses))) if len(losses) > 0 else 99.0
        eq = np.cumsum(arr)
        dd = float(np.max(np.maximum.accumulate(eq) - eq)) if len(arr) else 0.0

        mc_finals = []
        n_blocks = max(1, len(arr) // 10)
        for _ in range(500):
            idx_b = rng.integers(0, max(1, len(arr) - 9), size=n_blocks)
            sample = np.concatenate([arr[b : b + 10] for b in idx_b])[: len(arr)]
            mc_finals.append(float(np.sum(sample)))
        mc_p05 = float(np.percentile(mc_finals, 5))

        gain_to_loss_pct = float(np.mean([t["gain_to_loss"] for t in trades_all]) * 100.0)
        recovered_pct = float(np.mean([t["recovered"] for t in trades_all]) * 100.0)
        mfe_retained_pct = float((np.mean(arr) / max(float(np.mean(mfe_arr)), 1e-9)) * 100.0)

        summary[mode] = {
            "trades": len(arr),
            "net_r": round(float(np.sum(arr)), 2),
            "expectancy_r": round(float(np.mean(arr)), 4),
            "profit_factor": round(pf, 2),
            "max_dd_r": round(dd, 2),
            "mc_p05_r": round(mc_p05, 2),
            "mean_mfe_r": round(float(np.mean(mfe_arr)), 3),
            "mfe_retained_pct": round(mfe_retained_pct, 2),
            "gain_to_loss_pct": round(gain_to_loss_pct, 2),
            "recovered_after_dip_pct": round(recovered_pct, 2),
            "avg_duration_min": round(float(np.mean([t["dur_bars"] for t in trades_all]) * 5.0), 1),
            "verdict": "PASS" if (mc_p05 > 0 and float(np.mean(arr)) > 0.05) else "FAIL",
            "by_market": by_market,
        }

    OUT_REPORT.write_text(json.dumps({"generated_at_utc": datetime.now(timezone.utc).isoformat(), "results": summary}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: {"net_r": v["net_r"], "exp_r": v["expectancy_r"], "mc_p05": v["mc_p05_r"], "verdict": v["verdict"]} for k, v in summary.items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
