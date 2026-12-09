from __future__ import annotations

import argparse
from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import MetaTrader5 as mt5
import pandas as pd
import requests


def month_starts(start: str, end: str) -> list[pd.Timestamp]:
    first = pd.Timestamp(f"{start}-01", tz="UTC")
    last = pd.Timestamp(f"{end}-01", tz="UTC")
    return list(pd.date_range(first, last, freq="MS"))


def download_binance_btc(start: str, end: str) -> pd.DataFrame:
    chunks: list[pd.DataFrame] = []
    columns = [
        "open_time", "open", "high", "low", "close", "volume",
        "close_time", "quote_volume", "trades", "taker_base", "taker_quote", "ignore",
    ]
    for month in month_starts(start, end):
        ym = month.strftime("%Y-%m")
        url = f"https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1m/BTCUSDT-1m-{ym}.zip"
        response = requests.get(url, timeout=90)
        response.raise_for_status()
        with ZipFile(BytesIO(response.content)) as archive:
            filename = archive.namelist()[0]
            frame = pd.read_csv(archive.open(filename), header=None, names=columns)
        raw_time = pd.to_numeric(frame["open_time"], errors="coerce")
        unit = "us" if float(raw_time.dropna().median()) > 1e14 else "ms"
        frame["timestamp"] = pd.to_datetime(raw_time, unit=unit, utc=True)
        frame["spread_pct"] = 0.0
        chunks.append(frame[["timestamp", "open", "high", "low", "close", "volume", "spread_pct"]])
        print(f"Binance BTCUSDT {ym}: {len(frame)} velas")
    return pd.concat(chunks, ignore_index=True)


def download_exness_eurusd_ticks(start: str, end: str) -> pd.DataFrame:
    chunks: list[pd.DataFrame] = []
    if not mt5.initialize():
        raise RuntimeError(f"No se pudo iniciar MT5: {mt5.last_error()}")
    try:
        for month in month_starts(start, end):
            next_month = month + pd.offsets.MonthBegin(1)
            ticks = mt5.copy_ticks_range(
                "EURUSDm",
                month.to_pydatetime(),
                next_month.to_pydatetime(),
                mt5.COPY_TICKS_INFO,
            )
            if ticks is None or len(ticks) == 0:
                print(f"Exness EURUSDm {month:%Y-%m}: sin ticks")
                continue
            tick_frame = pd.DataFrame(ticks)
            tick_frame = tick_frame[(tick_frame["bid"] > 0) & (tick_frame["ask"] > 0)].copy()
            tick_frame["timestamp"] = pd.to_datetime(tick_frame["time_msc"], unit="ms", utc=True)
            tick_frame["mid"] = (tick_frame["bid"] + tick_frame["ask"]) / 2.0
            tick_frame["spread_pct_tick"] = (tick_frame["ask"] - tick_frame["bid"]) / tick_frame["ask"]
            tick_frame = tick_frame.set_index("timestamp")
            bars = tick_frame.resample("1min").agg(
                open=("mid", "first"),
                high=("mid", "max"),
                low=("mid", "min"),
                close=("mid", "last"),
                volume=("mid", "count"),
                spread_pct=("spread_pct_tick", "median"),
            ).dropna().reset_index()
            chunks.append(bars)
            print(f"Exness EURUSDm {month:%Y-%m}: {len(ticks)} ticks -> {len(bars)} velas")
    finally:
        mt5.shutdown()
    if not chunks:
        raise RuntimeError("No se obtuvo historia EURUSDm")
    return pd.concat(chunks, ignore_index=True)


def merge_prefer_broker(external: pd.DataFrame, broker: pd.DataFrame) -> pd.DataFrame:
    external = external.copy()
    broker = broker.copy()
    external["priority"] = 0
    broker["priority"] = 1
    combined = pd.concat([external, broker], ignore_index=True)
    combined["timestamp"] = pd.to_datetime(combined["timestamp"], utc=True)
    combined = combined.sort_values(["timestamp", "priority"]).drop_duplicates("timestamp", keep="last")
    return combined.drop(columns="priority").sort_values("timestamp").reset_index(drop=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Amplía la historia con Binance y ticks Exness")
    parser.add_argument("--start", default="2025-01")
    parser.add_argument("--end", default="2026-06")
    parser.add_argument("--raw", default="data/training/raw")
    parser.add_argument("--output", default="data/training/raw_extended")
    args = parser.parse_args()
    raw_dir = Path(args.raw)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    broker_btc = pd.read_csv(raw_dir / "BTCUSDTm_M1.csv.gz")
    broker_eur = pd.read_csv(raw_dir / "EURUSDm_M1.csv.gz")
    binance_btc = download_binance_btc(args.start, args.end)
    exness_eur = download_exness_eurusd_ticks(args.start, args.end)
    btc = merge_prefer_broker(binance_btc, broker_btc)
    eur = merge_prefer_broker(exness_eur, broker_eur)
    btc.to_csv(output_dir / "BTCUSDTm_M1.csv.gz", index=False, compression="gzip")
    eur.to_csv(output_dir / "EURUSDm_M1.csv.gz", index=False, compression="gzip")
    manifest = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "sources": {
            "BTCUSDTm": "Binance BTCUSDT public klines + Exness MT5 broker bars (broker preferred on overlap)",
            "EURUSDm": "Exness MT5 historical ticks aggregated to M1 + broker bars",
        },
        "datasets": {
            "BTCUSDTm": {"rows": len(btc), "first": str(btc.timestamp.iloc[0]), "last": str(btc.timestamp.iloc[-1])},
            "EURUSDm": {"rows": len(eur), "first": str(eur.timestamp.iloc[0]), "last": str(eur.timestamp.iloc[-1])},
        },
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()

