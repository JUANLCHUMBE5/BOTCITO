"""ETI Fase 3: Progressive Public Data Acquisition (Hyperliquid userFills, Binance 12m, CFTC COT 2024-2025).

Strictly read-only, zero paid APIs, zero scraping, zero changes to Champion or `rag_trade_memory.json`.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import time
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RAW_DIR = Path("data/external/raw")
NORM_DIR = Path("data/external/normalized")
MANIFEST_PATH = Path("data/external/eti_ingest_manifest.json")

BINANCE_MONTHS = (
    "2024-12", "2025-01", "2025-02", "2025-03", "2025-04", "2025-05",
    "2025-06", "2025-07", "2025-08", "2025-09", "2025-10", "2025-11",
)
COT_KEYWORDS = ("GOLD - COMMODITY", "EURO FX -", "JAPANESE YEN -", "E-MINI S&P 500", "NASDAQ-100", "DJIA", "BITCOIN -")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _http_get(url: str, timeout: int = 25) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "BOTXRP-Research/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _http_post_json(url: str, payload: dict[str, Any], timeout: int = 20) -> Any:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "User-Agent": "BOTXRP-Research/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_hyperliquid_fills(max_accounts: int = 15) -> dict[str, Any]:
    lb_raw = _http_get("https://stats-data.hyperliquid.xyz/Mainnet/leaderboard", timeout=25)
    lb = json.loads(lb_raw.decode("utf-8"))
    rows_lb = lb.get("leaderboardRows", [])
    addrs = [r.get("ethAddress") for r in rows_lb if r.get("ethAddress")][:max_accounts]

    out_csv = NORM_DIR / "hyperliquid_fills_v1.csv"
    total_fills = 0
    closed_events = 0
    total_closed_pnl = 0.0
    total_fees = 0.0
    accounts_ok = 0

    with out_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["trader_anon_id", "coin", "side", "dir", "px", "sz", "time_ms", "fee", "closed_pnl", "event_type", "hash"])
        for addr in addrs:
            try:
                fills = _http_post_json("https://api.hyperliquid.xyz/info", {"type": "userFills", "user": addr})
                if not isinstance(fills, list) or not fills:
                    continue
                accounts_ok += 1
                anon = hashlib.sha256(addr.encode("utf-8")).hexdigest()[:12]
                for f in fills:
                    cpnl = float(f.get("closedPnl", 0.0) or 0.0)
                    fee = float(f.get("fee", 0.0) or 0.0)
                    ev = "PARTIAL_OR_FULL_CLOSE" if abs(cpnl) > 1e-12 else "OPEN_OR_ADD"
                    if abs(cpnl) > 1e-12:
                        closed_events += 1
                    total_closed_pnl += cpnl
                    total_fees += fee
                    total_fills += 1
                    w.writerow([anon, f.get("coin"), f.get("side"), f.get("dir"), f.get("px"), f.get("sz"), f.get("time"), fee, cpnl, ev, f.get("hash")])
                time.sleep(0.15)
            except Exception:
                continue

    raw_bytes = out_csv.read_bytes()
    return {
        "source": "hyperliquid_userFills",
        "status": "OK" if total_fills > 0 else "EMPTY",
        "accounts_requested": len(addrs),
        "accounts_with_fills": accounts_ok,
        "total_fills": total_fills,
        "closed_pnl_events": closed_events,
        "total_closed_pnl_usd": round(total_closed_pnl, 2),
        "total_fees_usd": round(total_fees, 2),
        "file": str(out_csv),
        "bytes": len(raw_bytes),
        "sha256": _sha256_bytes(raw_bytes),
    }


def fetch_binance_funding_12m() -> dict[str, Any]:
    seen_ts: set[str] = set()
    all_rows: list[list[str]] = []
    months_ok = 0
    for ym in BINANCE_MONTHS:
        url = f"https://data.binance.vision/data/futures/um/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-{ym}.zip"
        try:
            zbytes = _http_get(url, timeout=20)
            with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
                csv_text = zf.read(zf.namelist()[0]).decode("utf-8", errors="replace")
            reader = csv.reader(csv_text.splitlines())
            header = next(reader, None)
            for row in reader:
                if row and row[0] not in seen_ts:
                    seen_ts.add(row[0])
                    all_rows.append(row)
            months_ok += 1
        except Exception:
            continue

    all_rows.sort(key=lambda r: int(r[0]) if r[0].isdigit() else 0)
    out_csv = NORM_DIR / "binance_btcusdt_funding_12m.csv"
    with out_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["calc_time_ms", "funding_interval_hours", "last_funding_rate"])
        w.writerows(all_rows)
    raw_bytes = out_csv.read_bytes()
    return {
        "source": "binance_funding_12m",
        "status": "OK" if all_rows else "EMPTY",
        "months_downloaded": months_ok,
        "rows": len(all_rows),
        "file": str(out_csv),
        "bytes": len(raw_bytes),
        "sha256": _sha256_bytes(raw_bytes),
    }


def fetch_cftc_cot_multiyear() -> dict[str, Any]:
    out_csv = NORM_DIR / "cftc_cot_botxrp_7markets.csv"
    kept = 0
    years_ok = 0
    with out_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["market_name", "report_date_yyyy_mm_dd", "open_interest", "noncomm_long", "noncomm_short", "comm_long", "comm_short"])
        for yr in (2024, 2025):
            url = f"https://www.cftc.gov/files/dea/history/deacot{yr}.zip"
            try:
                zbytes = _http_get(url, timeout=30)
                with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
                    txt = zf.read(zf.namelist()[0]).decode("utf-8", errors="replace")
                reader = csv.reader(txt.splitlines())
                next(reader, None)  # header
                for row in reader:
                    if len(row) < 12:
                        continue
                    mkt = row[0].upper()
                    if any(k in mkt for k in COT_KEYWORDS):
                        w.writerow([row[0].strip(), row[2].strip(), row[7].strip(), row[8].strip(), row[9].strip(), row[11].strip(), row[12].strip() if len(row) > 12 else ""])
                        kept += 1
                years_ok += 1
            except Exception:
                continue

    raw_bytes = out_csv.read_bytes()
    return {
        "source": "cftc_cot_2024_2025",
        "status": "OK" if kept > 0 else "EMPTY",
        "years_downloaded": years_ok,
        "rows": kept,
        "file": str(out_csv),
        "bytes": len(raw_bytes),
        "sha256": _sha256_bytes(raw_bytes),
    }


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    NORM_DIR.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    for fn, name in [
        (fetch_hyperliquid_fills, "hyperliquid_userFills"),
        (fetch_binance_funding_12m, "binance_funding_12m"),
        (fetch_cftc_cot_multiyear, "cftc_cot_2024_2025"),
    ]:
        try:
            results.append(fn())
        except Exception as exc:
            results.append({"source": name, "status": "BLOCKED", "error": str(exc)})

    manifest = {"version": "v2", "updated_at_utc": datetime.now(timezone.utc).isoformat(), "connectors": results}
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False))


if __name__ == "__main__":
    main()
