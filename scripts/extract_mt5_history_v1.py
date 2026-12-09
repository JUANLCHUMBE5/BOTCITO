"""Read-only MT5 historical OHLCV extractor for BOTXRP (Fase 2).

Extracts monthly batches via MetaTrader5.copy_rates_range without touching
rag_trade_memory.json or interfering with live trading.
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SYMBOLS = ("XAUUSDm", "USTECm", "US500m", "US30m", "EURUSDm", "EURJPYm", "BTCUSDTm")
TIMEFRAMES = ("M1", "M5", "M15", "M30", "H1", "H4", "D1")


def _tf_map(mt5: Any) -> dict[str, int]:
    return {
        "M1": mt5.TIMEFRAME_M1,
        "M5": mt5.TIMEFRAME_M5,
        "M15": mt5.TIMEFRAME_M15,
        "M30": mt5.TIMEFRAME_M30,
        "H1": mt5.TIMEFRAME_H1,
        "H4": mt5.TIMEFRAME_H4,
        "D1": mt5.TIMEFRAME_D1,
    }


def extract_all(months: int = 6, out_dir: Path = Path("data/historical/v1")) -> dict[str, Any]:
    import MetaTrader5 as mt5

    out_dir.mkdir(parents=True, exist_ok=True)
    if not mt5.initialize():
        raise RuntimeError(f"MT5 initialize failed: {mt5.last_error()}")

    tf_map = _tf_map(mt5)
    now_utc = datetime.now(timezone.utc)
    start_utc = now_utc - timedelta(days=30 * months)
    manifest: dict[str, Any] = {
        "version": "v1",
        "extracted_at_utc": now_utc.isoformat(),
        "months_requested": months,
        "datasets": [],
    }

    try:
        for symbol in SYMBOLS:
            mt5.symbol_select(symbol, True)
            for tf_name in TIMEFRAMES:
                tf_code = tf_map[tf_name]
                rows: list[Any] = []
                cursor = start_utc
                while cursor < now_utc:
                    batch_end = min(cursor + timedelta(days=30), now_utc)
                    rates = mt5.copy_rates_range(symbol, tf_code, cursor, batch_end)
                    if rates is not None and len(rates) > 0:
                        rows.extend(rates)
                    cursor = batch_end
                    time.sleep(0.05)

                seen_ts: set[int] = set()
                clean_rows = []
                invalid_ohlc = 0
                spreads: list[int] = []
                for r in rows:
                    ts = int(r["time"])
                    if ts in seen_ts:
                        continue
                    seen_ts.add(ts)
                    o, h, l, c = float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])
                    if h < max(o, c) or l > min(o, c):
                        invalid_ohlc += 1
                    spreads.append(int(r["spread"]))
                    clean_rows.append((ts, o, h, l, c, int(r["tick_volume"]), int(r["spread"])))

                clean_rows.sort(key=lambda x: x[0])
                csv_path = out_dir / f"{symbol}_{tf_name}.csv"
                with csv_path.open("w", newline="", encoding="utf-8") as fh:
                    writer = csv.writer(fh)
                    writer.writerow(["time_utc", "open", "high", "low", "close", "tick_volume", "spread"])
                    for ts, o, h, l, c, tv, sp in clean_rows:
                        iso_ts = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
                        writer.writerow([iso_ts, o, h, l, c, tv, sp])

                spreads_sorted = sorted(spreads)
                med_spread = spreads_sorted[len(spreads_sorted) // 2] if spreads_sorted else 0
                manifest["datasets"].append(
                    {
                        "symbol": symbol,
                        "timeframe": tf_name,
                        "bars": len(clean_rows),
                        "invalid_ohlc": invalid_ohlc,
                        "median_spread_points": med_spread,
                        "first_bar_utc": datetime.fromtimestamp(clean_rows[0][0], tz=timezone.utc).isoformat() if clean_rows else None,
                        "last_bar_utc": datetime.fromtimestamp(clean_rows[-1][0], tz=timezone.utc).isoformat() if clean_rows else None,
                        "file": str(csv_path),
                    }
                )
    finally:
        mt5.shutdown()

    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--months", type=int, default=6)
    args = parser.parse_args()
    res = extract_all(months=args.months)
    print(json.dumps({"datasets": len(res["datasets"]), "extracted_at_utc": res["extracted_at_utc"]}))
