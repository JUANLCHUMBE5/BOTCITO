"""Download 2018-01-01..2018-02-02 intraday data (M1, M3, M5, M15, H1) for FXCM period and audit FXCM format."""

from __future__ import annotations

import concurrent.futures
import csv
import gzip
import hashlib
import json
import lzma
import struct
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

FXCM_GZ = Path("data/external/raw/fxcm_orders_sample.csv.gz")
OUT_DIR = Path("data/external/dukascopy_2018")
MANIFEST_PATH = OUT_DIR / "manifest_2018.json"

# Dukascopy symbol mapping for the 6 traditional BOTXRP markets
DUKA_SYMBOLS = {
    "EURUSDm": ("EURUSD", 100000.0),
    "XAUUSDm": ("XAUUSD", 1000.0),
    "EURJPYm": ("EURJPY", 1000.0),
    "US30m": ("USA30IDXUSD", 1000.0),
    "USTECm": ("USATECHIDXUSD", 1000.0),
    "US500m": ("USA500IDXUSD", 1000.0),
}

START_UTC = datetime(2018, 1, 1, 0, 0, tzinfo=timezone.utc)
END_UTC = datetime(2018, 2, 2, 0, 0, tzinfo=timezone.utc)


def check_hf_intraday() -> dict[str, Any]:
    """Check if HuggingFace Yllvar/fx-historical-data has intraday files."""
    try:
        req = urllib.request.Request(
            "https://huggingface.co/api/datasets/Yllvar/fx-historical-data",
            headers={"User-Agent": "BOTXRP-Research/1.0"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            meta = json.loads(resp.read().decode("utf-8"))
        siblings = [s.get("rfilename", "") for s in meta.get("siblings", [])]
        intraday = [f for f in siblings if any(tf in f.upper() for tf in ("M1", "M5", "M15", "H1"))]
        return {"status": "OK", "total_files": len(siblings), "intraday_files_found": len(intraday), "sample": intraday[:10]}
    except Exception as exc:
        return {"status": "ERROR", "error": str(exc)}


def _fetch_duka_hour(duka_sym: str, scale: float, dt_hour: datetime) -> tuple[list[tuple[int, float]], str | None]:
    """Fetch one hour of Dukascopy bi5 ticks."""
    y = dt_hour.year
    m0 = dt_hour.month - 1  # Dukascopy uses 0-indexed month
    d = dt_hour.day
    h = dt_hour.hour
    url = f"https://datafeed.dukascopy.com/datafeed/{duka_sym}/{y}/{m0:02d}/{d:02d}/{h:02d}h_ticks.bi5"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            raw = resp.read()
        if not raw:
            return [], None
        data = lzma.decompress(raw)
        ticks: list[tuple[int, float]] = []
        base_ms = int(dt_hour.timestamp() * 1000)
        for offset in range(0, len(data) - 19, 20):
            ms_off, ask_i, bid_i, _av, _bv = struct.unpack(">IIIff", data[offset : offset + 20])
            mid = ((ask_i + bid_i) / 2.0) / scale
            ticks.append((base_ms + ms_off, mid))
        return ticks, None
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return [], None  # weekend/holiday empty hour
        return [], f"HTTP_{exc.code}"
    except Exception as exc:
        return [], str(exc)


def _aggregate_ticks(ticks: list[tuple[int, float]], tf_minutes: int) -> list[dict[str, Any]]:
    """Aggregate ticks into closed UTC OHLCV bars."""
    if not ticks:
        return []
    bucket_ms = tf_minutes * 60_000
    buckets: dict[int, list[float]] = {}
    for ts_ms, price in ticks:
        b = (ts_ms // bucket_ms) * bucket_ms
        if b not in buckets:
            buckets[b] = [price, price, price, price, 1]
        else:
            row = buckets[b]
            if price > row[1]:
                row[1] = price
            if price < row[2]:
                row[2] = price
            row[3] = price
            row[4] += 1
    out = []
    for b in sorted(buckets):
        o, h, l, c, v = buckets[b]
        dt_open = datetime.fromtimestamp(b / 1000.0, tz=timezone.utc)
        dt_close = dt_open + timedelta(minutes=tf_minutes)
        out.append(
            {
                "time_utc": dt_open.strftime("%Y-%m-%d %H:%M:%S"),
                "close_utc": dt_close.strftime("%Y-%m-%d %H:%M:%S"),
                "open": round(o, 6),
                "high": round(h, 6),
                "low": round(l, 6),
                "close": round(c, 6),
                "tick_volume": int(v),
            }
        )
    return out


def download_symbol_2018(bot_sym: str, duka_sym: str, scale: float) -> dict[str, Any]:
    """Download all hours 2018-01-01..2018-02-02 for one symbol and build M1/M3/M5/M15/H1."""
    hours: list[datetime] = []
    cur = START_UTC
    while cur < END_UTC:
        hours.append(cur)
        cur += timedelta(hours=1)

    all_ticks: list[tuple[int, float]] = []
    errors: dict[str, int] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        futs = [pool.submit(_fetch_duka_hour, duka_sym, scale, h) for h in hours]
        for f in concurrent.futures.as_completed(futs):
            tks, err = f.result()
            if tks:
                all_ticks.extend(tks)
            if err:
                errors[err] = errors.get(err, 0) + 1

    if not all_ticks:
        return {"symbol": bot_sym, "duka_symbol": duka_sym, "status": "BLOCKED", "errors": errors, "ticks": 0}

    all_ticks.sort(key=lambda x: x[0])
    tf_map = {"M1": 1, "M3": 3, "M5": 5, "M15": 15, "H1": 60}
    tf_info = {}
    for tf_name, mins in tf_map.items():
        bars = _aggregate_ticks(all_ticks, mins)
        out_path = OUT_DIR / f"{bot_sym}_{tf_name}_2018.csv"
        with out_path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["time_utc", "close_utc", "open", "high", "low", "close", "tick_volume"])
            w.writeheader()
            w.writerows(bars)
        sha = hashlib.sha256(out_path.read_bytes()).hexdigest()[:16]
        invalid = sum(1 for b in bars if b["high"] < max(b["open"], b["close"]) or b["low"] > min(b["open"], b["close"]))
        tf_info[tf_name] = {
            "file": str(out_path),
            "bars": len(bars),
            "start_utc": bars[0]["time_utc"] if bars else None,
            "end_utc": bars[-1]["close_utc"] if bars else None,
            "invalid_ohlc": invalid,
            "sha256": sha,
        }
    return {
        "symbol": bot_sym,
        "duka_symbol": duka_sym,
        "status": "OK",
        "ticks": len(all_ticks),
        "errors": errors,
        "timeframes": tf_info,
    }


def verify_fxcm_format_and_timezone() -> dict[str, Any]:
    """Verify FXCM date format, timezone alignment vs Dukascopy EURUSD M5, QUANTITY semantics, and instruments."""
    # Load EURUSDm M5 2018 if available
    eur_m5: dict[str, float] = {}
    eur_path = OUT_DIR / "EURUSDm_M5_2018.csv"
    if eur_path.exists():
        with eur_path.open("r", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                eur_m5[r["time_utc"][:16]] = float(r["close"])

    sample_rows = []
    err_utc, err_est_to_utc = [], []
    pos_cnt, neg_cnt = 0, 0
    instruments: dict[str, int] = {}
    with gzip.open(FXCM_GZ, "rt", encoding="utf-8", errors="replace") as fh:
        reader = csv.reader(fh)
        header = next(reader, [])
        for i, row in enumerate(reader):
            if len(row) < 4:
                continue
            dt_s, sym, qty_s, rate_s = row[0], row[1], row[2], row[3]
            if i < 5:
                sample_rows.append({"datetime": dt_s, "symbol": sym, "quantity": qty_s, "rate": rate_s})
            instruments[sym] = instruments.get(sym, 0) + 1
            q = float(qty_s)
            if q < 0:
                neg_cnt += 1
            else:
                pos_cnt += 1
            if sym == "EUR/USD" and eur_m5 and (i % 50 == 0):
                rate = float(rate_s)
                dt = datetime.strptime(dt_s[:19], "%Y-%m-%d %H:%M:%S")
                k_utc = dt.replace(minute=(dt.minute // 5) * 5).strftime("%Y-%m-%d %H:%M")
                dt_est = dt + timedelta(hours=5)
                k_est = dt_est.replace(minute=(dt_est.minute // 5) * 5).strftime("%Y-%m-%d %H:%M")
                if k_utc in eur_m5:
                    err_utc.append(abs(rate - eur_m5[k_utc]))
                if k_est in eur_m5:
                    err_est_to_utc.append(abs(rate - eur_m5[k_est]))

    mean_utc = sum(err_utc) / len(err_utc) if err_utc else None
    mean_est = sum(err_est_to_utc) / len(err_est_to_utc) if err_est_to_utc else None
    inferred_tz = "UTC" if (mean_utc is not None and mean_est is not None and mean_utc <= mean_est) else "EST_UTC-5"
    return {
        "header": header,
        "sample_rows": sample_rows,
        "instruments_top10": dict(sorted(instruments.items(), key=lambda x: -x[1])[:10]),
        "quantity_positive_buy": pos_cnt,
        "quantity_negative_sell": neg_cnt,
        "tz_check_n_utc": len(err_utc),
        "tz_check_mean_abs_diff_utc": round(mean_utc, 6) if mean_utc is not None else None,
        "tz_check_mean_abs_diff_est": round(mean_est, 6) if mean_est is not None else None,
        "inferred_timezone": inferred_tz,
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    hf_check = check_hf_intraday()
    results = {}
    for bot_sym, (duka_sym, scale) in DUKA_SYMBOLS.items():
        results[bot_sym] = download_symbol_2018(bot_sym, duka_sym, scale)
    fxcm_audit = verify_fxcm_format_and_timezone()
    manifest = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "period_utc": [START_UTC.isoformat(), END_UTC.isoformat()],
        "hf_intraday_check": hf_check,
        "symbols": results,
        "fxcm_format_and_timezone_audit": fxcm_audit,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    summary = {
        "hf_intraday_files": hf_check.get("intraday_files_found"),
        "symbols_status": {k: {"status": v["status"], "ticks": v.get("ticks", 0)} for k, v in results.items()},
        "fxcm_tz": fxcm_audit["inferred_timezone"],
        "diff_utc": fxcm_audit["tz_check_mean_abs_diff_utc"],
        "diff_est": fxcm_audit["tz_check_mean_abs_diff_est"],
    }
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
