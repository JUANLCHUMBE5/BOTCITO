"""Fase 9: Trailing + Horizon Grid (Validation-selected) & Calibrated ML Brier Analysis.

Strictly offline, read-only on `data/historical/v1/*.csv`.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss
from sklearn.preprocessing import StandardScaler

from scripts.fase8_structural_and_horizon_ablation import (
    SYMBOLS,
    _block_bootstrap_mc,
    _extract_signals,
    _metrics,
)

HIST_DIR = Path("data/historical/v1")
LIMA_TZ = timezone(timedelta(hours=-5))


def _lima_slot(dt_utc: Any) -> str:
    h = dt_utc.astimezone(LIMA_TZ).hour
    if 0 <= h < 6:
        return "Madrugada"
    if 6 <= h < 12:
        return "Mañana"
    if 12 <= h < 18:
        return "Tarde"
    return "Noche"


def _sim_trail(
    m5: list[dict[str, Any]],
    i: int,
    sig_dir: str,
    sl_dist: float,
    act_r: float,
    trail_dist_r: float,
    tp_r: float,
    max_bars: int,
) -> float:
    entry = m5[i]["c"]
    n = len(m5)
    cur_sl_r = -1.0
    peak_mfe_r = 0.0
    end_j = min(i + max_bars, n - 1)
    for j in range(i + 1, end_j + 1):
        fb = m5[j]
        if sig_dir == "BUY":
            bar_low_r = (fb["l"] - entry) / sl_dist
            bar_high_r = (fb["h"] - entry) / sl_dist
        else:
            bar_low_r = (entry - fb["h"]) / sl_dist
            bar_high_r = (entry - fb["l"]) / sl_dist

        if bar_low_r <= cur_sl_r:
            return cur_sl_r - 0.05
        if bar_high_r >= tp_r:
            return tp_r - 0.05

        peak_mfe_r = max(peak_mfe_r, bar_high_r)
        if peak_mfe_r >= act_r:
            cur_sl_r = max(cur_sl_r, peak_mfe_r - trail_dist_r)

    exit_c = m5[end_j]["c"]
    raw_r = ((exit_c - entry) / sl_dist) if sig_dir == "BUY" else ((entry - exit_c) / sl_dist)
    return raw_r - 0.05


def main() -> None:
    all_sigs: list[dict[str, Any]] = []
    for sym in SYMBOLS:
        all_sigs.extend(_extract_signals(sym))

    tr_sigs = [s for s in all_sigs if s["frac"] < 0.50]
    va_sigs = [s for s in all_sigs if 0.50 <= s["frac"] < 0.70]
    oos_sigs = [s for s in all_sigs if s["frac"] >= 0.70]

    # P1 & P2: Grid search trailing activation x horizon on Validation (50-70%)
    best_cfg = (1.0, 24)
    best_val_exp = -999.0
    val_grid = {}
    for act_r in (0.75, 1.0, 1.5, 2.0):
        for mb in (24, 48, 72):
            rs = [_sim_trail(s["m5"], s["i"], s["sig_dir"], s["sl_dist"], act_r, 1.0, 4.0, mb) for s in va_sigs]
            m = _metrics(rs)
            val_grid[f"act_{act_r}_mb_{mb}"] = m
            if m["exp_r"] > best_val_exp:
                best_val_exp = m["exp_r"]
                best_cfg = (act_r, mb)

    # Evaluate selected config once on OOS (70-100%)
    act_sel, mb_sel = best_cfg
    oos_rs = [_sim_trail(s["m5"], s["i"], s["sig_dir"], s["sl_dist"], act_sel, 1.0, 4.0, mb_sel) for s in oos_sigs]
    oos_summary = {**_metrics(oos_rs), "mc": _block_bootstrap_mc(oos_rs)}

    # P4: 7 markets x 4 Lima slots on OOS
    by_sym_slot: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for s, r in zip(oos_sigs, oos_rs):
        slot = _lima_slot(s["m5"][s["i"]]["dt"])
        by_sym_slot[s["sym"]][slot].append(r)
    matrix_28 = {
        sym: {slot: {"n": len(v), "net_r": round(sum(v), 2)} for slot, v in slots.items()}
        for sym, slots in by_sym_slot.items()
    }

    # P6: Brier Score calibration comparison
    y_tr = np.array([1 if _sim_trail(s["m5"], s["i"], s["sig_dir"], s["sl_dist"], act_sel, 1.0, 4.0, mb_sel) > 0 else 0 for s in tr_sigs])
    y_oos = np.array([1 if r > 0 else 0 for r in oos_rs])

    sc = StandardScaler()
    X_tr = sc.fit_transform(np.array([s["features"] for s in tr_sigs]))
    X_oos = sc.transform(np.array([s["features"] for s in oos_sigs]))

    lr_bal = LogisticRegression(max_iter=500, class_weight="balanced", random_state=42).fit(X_tr, y_tr)
    lr_cal = LogisticRegression(max_iter=500, class_weight=None, random_state=42).fit(X_tr, y_tr)
    gb_cal = HistGradientBoostingClassifier(max_iter=100, max_depth=4, learning_rate=0.05, random_state=42).fit(X_tr, y_tr)

    const_p = np.full_like(y_oos, float(np.mean(y_tr)), dtype=float)
    brier_cmp = {
        "brier_constant": round(float(brier_score_loss(y_oos, const_p)), 4),
        "brier_lr_balanced_uncalibrated": round(float(brier_score_loss(y_oos, lr_bal.predict_proba(X_oos)[:, 1])), 4),
        "brier_lr_calibrated": round(float(brier_score_loss(y_oos, lr_cal.predict_proba(X_oos)[:, 1])), 4),
        "brier_hist_gbdt_calibrated": round(float(brier_score_loss(y_oos, gb_cal.predict_proba(X_oos)[:, 1])), 4),
    }

    report = {
        "val_selected_config": {"act_r": act_sel, "max_bars": mb_sel, "val_exp_r": best_val_exp},
        "oos_selected_summary": oos_summary,
        "brier_calibration_comparison": brier_cmp,
        "matrix_28_oos": matrix_28,
    }
    (HIST_DIR / "fase9_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"val_selected": report["val_selected_config"], "oos": oos_summary, "brier": brier_cmp}, ensure_ascii=False))


if __name__ == "__main__":
    main()
