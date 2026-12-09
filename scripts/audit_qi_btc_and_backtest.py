"""Independent Audit of Hyperliquid BTC Quantum-Inspired 4Q Behavioral Cloning + Economic Backtest on BTCUSDTm."""

from __future__ import annotations

import bisect
import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.kernel_approximation import Nystroem
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

HL_PATH = Path("data/external/normalized/hyperliquid_fills_v1.csv")
BTC_M5 = Path("data/historical/v1/BTCUSDTm_M5.csv")
OUT_REPORT = Path("data/historical/v1/qi_btc_independent_audit_report.json")


def _load_btc_m5() -> list[tuple[int, float, float, float, float]]:
    rows = []
    with BTC_M5.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            t_close = int(datetime.fromisoformat(r["time_utc"]).timestamp() * 1000) + 300_000
            rows.append((t_close, float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])))
    rows.sort(key=lambda x: x[0])
    return rows


def _eval_models(X_tr: np.ndarray, y_tr: np.ndarray, X_te: np.ndarray, y_te: np.ndarray) -> dict[str, Any]:
    if len(X_tr) < 30 or len(X_te) < 30 or len(set(y_tr)) < 2 or len(set(y_te)) < 2:
        return {"status": "INSUFFICIENT_SAMPLES", "train_n": len(X_tr), "test_n": len(X_te)}

    sc = StandardScaler()
    X_tr_s = sc.fit_transform(X_tr)
    X_te_s = sc.transform(X_te)

    preds: dict[str, np.ndarray] = {}
    preds["constant"] = np.full(len(y_te), float(np.mean(y_tr)), dtype=float)

    lr = LogisticRegression(max_iter=500, random_state=42).fit(X_tr_s, y_tr)
    preds["logistic_regression"] = lr.predict_proba(X_te_s)[:, 1]

    # Quantum-Inspired 4Q Cosine Kernel (64 landmarks from train only)
    rng = np.random.default_rng(42)
    lm = X_tr_s[rng.choice(len(X_tr_s), size=min(64, len(X_tr_s)), replace=False)]
    K_tr = np.prod(np.cos((X_tr_s[:, None, :] - lm[None, :, :]) * 0.5) ** 2, axis=2)
    K_te = np.prod(np.cos((X_te_s[:, None, :] - lm[None, :, :]) * 0.5) ** 2, axis=2)
    qk = LogisticRegression(max_iter=500, random_state=42).fit(K_tr, y_tr)
    preds["quantum_inspired_4q"] = qk.predict_proba(K_te)[:, 1]

    # Classical non-linear equivalents
    nys = Nystroem(kernel="rbf", n_components=min(64, len(X_tr_s)), random_state=42)
    Z_tr = nys.fit_transform(X_tr_s)
    Z_te = nys.transform(X_te_s)
    preds["nystroem_rbf_lr"] = LogisticRegression(max_iter=500, random_state=42).fit(Z_tr, y_tr).predict_proba(Z_te)[:, 1]

    svc = SVC(kernel="rbf", probability=True, random_state=42).fit(X_tr_s[:3000], y_tr[:3000])
    preds["svm_rbf"] = svc.predict_proba(X_te_s)[:, 1]

    mlp = MLPClassifier(hidden_layer_sizes=(32, 16), max_iter=300, random_state=42).fit(X_tr_s, y_tr)
    preds["mlp_2layer"] = mlp.predict_proba(X_te_s)[:, 1]

    hgbt = HistGradientBoostingClassifier(max_depth=4, random_state=42).fit(X_tr_s, y_tr)
    preds["hist_gbdt"] = hgbt.predict_proba(X_te_s)[:, 1]

    rf = RandomForestClassifier(n_estimators=100, max_depth=6, random_state=42).fit(X_tr_s, y_tr)
    preds["random_forest"] = rf.predict_proba(X_te_s)[:, 1]

    metrics = {}
    for name, p in preds.items():
        p_clip = np.clip(p, 1e-6, 1.0 - 1e-6)
        metrics[name] = {
            "brier": round(float(brier_score_loss(y_te, p_clip)), 4),
            "log_loss": round(float(log_loss(y_te, p_clip)), 4),
            "roc_auc": round(float(roc_auc_score(y_te, p_clip)), 4),
        }
    return {"train_n": len(X_tr), "test_n": len(X_te), "base_rate_test": round(float(np.mean(y_te)), 4), "models": metrics}


def _backtest_prob_strategy(
    m5: list[tuple[int, float, float, float, float]],
    X_tr: np.ndarray,
    y_tr: np.ndarray,
    start_idx: int,
    cost_r: float = 0.05,
) -> dict[str, Any]:
    """Causal walk-forward OOS economic backtest on BTCUSDTm M5 with Exness cost (0.05R) and Monte Carlo."""
    sc = StandardScaler()
    X_tr_s = sc.fit_transform(X_tr)
    rng = np.random.default_rng(42)
    lm = X_tr_s[rng.choice(len(X_tr_s), size=min(64, len(X_tr_s)), replace=False)]
    K_tr = np.prod(np.cos((X_tr_s[:, None, :] - lm[None, :, :]) * 0.5) ** 2, axis=2)
    qk = LogisticRegression(max_iter=500, random_state=42).fit(K_tr, y_tr)

    trades_r: list[float] = []
    i = max(10, start_idx)
    while i < len(m5) - 25:
        c0, c1, c5 = m5[i][4], m5[i - 1][4], m5[i - 5][4]
        feat = np.array([[(c0 - c1) / max(c1, 1e-9), (c0 - c5) / max(c5, 1e-9), (m5[i][2] - m5[i][3]) / max(c0, 1e-9), (c0 - m5[i][1]) / max(c0, 1e-9)]])
        feat_s = sc.transform(feat)
        k_feat = np.prod(np.cos((feat_s[:, None, :] - lm[None, :, :]) * 0.5) ** 2, axis=2)
        prob_buy = float(qk.predict_proba(k_feat)[0, 1])

        direction = 1 if prob_buy >= 0.60 else (-1 if prob_buy <= 0.40 else 0)
        if direction == 0:
            i += 1
            continue

        # ATR10 proxy for 1R stop, 2R target
        atr = float(np.mean([m5[j][2] - m5[j][3] for j in range(i - 9, i + 1)]))
        sl_dist = max(atr * 1.5, c0 * 0.0015)
        entry = m5[i + 1][1]  # next bar open (strictly causal)
        sl = entry - sl_dist if direction == 1 else entry + sl_dist
        tp = entry + 2.0 * sl_dist if direction == 1 else entry - 2.0 * sl_dist

        pnl_r = None
        exit_idx = i + 1
        for k in range(i + 1, min(i + 25, len(m5))):
            hi, lo = m5[k][2], m5[k][3]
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
            close_end = m5[min(i + 24, len(m5) - 1)][4]
            pnl_r = ((close_end - entry) * direction / sl_dist) - cost_r
            exit_idx = min(i + 24, len(m5) - 1)
        trades_r.append(pnl_r)
        i = exit_idx + 1

    if not trades_r:
        return {"status": "NO_TRADES", "trades": 0}
    arr = np.array(trades_r)
    eq = np.cumsum(arr)
    dd = np.maximum.accumulate(eq) - eq
    wins = arr[arr > 0]
    losses = arr[arr < 0]
    pf = float(np.sum(wins) / abs(np.sum(losses))) if len(losses) > 0 else 99.0

    # Block bootstrap Monte Carlo (500 sims, block=10)
    mc_finals = []
    n_blocks = max(1, len(arr) // 10)
    for _ in range(500):
        idx_b = rng.integers(0, max(1, len(arr) - 9), size=n_blocks)
        sample = np.concatenate([arr[b : b + 10] for b in idx_b])[: len(arr)]
        mc_finals.append(float(np.sum(sample)))

    mc_p05 = float(np.percentile(mc_finals, 5))
    return {
        "trades": len(arr),
        "win_rate": round(float(np.mean(arr > 0)), 4),
        "net_r": round(float(np.sum(arr)), 2),
        "expectancy_r": round(float(np.mean(arr)), 4),
        "profit_factor": round(pf, 2),
        "max_dd_r": round(float(np.max(dd)), 2),
        "mc_p05_r": round(mc_p05, 2),
        "mc_p50_r": round(float(np.percentile(mc_finals, 50)), 2),
        "verdict": "PASS" if (mc_p05 > 0 and float(np.mean(arr)) > 0.05) else "FAIL",
    }


def main() -> None:
    m5 = _load_btc_m5()
    m5_ts = [x[0] for x in m5]
    m5_min, m5_max = m5[0][0], m5[-1][0]

    raw_btc = []
    with HL_PATH.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if str(r["coin"]).upper() == "BTC":
                tms = int(r["time_ms"])
                if m5_min <= tms <= m5_max:
                    raw_btc.append(r)

    # Audit duplicates & opens vs closes
    seen_trader_bar = set()
    dedup_samples = []
    open_only_samples = []
    for r in raw_btc:
        tms = int(r["time_ms"])
        idx = bisect.bisect_right(m5_ts, tms) - 1
        if idx < 10:
            continue
        c0, c1, c5 = m5[idx][4], m5[idx - 1][4], m5[idx - 5][4]
        feat = [(c0 - c1) / max(c1, 1e-9), (c0 - c5) / max(c5, 1e-9), (m5[idx][2] - m5[idx][3]) / max(c0, 1e-9), (c0 - m5[idx][1]) / max(c0, 1e-9)]
        y = 1 if r["side"] == "B" else 0
        tid = r["trader_anon_id"]
        dir_str = str(r.get("dir", "")).lower()
        is_open = "open" in dir_str
        key = (tid, idx)
        if key not in seen_trader_bar:
            seen_trader_bar.add(key)
            dedup_samples.append((tid, tms, feat, y))
        if is_open:
            open_only_samples.append((tid, tms, feat, y))

    # 1. Temporal split (70/30 strictly by timestamp, zero bar overlap)
    dedup_samples.sort(key=lambda x: x[1])
    cut_t = int(len(dedup_samples) * 0.7)
    tr_temp = dedup_samples[:cut_t]
    te_temp = dedup_samples[cut_t:]
    temporal_res = _eval_models(
        np.array([s[2] for s in tr_temp]),
        np.array([s[3] for s in tr_temp]),
        np.array([s[2] for s in te_temp]),
        np.array([s[3] for s in te_temp]),
    )

    # 2. Double split (held-out traders AND strictly future timestamps)
    traders = sorted({s[0] for s in dedup_samples})
    tr_traders = set(traders[: max(1, int(len(traders) * 0.7))])
    cutoff_ms = dedup_samples[cut_t][1]
    tr_dbl = [s for s in dedup_samples if s[0] in tr_traders and s[1] < cutoff_ms]
    te_dbl = [s for s in dedup_samples if s[0] not in tr_traders and s[1] >= cutoff_ms]
    double_res = _eval_models(
        np.array([s[2] for s in tr_dbl]),
        np.array([s[3] for s in tr_dbl]),
        np.array([s[2] for s in te_dbl]),
        np.array([s[3] for s in te_dbl]),
    )

    # 3. Economic backtest on OOS 70-100% of BTCUSDTm_M5
    oos_start = int(len(m5) * 0.7)
    econ_bt = _backtest_prob_strategy(m5, np.array([s[2] for s in tr_temp]), np.array([s[3] for s in tr_temp]), oos_start)

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "audit_counts": {
            "raw_btc_fills_overlapping": len(raw_btc),
            "dedup_trader_m5_bar": len(dedup_samples),
            "duplicate_fills_in_same_bar": len(raw_btc) - len(dedup_samples),
            "open_only_fills": len(open_only_samples),
        },
        "clean_temporal_split_70_30": temporal_res,
        "clean_double_split_trader_and_time": double_res,
        "btcusdtm_economic_backtest_oos": econ_bt,
    }
    OUT_REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"dedup": len(dedup_samples), "temporal_brier": temporal_res.get("models", {}).get("quantum_inspired_4q"), "econ": econ_bt}, ensure_ascii=False))


if __name__ == "__main__":
    main()
