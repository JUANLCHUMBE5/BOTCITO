"""Causal Cross-Analysis: FXCM 2018 Orderflow x Dukascopy 2018 Intraday (M5/M15/H1) + Live Availability Audit."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.preprocessing import StandardScaler

FXCM_M5 = Path("data/external/normalized/fxcm_m5_orderflow_6markets.csv")
DUKA_2018_DIR = Path("data/external/dukascopy_2018")
OUT_REPORT = Path("data/external/fxcm_2018_causal_report.json")
MARKETS = ["EURUSDm", "XAUUSDm", "EURJPYm", "US30m", "USTECm", "US500m"]


def main() -> None:
    fxcm_by_sym: dict[str, dict[str, dict[str, float]]] = {m: {} for m in MARKETS}
    if FXCM_M5.exists():
        with FXCM_M5.open("r", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                s = r["symbol"]
                if s in fxcm_by_sym:
                    fxcm_by_sym[s][r["m5_bucket"]] = {
                        "order_count": float(r["order_count"]),
                        "total_abs_qty": float(r["total_abs_qty"]),
                        "signed_qty": float(r["signed_qty"]),
                    }

    results: dict[str, Any] = {}
    for sym in MARKETS:
        m5_path = DUKA_2018_DIR / f"{sym}_M5_2018.csv"
        if not m5_path.exists():
            results[sym] = {"status": "BLOCKED_NO_2018_M5"}
            continue
        bars = []
        with m5_path.open("r", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                bars.append((r["time_utc"], float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]), float(r["tick_volume"])))

        X_rows, y_rows = [], []
        f_map = fxcm_by_sym[sym]
        for i in range(15, len(bars) - 4):
            t_str, o, h, l, c, v = bars[i]
            fx = f_map.get(t_str)
            if not fx:
                continue
            ret1 = (c - bars[i - 1][4]) / max(bars[i - 1][4], 1e-9)
            ret5 = (c - bars[i - 5][4]) / max(bars[i - 5][4], 1e-9)
            atr = float(np.mean([bars[j][2] - bars[j][3] for j in range(i - 14, i + 1)])) / max(c, 1e-9)
            imb = fx["signed_qty"] / max(fx["total_abs_qty"], 1e-9)
            X_rows.append([imb, fx["order_count"], ret1, ret5, atr, v])
            y_rows.append(1 if bars[i + 3][4] > c else 0)

        if len(X_rows) < 100:
            results[sym] = {"status": "INSUFFICIENT_OVERLAP", "samples": len(X_rows)}
            continue

        X = np.array(X_rows)
        y = np.array(y_rows)
        cut = int(len(X) * 0.7)
        sc = StandardScaler()
        X_tr, X_te = sc.fit_transform(X[:cut]), sc.transform(X[cut:])
        y_tr, y_te = y[:cut], y[cut:]
        const_p = np.full(len(y_te), float(np.mean(y_tr)))
        lr = LogisticRegression(max_iter=500, random_state=42).fit(X_tr, y_tr)
        p_lr = lr.predict_proba(X_te)[:, 1]
        results[sym] = {
            "status": "OK",
            "samples": len(X),
            "constant_brier": round(float(brier_score_loss(y_te, const_p)), 4),
            "fxcm_causal_brier": round(float(brier_score_loss(y_te, p_lr)), 4),
            "fxcm_causal_auc": round(float(roc_auc_score(y_te, p_lr)), 4),
        }

    live_availability = {
        "LIVE_AVAILABLE": ["ret1", "ret5", "atr14", "rsi14", "hh_hl_bos", "tick_volume", "spread"],
        "HISTORICAL_RESEARCH_ONLY": ["fxcm_signed_qty", "fxcm_order_imbalance", "fxcm_retail_order_count", "fxcm_vwap_dev"],
    }
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "markets": results,
        "live_availability": live_availability,
    }
    OUT_REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v.get("status") for k, v in results.items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
