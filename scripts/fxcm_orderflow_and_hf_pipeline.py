"""FXCM Order Flow Audit + Causal M5 Aggregation, HuggingFace Dukascopy Download, and Hyperliquid BTC Behavioral Cloning."""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss
from sklearn.preprocessing import StandardScaler

FXCM_GZ = Path("data/external/raw/fxcm_orders_sample.csv.gz")
FXCM_OUT = Path("data/external/normalized/fxcm_m5_orderflow_6markets.csv")
HF_DIR = Path("data/external/dukascopy_hf")
HL_PATH = Path("data/external/normalized/hyperliquid_fills_v1.csv")
BTC_M5 = Path("data/historical/v1/BTCUSDTm_M5.csv")
REPORT_OUT = Path("data/external/fxcm_bc_hf_report.json")

FXCM_MAP = {
    "EUR/USD": "EURUSDm",
    "US30": "US30m",
    "XAU/USD": "XAUUSDm",
    "NAS100": "USTECm",
    "SPX500": "US500m",
    "EUR/JPY": "EURJPYm",
}


def audit_and_aggregate_fxcm() -> dict[str, Any]:
    buckets: dict[tuple[str, str], dict[str, Any]] = {}
    min_dt, max_dt = None, None
    neg_qty, pos_qty, nulls = 0, 0, 0
    total_rows = 0

    with gzip.open(FXCM_GZ, "rt", encoding="utf-8", errors="replace") as fh:
        reader = csv.reader(fh)
        header = next(reader, [])
        for row in reader:
            total_rows += 1
            if len(row) < 4 or not row[0] or not row[1] or not row[2] or not row[3]:
                nulls += 1
                continue
            dt_s, sym, qty_s, rate_s = row[0], row[1], row[2], row[3]
            if min_dt is None or dt_s < min_dt:
                min_dt = dt_s
            if max_dt is None or dt_s > max_dt:
                max_dt = dt_s
            qty = float(qty_s)
            rate = float(rate_s)
            if qty < 0:
                neg_qty += 1
            else:
                pos_qty += 1
            if sym not in FXCM_MAP:
                continue
            # Bucket to M5: "YYYY-MM-DD HH:MM"
            m = (int(dt_s[14:16]) // 5) * 5
            b_dt = f"{dt_s[:14]}{m:02d}:00"
            key = (FXCM_MAP[sym], b_dt)
            b = buckets.get(key)
            if b is None:
                buckets[key] = {"n": 1, "abs_q": abs(qty), "signed_q": qty, "pv": abs(qty) * rate}
            else:
                b["n"] += 1
                b["abs_q"] += abs(qty)
                b["signed_q"] += qty
                b["pv"] += abs(qty) * rate

    FXCM_OUT.parent.mkdir(parents=True, exist_ok=True)
    with FXCM_OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["symbol", "m5_bucket", "order_count", "total_abs_qty", "mean_qty", "signed_qty", "vwap_rate"])
        for (sym, b_dt), b in sorted(buckets.items()):
            w.writerow([sym, b_dt, b["n"], round(b["abs_q"], 4), round(b["abs_q"] / b["n"], 4), round(b["signed_q"], 4), round(b["pv"] / max(b["abs_q"], 1e-12), 6)])

    return {
        "total_rows": total_rows,
        "null_rows": nulls,
        "min_datetime": min_dt,
        "max_datetime": max_dt,
        "positive_qty_rows": pos_qty,
        "negative_qty_rows": neg_qty,
        "quantity_has_direction": neg_qty > 0,
        "m5_buckets_written": len(buckets),
        "out_file": str(FXCM_OUT),
    }


def download_hf_dukascopy_pilot() -> list[dict[str, Any]]:
    HF_DIR.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request("https://huggingface.co/api/datasets/Yllvar/fx-historical-data", headers={"User-Agent": "BOTXRP-Research/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        meta = json.loads(resp.read().decode("utf-8"))
    siblings = [s.get("rfilename", "") for s in meta.get("siblings", [])]
    targets = []
    for kw in ("XAUUSD", "EURUSD", "EURJPY"):
        match = next((f for f in siblings if kw in f.upper() and f.lower().endswith((".csv", ".parquet", ".zip"))), None)
        if match:
            targets.append((kw, match))

    downloaded = []
    for kw, fname in targets:
        url = f"https://huggingface.co/datasets/Yllvar/fx-historical-data/resolve/main/{fname}"
        try:
            r = urllib.request.Request(url, headers={"User-Agent": "BOTXRP-Research/1.0"})
            with urllib.request.urlopen(r, timeout=30) as resp:
                data = resp.read()
            out = HF_DIR / Path(fname).name
            out.write_bytes(data)
            downloaded.append({"symbol": kw, "file": str(out), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()[:12], "status": "OK"})
        except Exception as exc:
            downloaded.append({"symbol": kw, "file": fname, "status": "BLOCKED", "error": str(exc)})
    return downloaded


def hyperliquid_btc_behavioral_cloning() -> dict[str, Any]:
    m5 = []
    with BTC_M5.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            m5.append((int(datetime.fromisoformat(r["time_utc"]).timestamp() * 1000) + 300_000, float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])))
    m5.sort(key=lambda x: x[0])
    m5_min, m5_max = m5[0][0], m5[-1][0]

    fills = []
    with HL_PATH.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if str(r["coin"]).upper() == "BTC":
                tms = int(r["time_ms"])
                if m5_min <= tms <= m5_max:
                    fills.append((r["trader_anon_id"], tms, 1 if r["side"] == "B" else 0))

    if len(fills) < 50:
        return {"status": "INSUFFICIENT_EVIDENCE", "samples": len(fills)}

    # Match each fill to last closed M5 bar
    import bisect
    m5_ts = [x[0] for x in m5]
    samples = []
    for tid, tms, y in fills:
        idx = bisect.bisect_right(m5_ts, tms) - 1
        if idx < 10:
            continue
        c0, c1, c5 = m5[idx][4], m5[idx - 1][4], m5[idx - 5][4]
        ret1 = (c0 - c1) / max(c1, 1e-9)
        ret5 = (c0 - c5) / max(c5, 1e-9)
        rng = (m5[idx][2] - m5[idx][3]) / max(c0, 1e-9)
        body = (c0 - m5[idx][1]) / max(c0, 1e-9)
        samples.append((tid, [ret1, ret5, rng, body], y))

    traders = sorted({s[0] for s in samples})
    cut = max(1, int(len(traders) * 0.7))
    tr_set = set(traders[:cut])
    tr_s = [s for s in samples if s[0] in tr_set]
    te_s = [s for s in samples if s[0] not in tr_set]
    if not tr_s or not te_s:
        return {"status": "INSUFFICIENT_EVIDENCE", "samples": len(samples)}

    X_tr = np.array([s[1] for s in tr_s])
    y_tr = np.array([s[2] for s in tr_s])
    X_te = np.array([s[1] for s in te_s])
    y_te = np.array([s[2] for s in te_s])
    sc = StandardScaler()
    X_tr_s, X_te_s = sc.fit_transform(X_tr), sc.transform(X_te)

    const_p = np.full_like(y_te, float(np.mean(y_tr)), dtype=float)
    lr = LogisticRegression(max_iter=500, random_state=42).fit(X_tr_s, y_tr)
    p_lr = lr.predict_proba(X_te_s)[:, 1]

    rng_np = np.random.default_rng(42)
    lm = X_tr_s[rng_np.choice(len(X_tr_s), size=min(64, len(X_tr_s)), replace=False)]
    K_tr = np.prod(np.cos((X_tr_s[:, None, :] - lm[None, :, :]) * 0.5) ** 2, axis=2)
    K_te = np.prod(np.cos((X_te_s[:, None, :] - lm[None, :, :]) * 0.5) ** 2, axis=2)
    qk = LogisticRegression(max_iter=500, random_state=42).fit(K_tr, y_tr)
    p_qk = qk.predict_proba(K_te)[:, 1]

    return {
        "status": "OK",
        "train_samples": len(tr_s),
        "test_heldout_samples": len(te_s),
        "constant_brier_recomputed": round(float(brier_score_loss(y_te, const_p)), 4),
        "bc_logistic_brier": round(float(brier_score_loss(y_te, p_lr)), 4),
        "bc_quantum_inspired_4q_brier": round(float(brier_score_loss(y_te, p_qk)), 4),
    }


def main() -> None:
    report = {
        "fxcm_audit_and_m5": audit_and_aggregate_fxcm(),
        "hf_dukascopy_pilot": download_hf_dukascopy_pilot(),
        "hyperliquid_btc_bc_heldout": hyperliquid_btc_behavioral_cloning(),
    }
    REPORT_OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
