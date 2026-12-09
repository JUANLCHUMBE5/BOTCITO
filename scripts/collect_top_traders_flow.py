from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import time
import urllib.request

import pandas as pd

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger("collect_top_traders")


def fetch_binance_series(
    endpoint: str,
    symbol: str,
    period: str = "5m",
    days: int = 14,
    limit: int = 500,
) -> pd.DataFrame:
    """Descarga datos históricos de la API oficial de futuros de Binance usando paginación."""
    base_url = f"https://fapi.binance.com/futures/data/{endpoint}"
    now_ms = int(time.time() * 1000)
    start_ms = now_ms - (days * 24 * 3600 * 1000)

    records: list[dict] = []
    current_end = now_ms

    logger.info("Descargando %s para %s (%d días)...", endpoint, symbol, days)

    while current_end > start_ms:
        url = (
            f"{base_url}?symbol={symbol}&period={period}&limit={limit}"
            f"&startTime={start_ms}&endTime={current_end}"
        )
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        req = urllib.request.Request(url, headers=headers)

        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                batch = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            logger.warning("Fallo en descarga de %s: %s", endpoint, exc)
            break

        if not batch or not isinstance(batch, list):
            break

        records.extend(batch)

        # La primera fila del batch es la más antigua
        oldest_ts = int(batch[0].get("timestamp", 0))
        if oldest_ts <= start_ms or oldest_ts >= current_end:
            break
        current_end = oldest_ts - 1
        time.sleep(0.15)  # Respetar rate limits

    if not records:
        return pd.DataFrame()

    df = pd.DataFrame(records)
    df.drop_duplicates(subset=["timestamp"], inplace=True)
    df.sort_values(by="timestamp", inplace=True)
    df.reset_index(drop=True, inplace=True)
    return df


def collect_crypto_top_trader_dataset(
    symbol: str = "BTCUSDT",
    days: int = 14,
    output_dir: str = "data/training",
) -> Path:
    """Recolecta el posicionamiento de los top traders y flujo agresivo de mercado."""
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    # 1. Ratio de posiciones netas de los mejores traders
    pos_df = fetch_binance_series("topLongShortPositionRatio", symbol, period="5m", days=days)
    # 2. Ratio de cuentas de los mejores traders
    acc_df = fetch_binance_series("topLongShortAccountRatio", symbol, period="5m", days=days)
    # 3. Flujo agresivo de órdenes a mercado (Taker Buy vs Sell)
    taker_df = fetch_binance_series("takerlongshortRatio", symbol, period="5m", days=days)

    if pos_df.empty:
        logger.error("No se pudo obtener datos de posiciones de top traders.")
        return out_path / f"{symbol}_top_traders_flow.csv"

    # Procesar y estandarizar columnas
    pos_df["timestamp"] = pd.to_datetime(pos_df["timestamp"].astype(int), unit="ms", utc=True)
    long_col = "longAccount" if "longAccount" in pos_df.columns else "longPosition"
    short_col = "shortAccount" if "shortAccount" in pos_df.columns else "shortPosition"
    pos_df["top_position_long_ratio"] = pos_df[long_col].astype(float)
    pos_df["top_position_short_ratio"] = pos_df[short_col].astype(float)
    pos_df["top_position_ls_ratio"] = pos_df["longShortRatio"].astype(float)
    pos_clean = pos_df[["timestamp", "top_position_long_ratio", "top_position_short_ratio", "top_position_ls_ratio"]]

    merged = pos_clean

    if not acc_df.empty:
        acc_df["timestamp"] = pd.to_datetime(acc_df["timestamp"].astype(int), unit="ms", utc=True)
        acc_long_col = "longAccount" if "longAccount" in acc_df.columns else "longPosition"
        acc_short_col = "shortAccount" if "shortAccount" in acc_df.columns else "shortPosition"
        acc_df["top_account_long_ratio"] = acc_df[acc_long_col].astype(float)
        acc_df["top_account_short_ratio"] = acc_df[acc_short_col].astype(float)
        acc_df["top_account_ls_ratio"] = acc_df["longShortRatio"].astype(float)
        acc_clean = acc_df[["timestamp", "top_account_long_ratio", "top_account_short_ratio", "top_account_ls_ratio"]]
        merged = pd.merge(merged, acc_clean, on="timestamp", how="left")

    if not taker_df.empty:
        taker_df["timestamp"] = pd.to_datetime(taker_df["timestamp"].astype(int), unit="ms", utc=True)
        taker_df["taker_buy_vol"] = taker_df["buyVol"].astype(float)
        taker_df["taker_sell_vol"] = taker_df["sellVol"].astype(float)
        taker_df["taker_buy_sell_ratio"] = taker_df["buySellRatio"].astype(float)
        taker_clean = taker_df[["timestamp", "taker_buy_vol", "taker_sell_vol", "taker_buy_sell_ratio"]]
        merged = pd.merge(merged, taker_clean, on="timestamp", how="left")

    file_path = out_path / f"{symbol}_top_traders_flow.csv"
    merged.to_csv(file_path, index=False)
    logger.info("Dataset de flujo de top traders guardado en %s (%d filas)", file_path, len(merged))
    return file_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Recolector de flujo de Top Traders (Binance Futures)")
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--output", default="data/training")
    args = parser.parse_args()

    collect_crypto_top_trader_dataset(
        symbol=args.symbol,
        days=args.days,
        output_dir=args.output,
    )


if __name__ == "__main__":
    main()
