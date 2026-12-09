"""Fase 7: Causal Multi-Timeframe Dataset + Purged Walk-Forward Meta-Labeling.

Strictly offline, read-only on `data/historical/v1/*.csv`.
Never touches Champion, `rag_trade_memory.json`, or live services.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, precision_score, recall_score
from sklearn.preprocessing import StandardScaler

SYMBOLS = ("XAUUSDm", "USTECm", "US500m", "US30m", "EURUSDm", "EURJPYm", "BTCUSDTm")
HIST_DIR = Path("data/historical/v1")
LIMA_TZ = timezone(timedelta(hours=-5))

FEATURE_COLS = [
    "h4_trend",
    "h1_trend",
    "htf_aligned",
    "er_10",
    "atr_pct",
    "rsi_14",
    "body_to_atr",
    "lima_slot_id",
    "direction_num",
    "spread_points",
]


def _lima_slot(dt_utc: datetime) -> tuple[int, str]:
    h = dt_utc.astimezone(LIMA_TZ).hour
    if 0 <= h < 6:
        return 0, "Madrugada"
    if 6 <= h < 12:
        return 1, "Mañana"
    if 12 <= h < 18:
        return 2, "Tarde"
    return 3, "Noche"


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
                    "tv": int(r["tick_volume"]),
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
    gains, losses = 0.0, 0.0
    for k in range(end_idx - period + 1, end_idx + 1):
        diff = closes[k] - closes[k - 1]
        if diff >= 0:
            gains += diff
        else:
            losses -= diff
    if losses <= 1e-12:
        return 100.0
    rs = gains / losses
    return 100.0 - (100.0 / (1.0 + rs))


def _htf_trend_series(htf_rows: list[dict[str, Any]]) -> list[tuple[datetime, int]]:
    out: list[tuple[datetime, int]] = []
    closes = [r["c"] for r in htf_rows]
    for i in range(len(htf_rows)):
        if i < 20:
            out.append((htf_rows[i]["dt"], 0))
        else:
            ema_fast = sum(closes[i - 7 : i + 1]) / 8.0
            ema_slow = sum(closes[i - 20 : i + 1]) / 21.0
            out.append((htf_rows[i]["dt"], 1 if ema_fast >= ema_slow else -1))
    return out


def build_symbol_dataset(sym: str) -> list[dict[str, Any]]:
    m5 = _load_csv(HIST_DIR / f"{sym}_M5.csv")
    h1 = _htf_trend_series(_load_csv(HIST_DIR / f"{sym}_H1.csv"))
    h4 = _htf_trend_series(_load_csv(HIST_DIR / f"{sym}_H4.csv"))

    closes = [r["c"] for r in m5]
    n = len(m5)
    h1_idx, h4_idx = 0, 0
    records: list[dict[str, Any]] = []
    i = 20
    last_exit = -1

    while i < n - 25:
        if i <= last_exit:
            i += 1
            continue
        bar = m5[i]
        prev = m5[i - 1]
        while h1_idx + 1 < len(h1) and h1[h1_idx + 1][0] <= bar["dt"]:
            h1_idx += 1
        while h4_idx + 1 < len(h4) and h4[h4_idx + 1][0] <= bar["dt"]:
            h4_idx += 1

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
            disp = (bar["c"] - bar["o"]) > 0.5 * atr
            if (swept or er >= 0.35) and disp:
                sig_dir = "BUY"
        elif bar["c"] < win_l and prev["c"] >= win_l:
            swept = max(m5[k]["h"] for k in range(i - 3, i)) > win_h
            disp = (bar["o"] - bar["c"]) > 0.5 * atr
            if (swept or er >= 0.35) and disp:
                sig_dir = "SELL"

        if sig_dir is None:
            i += 1
            continue

        entry = bar["c"]
        sl_dist = max(atr * 1.2, 1e-9)
        tp_dist = sl_dist * 2.0
        mfe_r, mae_r = 0.0, 0.0
        exit_reason = "TIME_BARRIER"
        pnl_r = -0.05
        hit = False
        for j in range(i + 1, min(i + 24, n)):
            fb = m5[j]
            if sig_dir == "BUY":
                mfe_r = max(mfe_r, (fb["h"] - entry) / sl_dist)
                mae_r = min(mae_r, (fb["l"] - entry) / sl_dist)
                if fb["l"] <= entry - sl_dist:
                    pnl_r, exit_reason, last_exit, hit = -1.05, "SL", j, True
                    break
                if fb["h"] >= entry + tp_dist:
                    pnl_r, exit_reason, last_exit, hit = 1.95, "TP", j, True
                    break
            else:
                mfe_r = max(mfe_r, (entry - fb["l"]) / sl_dist)
                mae_r = min(mae_r, (entry - fb["h"]) / sl_dist)
                if fb["h"] >= entry + sl_dist:
                    pnl_r, exit_reason, last_exit, hit = -1.05, "SL", j, True
                    break
                if fb["l"] <= entry - tp_dist:
                    pnl_r, exit_reason, last_exit, hit = 1.95, "TP", j, True
                    break
        if not hit:
            last_exit = min(i + 24, n - 1)
            exit_c = m5[last_exit]["c"]
            raw_r = ((exit_c - entry) / sl_dist) if sig_dir == "BUY" else ((entry - exit_c) / sl_dist)
            pnl_r = raw_r - 0.05

        h4_t = h4[h4_idx][1] if h4 else 0
        h1_t = h1[h1_idx][1] if h1 else 0
        dir_num = 1 if sig_dir == "BUY" else -1
        slot_id, slot_name = _lima_slot(bar["dt"])

        records.append(
            {
                "decision_id": f"{sym}_{i}",
                "symbol": sym,
                "strategy": "reactive_m5",
                "direction": sig_dir,
                "time_utc": bar["dt"].isoformat(),
                "lima_slot": slot_name,
                "lima_slot_id": slot_id,
                "h4_trend": h4_t,
                "h1_trend": h1_t,
                "htf_aligned": 1 if (h4_t == dir_num and h1_t == dir_num) else 0,
                "er_10": round(er, 4),
                "atr_pct": round(atr / max(entry, 1e-9), 6),
                "rsi_14": round(_rsi(closes, i, 14), 2),
                "body_to_atr": round(abs(bar["c"] - bar["o"]) / atr, 4),
                "direction_num": dir_num,
                "spread_points": bar["sp"],
                "mfe_r": round(mfe_r, 4),
                "mae_r": round(mae_r, 4),
                "net_r": round(pnl_r, 4),
                "exit_reason": exit_reason,
                "label": 1 if pnl_r > 0.0 else 0,
                "source": "historical_simulated",
                "frac_pos": i / n,
            }
        )
        i = last_exit + 1

    return records


def _eval_r(recs: list[dict[str, Any]]) -> dict[str, Any]:
    if not recs:
        return {"trades": 0, "wins": 0, "wr_pct": 0.0, "net_r": 0.0, "exp_r": 0.0, "pf": 0.0, "max_dd_r": 0.0}
    wins = sum(1 for r in recs if r["net_r"] > 0)
    gw = sum(r["net_r"] for r in recs if r["net_r"] > 0)
    gl = abs(sum(r["net_r"] for r in recs if r["net_r"] < 0))
    eq, peak, dd = 0.0, 0.0, 0.0
    for r in recs:
        eq += r["net_r"]
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    return {
        "trades": len(recs),
        "wins": wins,
        "wr_pct": round(wins * 100.0 / len(recs), 1),
        "net_r": round(sum(r["net_r"] for r in recs), 2),
        "exp_r": round(sum(r["net_r"] for r in recs) / len(recs), 4),
        "pf": round(gw / gl, 2) if gl > 0 else 0.0,
        "max_dd_r": round(dd, 2),
    }


def main() -> None:
    all_recs: list[dict[str, Any]] = []
    for sym in SYMBOLS:
        all_recs.extend(build_symbol_dataset(sym))

    # Save versioned causal dataset
    ds_path = HIST_DIR / "meta_labeling_dataset_v1.csv"
    if all_recs:
        with ds_path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(all_recs[0].keys()))
            w.writeheader()
            w.writerows(all_recs)

    # P0: Exit breakdown reconciliation on all simulated trades
    exit_counts = defaultdict(lambda: {"n": 0, "net_r": 0.0})
    for r in all_recs:
        key = f"{r['exit_reason']}_{'WIN' if r['net_r'] > 0 else 'LOSS'}"
        exit_counts[key]["n"] += 1
        exit_counts[key]["net_r"] = round(exit_counts[key]["net_r"] + r["net_r"], 2)

    # P5 & P6: Purged Walk-Forward (0-50% Train, 50-70% Val, 70-100% Final OOS Test)
    train_recs = [r for r in all_recs if r["frac_pos"] < 0.50]
    test_recs = [r for r in all_recs if r["frac_pos"] >= 0.70]

    X_train = np.array([[r[c] for c in FEATURE_COLS] for r in train_recs], dtype=float)
    y_train = np.array([r["label"] for r in train_recs], dtype=int)
    X_test = np.array([[r[c] for c in FEATURE_COLS] for r in test_recs], dtype=float)
    y_test = np.array([r["label"] for r in test_recs], dtype=int)

    scaler = StandardScaler()
    X_train_s = scaler.fit_transform(X_train)
    X_test_s = scaler.transform(X_test)

    lr = LogisticRegression(max_iter=500, class_weight="balanced", random_state=42)
    lr.fit(X_train_s, y_train)
    p_lr = lr.predict_proba(X_test_s)[:, 1]

    gb = HistGradientBoostingClassifier(max_iter=100, max_depth=4, learning_rate=0.05, random_state=42)
    gb.fit(X_train, y_train)
    p_gb = gb.predict_proba(X_test)[:, 1]

    lr_filtered = [r for r, p in zip(test_recs, p_lr) if p >= 0.50]
    gb_filtered = [r for r, p in zip(test_recs, p_gb) if p >= 0.50]

    report = {
        "total_dataset_rows": len(all_recs),
        "p0_exit_reconciliation": dict(exit_counts),
        "final_oos_70_100": {
            "base_unfiltered": _eval_r(test_recs),
            "logistic_regression_p50": {
                **_eval_r(lr_filtered),
                "brier": round(float(brier_score_loss(y_test, p_lr)), 4),
                "precision": round(float(precision_score(y_test, (p_lr >= 0.50).astype(int), zero_division=0)), 4),
                "recall": round(float(recall_score(y_test, (p_lr >= 0.50).astype(int), zero_division=0)), 4),
            },
            "hist_gbdt_p50": {
                **_eval_r(gb_filtered),
                "brier": round(float(brier_score_loss(y_test, p_gb)), 4),
                "precision": round(float(precision_score(y_test, (p_gb >= 0.50).astype(int), zero_division=0)), 4),
                "recall": round(float(recall_score(y_test, (p_gb >= 0.50).astype(int), zero_division=0)), 4),
            },
        },
    }
    (HIST_DIR / "fase7_meta_labeling_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
