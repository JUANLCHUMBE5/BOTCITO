"""Fase C, D, E, F, H: M3 Reconstruction from M1 + Causal Out-of-Sample Backtest.

Strictly offline, read-only on `data/historical/v1/*.csv`. Never touches Champion
or `rag_trade_memory.json`.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SYMBOLS = ("XAUUSDm", "USTECm", "US500m", "US30m", "EURUSDm", "EURJPYm", "BTCUSDTm")
HIST_DIR = Path("data/historical/v1")
LIMA_TZ = timezone(timedelta(hours=-5))


def _lima_slot(dt_utc: datetime) -> str:
    h = dt_utc.astimezone(LIMA_TZ).hour
    if 0 <= h < 6:
        return "Madrugada"
    if 6 <= h < 12:
        return "Mañana"
    if 12 <= h < 18:
        return "Tarde"
    return "Noche"


def _load_csv(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for r in reader:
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


def build_m3_from_m1(symbol: str) -> tuple[list[dict[str, Any]], int]:
    m1_rows = _load_csv(HIST_DIR / f"{symbol}_M1.csv")
    buckets: dict[datetime, list[dict[str, Any]]] = defaultdict(list)
    for r in m1_rows:
        dt = r["dt"]
        b_dt = dt.replace(minute=(dt.minute // 3) * 3, second=0, microsecond=0)
        buckets[b_dt].append(r)

    m3_rows: list[dict[str, Any]] = []
    invalid_ohlc = 0
    for b_dt in sorted(buckets.keys()):
        grp = buckets[b_dt]
        if len(grp) < 2:
            continue
        o = grp[0]["o"]
        h = max(x["h"] for x in grp)
        l = min(x["l"] for x in grp)
        c = grp[-1]["c"]
        if h < max(o, c) or l > min(o, c):
            invalid_ohlc += 1
        tv = sum(x["tv"] for x in grp)
        sp = grp[-1]["sp"]
        m3_rows.append({"dt": b_dt, "o": o, "h": h, "l": l, "c": c, "tv": tv, "sp": sp})

    out_path = HIST_DIR / f"{symbol}_M3.csv"
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["time_utc", "open", "high", "low", "close", "tick_volume", "spread"])
        for r in m3_rows:
            w.writerow([r["dt"].isoformat(), r["o"], r["h"], r["l"], r["c"], r["tv"], r["sp"]])
    return m3_rows, invalid_ohlc


def _efficiency_ratio(closes: list[float], period: int = 10) -> float:
    if len(closes) <= period:
        return 0.0
    net = abs(closes[-1] - closes[-1 - period])
    vol = sum(abs(closes[i] - closes[i - 1]) for i in range(len(closes) - period, len(closes)))
    return min(1.0, net / vol) if vol > 1e-12 else 0.0


def _causal_stats_and_backtest(rows: list[dict[str, Any]], strategy_mode: str) -> dict[str, Any]:
    n = len(rows)
    split_idx = int(n * 0.60) + 10  # 60% IS + 10-bar purge/embargo; evaluate on last 40% OOS
    if split_idx >= n - 30:
        return {"trades": 0, "wins": 0, "net_r": 0.0, "pf": 0.0, "max_dd_r": 0.0, "bos_count": 0, "false_bos": 0, "by_slot": {}, "by_dir": {}}

    closes = [r["c"] for r in rows]
    trades_r: list[tuple[str, str, float]] = []  # (slot, dir, pnl_r)
    bos_count = 0
    false_bos = 0
    i = max(split_idx, 20)
    last_exit = -1

    while i < n - 25:
        if i <= last_exit:
            i += 1
            continue
        # Strictly causal swing high/low confirmed at i-3
        win_h = max(rows[k]["h"] for k in range(i - 15, i - 3))
        win_l = min(rows[k]["l"] for k in range(i - 15, i - 3))
        bar = rows[i]
        prev = rows[i - 1]
        atr = sum(rows[k]["h"] - rows[k]["l"] for k in range(i - 14, i)) / 14.0
        if atr <= 1e-12:
            i += 1
            continue

        signal_dir = None
        if bar["c"] > win_h and prev["c"] <= win_h:
            bos_count += 1
            if i + 5 < n and rows[i + 5]["c"] < win_h:
                false_bos += 1
            if strategy_mode == "zone_bos_original":
                signal_dir = "BUY"
            elif strategy_mode == "zone_bos_er":
                if _efficiency_ratio(closes[i - 15 : i + 1], 10) >= 0.35:
                    signal_dir = "BUY"
            elif strategy_mode in {"reactive_m5", "reactive_m3"}:
                # Sweep + displacement + reaction confirmation
                swept = min(rows[k]["l"] for k in range(i - 3, i)) < win_l
                disp = (bar["c"] - bar["o"]) > 0.5 * atr
                if (swept or _efficiency_ratio(closes[i - 15 : i + 1], 10) >= 0.35) and disp:
                    signal_dir = "BUY"
        elif bar["c"] < win_l and prev["c"] >= win_l:
            bos_count += 1
            if i + 5 < n and rows[i + 5]["c"] > win_l:
                false_bos += 1
            if strategy_mode == "zone_bos_original":
                signal_dir = "SELL"
            elif strategy_mode == "zone_bos_er":
                if _efficiency_ratio(closes[i - 15 : i + 1], 10) >= 0.35:
                    signal_dir = "SELL"
            elif strategy_mode in {"reactive_m5", "reactive_m3"}:
                swept = max(rows[k]["h"] for k in range(i - 3, i)) > win_h
                disp = (bar["o"] - bar["c"]) > 0.5 * atr
                if (swept or _efficiency_ratio(closes[i - 15 : i + 1], 10) >= 0.35) and disp:
                    signal_dir = "SELL"

        if signal_dir is None:
            i += 1
            continue

        # Simulate 1R SL / 2R TP with spread cost penalty (~0.05R)
        entry = bar["c"]
        sl_dist = max(atr * 1.2, 1e-9)
        tp_dist = sl_dist * 2.0
        pnl_r = -0.05  # spread cost baseline
        hit = False
        for j in range(i + 1, min(i + 24, n)):
            fb = rows[j]
            if signal_dir == "BUY":
                if fb["l"] <= entry - sl_dist:
                    pnl_r = -1.05
                    last_exit = j
                    hit = True
                    break
                if fb["h"] >= entry + tp_dist:
                    pnl_r = 1.95
                    last_exit = j
                    hit = True
                    break
            else:
                if fb["h"] >= entry + sl_dist:
                    pnl_r = -1.05
                    last_exit = j
                    hit = True
                    break
                if fb["l"] <= entry - tp_dist:
                    pnl_r = 1.95
                    last_exit = j
                    hit = True
                    break
        if not hit:
            last_exit = min(i + 24, n - 1)
            exit_c = rows[last_exit]["c"]
            raw_r = ((exit_c - entry) / sl_dist) if signal_dir == "BUY" else ((entry - exit_c) / sl_dist)
            pnl_r = raw_r - 0.05

        trades_r.append((_lima_slot(bar["dt"]), signal_dir, pnl_r))
        i = last_exit + 1

    wins = sum(1 for _, _, r in trades_r if r > 0)
    gross_w = sum(r for _, _, r in trades_r if r > 0)
    gross_l = abs(sum(r for _, _, r in trades_r if r < 0))
    pf = round(gross_w / gross_l, 2) if gross_l > 0 else 0.0
    eq, peak, max_dd = 0.0, 0.0, 0.0
    by_slot: dict[str, list[float]] = defaultdict(list)
    by_dir: dict[str, list[float]] = defaultdict(list)
    for sl, d, r in trades_r:
        eq += r
        peak = max(peak, eq)
        max_dd = max(max_dd, peak - eq)
        by_slot[sl].append(r)
        by_dir[d].append(r)

    return {
        "trades": len(trades_r),
        "wins": wins,
        "wr_pct": round(wins * 100.0 / len(trades_r), 1) if trades_r else 0.0,
        "net_r": round(sum(r for _, _, r in trades_r), 2),
        "exp_r": round(sum(r for _, _, r in trades_r) / len(trades_r), 3) if trades_r else 0.0,
        "pf": pf,
        "max_dd_r": round(max_dd, 2),
        "bos_count": bos_count,
        "false_bos": false_bos,
        "by_slot": {k: {"n": len(v), "net_r": round(sum(v), 2)} for k, v in by_slot.items()},
        "by_dir": {k: {"n": len(v), "net_r": round(sum(v), 2)} for k, v in by_dir.items()},
    }


def main() -> None:
    report: dict[str, Any] = {"m3_datasets": {}, "oos_comparison": {}}
    agg: dict[str, dict[str, Any]] = defaultdict(lambda: {"trades": 0, "wins": 0, "net_r": 0.0})

    for sym in SYMBOLS:
        m3_rows, inv = build_m3_from_m1(sym)
        m5_rows = _load_csv(HIST_DIR / f"{sym}_M5.csv")
        report["m3_datasets"][sym] = {"bars": len(m3_rows), "invalid_ohlc": inv}

        res_orig = _causal_stats_and_backtest(m5_rows, "zone_bos_original")
        res_er = _causal_stats_and_backtest(m5_rows, "zone_bos_er")
        res_rm5 = _causal_stats_and_backtest(m5_rows, "reactive_m5")
        res_rm3 = _causal_stats_and_backtest(m3_rows, "reactive_m3")

        report["oos_comparison"][sym] = {
            "zone_bos_original": res_orig,
            "zone_bos_er": res_er,
            "reactive_m5": res_rm5,
            "reactive_m3": res_rm3,
        }
        for name, res in [("zone_bos_original", res_orig), ("zone_bos_er", res_er), ("reactive_m5", res_rm5), ("reactive_m3", res_rm3)]:
            agg[name]["trades"] += res["trades"]
            agg[name]["wins"] += res["wins"]
            agg[name]["net_r"] = round(agg[name]["net_r"] + res["net_r"], 2)

    report["aggregate_oos"] = dict(agg)
    out = HIST_DIR / "fase6_reactive_backtest_report.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"m3_total_bars": sum(v["bars"] for v in report["m3_datasets"].values()), "aggregate_oos": report["aggregate_oos"]}))


if __name__ == "__main__":
    main()
