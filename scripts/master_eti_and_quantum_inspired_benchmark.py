"""Master Intelligence Benchmark:
1. Hyperliquid 27,813 fills reconstruction & account quality classification.
2. Quantum-Inspired Fidelity Kernel (4 & 8 qubits/features, classical simulation) vs Classic ML.
3. Economic Capital Simulation ($50, $100, $200, $500 vs $10/$20/$25/$50 per 6h slot).
"""

from __future__ import annotations

import csv
import json
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss
from sklearn.preprocessing import StandardScaler

HL_PATH = Path("data/external/normalized/hyperliquid_fills_v1.csv")
DS_PATH = Path("data/historical/v1/meta_labeling_dataset_v1.csv")
OUT_PATH = Path("data/historical/v1/master_intelligence_report.json")

FEATURE_COLS = [
    "h4_trend", "h1_trend", "htf_aligned", "er_10",
    "atr_pct", "rsi_14", "body_to_atr", "lima_slot_id",
    "direction_num", "spread_points",
]


def analyze_hyperliquid() -> dict[str, Any]:
    by_acct: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"fills": 0, "btc_fills": 0, "close_events": 0, "wins": 0, "gross_w": 0.0, "gross_l": 0.0, "net_pnl": 0.0, "fees": 0.0}
    )
    with HL_PATH.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            a = by_acct[r["trader_anon_id"]]
            a["fills"] += 1
            if str(r["coin"]).upper() == "BTC":
                a["btc_fills"] += 1
            cpnl = float(r["closed_pnl"] or 0.0)
            fee = float(r["fee"] or 0.0)
            a["fees"] += fee
            a["net_pnl"] += cpnl
            if abs(cpnl) > 1e-12:
                a["close_events"] += 1
                if cpnl > 0:
                    a["wins"] += 1
                    a["gross_w"] += cpnl
                else:
                    a["gross_l"] += abs(cpnl)

    imitation_candidates, harmful_or_losing, insufficient = 0, 0, 0
    for a in by_acct.values():
        pf = (a["gross_w"] / a["gross_l"]) if a["gross_l"] > 0 else (99.0 if a["gross_w"] > 0 else 0.0)
        if a["close_events"] < 50:
            insufficient += 1
        elif pf > 1.05 and a["net_pnl"] > 0:
            imitation_candidates += 1
        else:
            harmful_or_losing += 1

    return {
        "accounts_total": len(by_acct),
        "total_fills": sum(a["fills"] for a in by_acct.values()),
        "btc_fills": sum(a["btc_fills"] for a in by_acct.values()),
        "close_events": sum(a["close_events"] for a in by_acct.values()),
        "imitation_candidates": imitation_candidates,
        "harmful_or_losing": harmful_or_losing,
        "insufficient_data": insufficient,
    }


def _quantum_fidelity_kernel(X: np.ndarray, landmarks: np.ndarray) -> np.ndarray:
    """Classical simulation of angle-encoding quantum state fidelity: prod_k cos^2((x_k - l_k)/2)."""
    diff = (X[:, None, :] - landmarks[None, :, :]) * 0.5
    return np.prod(np.cos(diff) ** 2, axis=2)


def benchmark_quantum_inspired_vs_classic() -> dict[str, Any]:
    rows = list(csv.DictReader(DS_PATH.open("r", encoding="utf-8")))
    tr = [r for r in rows if float(r["frac_pos"]) < 0.50]
    te = [r for r in rows if float(r["frac_pos"]) >= 0.70]

    X_tr = np.array([[float(r[c]) for c in FEATURE_COLS] for r in tr], dtype=float)
    y_tr = np.array([int(r["label"]) for r in tr], dtype=int)
    X_te = np.array([[float(r[c]) for c in FEATURE_COLS] for r in te], dtype=float)
    y_te = np.array([int(r["label"]) for r in te], dtype=int)

    sc = StandardScaler()
    X_tr_s = sc.fit_transform(X_tr)
    X_te_s = sc.transform(X_te)

    const_p = np.full_like(y_te, float(np.mean(y_tr)), dtype=float)
    results: dict[str, Any] = {
        "constant_predictor": {"brier": round(float(brier_score_loss(y_te, const_p)), 4)}
    }

    t0 = time.perf_counter()
    lr = LogisticRegression(max_iter=500, random_state=42).fit(X_tr_s, y_tr)
    t_lr_train = (time.perf_counter() - t0) * 1000.0
    t0 = time.perf_counter()
    p_lr = lr.predict_proba(X_te_s)[:, 1]
    t_lr_inf = (time.perf_counter() - t0) * 1000.0
    results["classic_logistic_regression"] = {
        "brier": round(float(brier_score_loss(y_te, p_lr)), 4),
        "train_ms": round(t_lr_train, 2),
        "infer_ms": round(t_lr_inf, 2),
    }

    t0 = time.perf_counter()
    gb = HistGradientBoostingClassifier(max_iter=100, max_depth=4, learning_rate=0.05, random_state=42).fit(X_tr_s, y_tr)
    t_gb_train = (time.perf_counter() - t0) * 1000.0
    t0 = time.perf_counter()
    p_gb = gb.predict_proba(X_te_s)[:, 1]
    t_gb_inf = (time.perf_counter() - t0) * 1000.0
    results["classic_hist_gbdt"] = {
        "brier": round(float(brier_score_loss(y_te, p_gb)), 4),
        "train_ms": round(t_gb_train, 2),
        "infer_ms": round(t_gb_inf, 2),
    }

    rng = np.random.default_rng(42)
    lm_idx = rng.choice(len(X_tr_s), size=min(64, len(X_tr_s)), replace=False)
    for n_q in (4, 8):
        t0 = time.perf_counter()
        K_tr = _quantum_fidelity_kernel(X_tr_s[:, :n_q], X_tr_s[lm_idx, :n_q])
        qk_lr = LogisticRegression(max_iter=500, random_state=42).fit(K_tr, y_tr)
        t_q_train = (time.perf_counter() - t0) * 1000.0
        t0 = time.perf_counter()
        K_te = _quantum_fidelity_kernel(X_te_s[:, :n_q], X_tr_s[lm_idx, :n_q])
        p_q = qk_lr.predict_proba(K_te)[:, 1]
        t_q_inf = (time.perf_counter() - t0) * 1000.0
        results[f"quantum_inspired_kernel_{n_q}q"] = {
            "note": "Classical simulation of angle-encoding fidelity kernel",
            "brier": round(float(brier_score_loss(y_te, p_q)), 4),
            "train_ms": round(t_q_train, 2),
            "infer_ms": round(t_q_inf, 2),
        }

    return results


def economic_simulation() -> dict[str, Any]:
    capitals = (50.0, 100.0, 200.0, 500.0)
    targets = (10.0, 20.0, 25.0, 50.0)
    grid: dict[str, Any] = {}
    for cap in capitals:
        row: dict[str, Any] = {}
        for tgt in targets:
            slot_pct = round(tgt * 100.0 / cap, 1)
            daily_pct = round(slot_pct * 4.0, 1)
            status = "NO_VIABLE" if slot_pct > 10.0 else "ASPIRATIONAL_HIGH_RISK"
            row[f"${int(tgt)}_slot"] = {"slot_pct": slot_pct, "daily_4slots_pct": daily_pct, "status": status}
        grid[f"${int(cap)}"] = row
    return grid


def main() -> None:
    report = {
        "hyperliquid_reconstruction": analyze_hyperliquid(),
        "quantum_inspired_vs_classic": benchmark_quantum_inspired_vs_classic(),
        "economic_capital_simulation": economic_simulation(),
    }
    OUT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
