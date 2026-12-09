"""Fase 8: Structural Management, Time Horizon Ablation, Brier Baseline & Block-Bootstrap Monte Carlo.

Strictly offline, read-only on `data/historical/v1/*.csv`.
Uses strict closed-bar HTF causality: htf_open_dt + timedelta(hours=1/4) <= m5_open_dt.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss
from sklearn.preprocessing import StandardScaler

SYMBOLS = ("XAUUSDm", "USTECm", "US500m", "US30m", "EURUSDm", "EURJPYm", "BTCUSDTm")
HIST_DIR = Path("data/historical/v1")
FEATURE_COLS = ["h4_trend", "h1_trend", "htf_aligned", "er_10", "atr_pct", "rsi_14", "body_to_atr", "direction_num", "spread_points"]


def _load_csv(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            rows.append(
                {
                    "dt": datetime.fromisoformat(r["time_utc"]),
                    "o": float(r["open"]),
                    "h": float(r["high"]),
                    "l": float(r["low"]),
                    "c": float(r["close"]),
                    "sp": int(r["spread"]),
                }
            )
    return rows


def _efficiency_ratio(closes: list[float], end_idx: int, period: int = 10) -> float:
    if end_idx < period:
        return 0.0
    net = abs(closes[end_idx] - closes[end_idx - period])
    vol = sum(abs(closes[k] - closes[k - 1]) for k in range(end_idx - period + 1, end_idx + 1))
    return min(1.0, net / vol) if vol > 1e-12 else 0.0


def _rsi(closes: list[float], end_idx: int, period: int = 14) -> float:
    if end_idx < period:
        return 50.0
    gains = sum(max(0.0, closes[k] - closes[k - 1]) for k in range(end_idx - period + 1, end_idx + 1))
    losses = sum(max(0.0, closes[k - 1] - closes[k]) for k in range(end_idx - period + 1, end_idx + 1))
    if losses <= 1e-12:
        return 100.0
    return 100.0 - (100.0 / (1.0 + (gains / losses)))


def _htf_closed_trends(rows: list[dict[str, Any]], hours: int) -> list[tuple[datetime, int]]:
    closes = [r["c"] for r in rows]
    delta = timedelta(hours=hours)
    out: list[tuple[datetime, int]] = []
    for i, r in enumerate(rows):
        close_dt = r["dt"] + delta
        if i < 20:
            out.append((close_dt, 0))
        else:
            ef = sum(closes[i - 7 : i + 1]) / 8.0
            es = sum(closes[i - 20 : i + 1]) / 21.0
            out.append((close_dt, 1 if ef >= es else -1))
    return out


def _simulate_exit(
    m5: list[dict[str, Any]],
    i: int,
    sig_dir: str,
    sl_dist: float,
    tp_r: float,
    max_bars: int,
    be_at_1r: bool = False,
    trail_1r: bool = False,
) -> tuple[float, int]:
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

        # Conservative intrabar order: check SL before TP
        if bar_low_r <= cur_sl_r:
            return cur_sl_r - 0.05, j
        if bar_high_r >= tp_r:
            return tp_r - 0.05, j

        peak_mfe_r = max(peak_mfe_r, bar_high_r)
        if trail_1r and peak_mfe_r >= 1.0:
            cur_sl_r = max(cur_sl_r, peak_mfe_r - 1.0)
        elif be_at_1r and peak_mfe_r >= 1.0:
            cur_sl_r = max(cur_sl_r, 0.0)

    exit_c = m5[end_j]["c"]
    raw_r = ((exit_c - entry) / sl_dist) if sig_dir == "BUY" else ((entry - exit_c) / sl_dist)
    return raw_r - 0.05, end_j


def _extract_signals(sym: str) -> list[dict[str, Any]]:
    m5 = _load_csv(HIST_DIR / f"{sym}_M5.csv")
    h1 = _htf_closed_trends(_load_csv(HIST_DIR / f"{sym}_H1.csv"), 1)
    h4 = _htf_closed_trends(_load_csv(HIST_DIR / f"{sym}_H4.csv"), 4)
    closes = [r["c"] for r in m5]
    n = len(m5)
    h1_i, h4_i = 0, 0
    sigs: list[dict[str, Any]] = []
    i = 20
    while i < n - 150:
        bar, prev = m5[i], m5[i - 1]
        while h1_i + 1 < len(h1) and h1[h1_i + 1][0] <= bar["dt"]:
            h1_i += 1
        while h4_i + 1 < len(h4) and h4[h4_i + 1][0] <= bar["dt"]:
            h4_i += 1
        win_h = max(m5[k]["h"] for k in range(i - 15, i - 3))
        win_l = min(m5[k]["l"] for k in range(i - 15, i - 3))
        atr = sum(m5[k]["h"] - m5[k]["l"] for k in range(i - 14, i)) / 14.0
        if atr <= 1e-12:
            i += 1
            continue
        er = _efficiency_ratio(closes, i, 10)
        sig_dir = None
        if bar["c"] > win_h and prev["c"] <= win_h:
            swept = min(m5[k]["l"] for k in range(i - 3, i)) < win_l
            if (swept or er >= 0.35) and (bar["c"] - bar["o"]) > 0.5 * atr:
                sig_dir = "BUY"
        elif bar["c"] < win_l and prev["c"] >= win_l:
            swept = max(m5[k]["h"] for k in range(i - 3, i)) > win_h
            if (swept or er >= 0.35) and (bar["o"] - bar["c"]) > 0.5 * atr:
                sig_dir = "SELL"
        if sig_dir is None:
            i += 1
            continue
        h4_t = h4[h4_i][1] if h4 else 0
        h1_t = h1[h1_i][1] if h1 else 0
        dnum = 1 if sig_dir == "BUY" else -1
        sigs.append(
            {
                "sym": sym,
                "m5": m5,
                "i": i,
                "sig_dir": sig_dir,
                "sl_dist": max(atr * 1.2, 1e-9),
                "frac": i / n,
                "features": [
                    h4_t,
                    h1_t,
                    1 if (h4_t == dnum and h1_t == dnum) else 0,
                    er,
                    atr / max(bar["c"], 1e-9),
                    _rsi(closes, i, 14),
                    abs(bar["c"] - bar["o"]) / atr,
                    dnum,
                    bar["sp"],
                ],
            }
        )
        i += 12  # non-overlapping minimum spacing
    return sigs


def _metrics(rs: list[float]) -> dict[str, Any]:
    if not rs:
        return {"trades": 0, "wr_pct": 0.0, "net_r": 0.0, "exp_r": 0.0, "pf": 0.0, "max_dd_r": 0.0}
    wins = sum(1 for r in rs if r > 0)
    gw = sum(r for r in rs if r > 0)
    gl = abs(sum(r for r in rs if r < 0))
    eq, peak, dd = 0.0, 0.0, 0.0
    for r in rs:
        eq += r
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    return {
        "trades": len(rs),
        "wr_pct": round(wins * 100.0 / len(rs), 1),
        "net_r": round(sum(rs), 2),
        "exp_r": round(sum(rs) / len(rs), 4),
        "pf": round(gw / gl, 2) if gl > 0 else 0.0,
        "max_dd_r": round(dd, 2),
    }


def _block_bootstrap_mc(rs: list[float], n_sim: int = 500, block_size: int = 10) -> dict[str, Any]:
    if len(rs) < 20:
        return {"p05_net_r": 0.0, "p50_net_r": 0.0, "p95_net_r": 0.0, "status": "INSUFFICIENT_EVIDENCE"}
    rng = np.random.default_rng(42)
    arr = np.array(rs, dtype=float)
    n = len(arr)
    n_blocks = max(1, n // block_size)
    nets = []
    for _ in range(n_sim):
        starts = rng.integers(0, max(1, n - block_size + 1), size=n_blocks)
        sample = np.concatenate([arr[s : s + block_size] for s in starts])[:n]
        nets.append(float(np.sum(sample)))
    p05, p50, p95 = np.percentile(nets, [5, 50, 95])
    exp_r = float(np.mean(arr))
    status = "PASS" if (p05 > 0.0 and exp_r > 0.0) else "FAIL"
    return {"p05_net_r": round(float(p05), 2), "p50_net_r": round(float(p50), 2), "p95_net_r": round(float(p95), 2), "status": status}


def main() -> None:
    all_sigs: list[dict[str, Any]] = []
    for sym in SYMBOLS:
        all_sigs.extend(_extract_signals(sym))

    oos_sigs = [s for s in all_sigs if s["frac"] >= 0.70]

    # P2: Structural Management Ablation (2h = 24 bars)
    mgmt_configs = [
        ("fixed_1_2", 2.0, 24, False, False),
        ("fixed_1_3", 3.0, 24, False, False),
        ("fixed_1_4", 4.0, 24, False, False),
        ("be_at_1r_tp3", 3.0, 24, True, False),
        ("trail_1r_after_1r", 4.0, 24, False, True),
    ]
    p2_mgmt = {}
    for name, tp_r, mb, be, tr in mgmt_configs:
        rs = [_simulate_exit(s["m5"], s["i"], s["sig_dir"], s["sl_dist"], tp_r, mb, be, tr)[0] for s in oos_sigs]
        p2_mgmt[name] = {**_metrics(rs), "mc": _block_bootstrap_mc(rs)}

    # P3: Time Horizon Ablation on fixed_1_3
    p3_horizons = {}
    for label, mb in [("1h_12b", 12), ("2h_24b", 24), ("4h_48b", 48), ("6h_72b", 72), ("12h_144b", 144)]:
        rs = [_simulate_exit(s["m5"], s["i"], s["sig_dir"], s["sl_dist"], 3.0, mb, False, False)[0] for s in oos_sigs]
        p3_horizons[label] = {**_metrics(rs), "mc": _block_bootstrap_mc(rs)}

    # P5: Brier constant baseline vs Logistic Regression with validation-selected threshold
    tr_sigs = [s for s in all_sigs if s["frac"] < 0.50]
    va_sigs = [s for s in all_sigs if 0.50 <= s["frac"] < 0.70]
    y_tr = np.array([1 if _simulate_exit(s["m5"], s["i"], s["sig_dir"], s["sl_dist"], 3.0, 72)[0] > 0 else 0 for s in tr_sigs])
    r_va = np.array([_simulate_exit(s["m5"], s["i"], s["sig_dir"], s["sl_dist"], 3.0, 72)[0] for s in va_sigs])
    r_oos = np.array([_simulate_exit(s["m5"], s["i"], s["sig_dir"], s["sl_dist"], 3.0, 72)[0] for s in oos_sigs])
    y_oos = (r_oos > 0).astype(int)

    sc = StandardScaler()
    X_tr = sc.fit_transform(np.array([s["features"] for s in tr_sigs]))
    X_va = sc.transform(np.array([s["features"] for s in va_sigs]))
    X_oos = sc.transform(np.array([s["features"] for s in oos_sigs]))

    lr = LogisticRegression(max_iter=500, class_weight="balanced", random_state=42).fit(X_tr, y_tr)
    p_va = lr.predict_proba(X_va)[:, 1]
    p_oos = lr.predict_proba(X_oos)[:, 1]

    best_tau, best_exp = 0.50, -999.0
    for tau in [0.40, 0.45, 0.50, 0.55, 0.60]:
        sub = r_va[p_va >= tau]
        if len(sub) >= 100 and float(np.mean(sub)) > best_exp:
            best_exp, best_tau = float(np.mean(sub)), tau

    const_p = np.full_like(y_oos, float(np.mean(y_tr)), dtype=float)
    sel_oos = r_oos[p_oos >= best_tau].tolist()

    report = {
        "total_signals": len(all_sigs),
        "oos_signals": len(oos_sigs),
        "p2_structural_ablation_oos": p2_mgmt,
        "p3_horizon_ablation_oos": p3_horizons,
        "p5_brier_and_threshold_oos": {
            "brier_constant": round(float(brier_score_loss(y_oos, const_p)), 4),
            "brier_lr": round(float(brier_score_loss(y_oos, p_oos)), 4),
            "val_selected_tau": best_tau,
            "filtered_oos": {**_metrics(sel_oos), "mc": _block_bootstrap_mc(sel_oos)},
        },
    }
    (HIST_DIR / "fase8_structural_ablation_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
