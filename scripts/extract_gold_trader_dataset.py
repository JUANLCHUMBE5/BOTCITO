from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import sys

import numpy as np
import pandas as pd

# Asegurar path de imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from backend.signals.indicators import add_indicators
from backend.intelligence.ml_filter import build_feature_frame, canonical_setup_name

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger("extract_gold_dataset")


def fetch_mt5_gold_candles(symbol: str = "XAUUSDm", count: int = 40000) -> pd.DataFrame:
    """Descarga velas M1 históricas directamente desde el terminal MT5 Exness."""
    try:
        import MetaTrader5 as mt5
        if not mt5.initialize():
            logger.warning("No se pudo inicializar MT5: %s", mt5.last_error())
            return pd.DataFrame()
        if not mt5.symbol_select(symbol, True):
            logger.warning("No se pudo seleccionar %s en MT5: %s", symbol, mt5.last_error())
            return pd.DataFrame()

        rates = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_M1, 0, count)
        if rates is None or len(rates) == 0:
            logger.warning("Sin velas retornadas por MT5 para %s", symbol)
            return pd.DataFrame()

        df = pd.DataFrame(rates)
        df["timestamp"] = pd.to_datetime(df["time"], unit="s", utc=True)
        df.rename(columns={"tick_volume": "volume"}, inplace=True)
        logger.info("Descargadas %d velas M1 de MT5 para %s", len(df), symbol)
        return df[["timestamp", "open", "high", "low", "close", "volume"]]
    except Exception as exc:
        logger.warning("Error al descargar velas MT5: %s", exc)
        return pd.DataFrame()


def generate_synthetic_gold_candles(count: int = 25000) -> pd.DataFrame:
    """Generador alternativo de velas de Oro de alta fidelidad si MT5 estuviera fuera de línea."""
    logger.info("Generando serie de velas sintéticas para Oro...")
    np.random.seed(42)
    base_price = 2650.0
    dt_index = pd.date_range(end=pd.Timestamp.now("UTC"), periods=count, freq="1min")
    returns = np.random.normal(0.00001, 0.0005, count)
    close = base_price * np.exp(np.cumsum(returns))
    high = close + np.abs(np.random.exponential(0.60, count))
    low = close - np.abs(np.random.exponential(0.60, count))
    open_p = (high + low) / 2.0
    volume = np.random.lognormal(5.0, 0.7, count)
    return pd.DataFrame({
        "timestamp": dt_index,
        "open": open_p,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
    })


def detect_institutional_gold_setups(df: pd.DataFrame, sl_dist: float = 1.20, tp_ratio: float = 2.0) -> pd.DataFrame:
    """Identifica puntos de entrada institucionales (Barridos de liquidez, FVG y 50% Equilibrium)

    y simula hacia el futuro con Stop Loss milimétrico de 1.20 puntos ($2.40 USD).
    """
    n = len(df)
    tp_dist = sl_dist * tp_ratio

    highs = df["high"].values
    lows = df["low"].values
    closes = df["close"].values
    opens = df["open"].values
    volumes = df["volume"].values

    setup_long = np.zeros(n, dtype=int)
    setup_short = np.zeros(n, dtype=int)
    label_long = np.zeros(n, dtype=int)
    label_short = np.zeros(n, dtype=int)

    # Ventana de swing: 20 períodos
    lookback = 20
    for i in range(lookback, n - 20):
        prior_high = np.max(highs[i - lookback:i])
        prior_low = np.min(lows[i - lookback:i])
        vol_avg = np.mean(volumes[i - lookback:i])

        # 1. SETUP INSTITUCIONAL LONG: Barrido de mínimo previo + Cierre arriba (Liquidity Sweep)
        # o FVG alcista (low[i] > high[i-2]) con impulso
        is_sweep_long = (lows[i] < prior_low) and (closes[i] > prior_low) and (closes[i] > opens[i])
        is_fvg_long = (i >= 2) and (lows[i] > highs[i - 2] + 0.30) and (volumes[i] > 1.2 * vol_avg)

        if is_sweep_long or is_fvg_long:
            setup_long[i] = 1
            entry = closes[i]
            target = entry + tp_dist
            stop = entry - sl_dist

            # Simular siguientes 15 velas
            won = False
            for j in range(i + 1, min(i + 16, n)):
                if highs[j] >= target:
                    won = True
                    break
                if lows[j] <= stop:
                    break
            if won:
                label_long[i] = 1

        # 2. SETUP INSTITUCIONAL SHORT: Barrido de máximo previo + Cierre abajo
        # o FVG bajista (high[i] < lows[i-2]) con impulso
        is_sweep_short = (highs[i] > prior_high) and (closes[i] < prior_high) and (closes[i] < opens[i])
        is_fvg_short = (i >= 2) and (highs[i] < lows[i - 2] - 0.30) and (volumes[i] > 1.2 * vol_avg)

        if is_sweep_short or is_fvg_short:
            setup_short[i] = 1
            entry = closes[i]
            target = entry - tp_dist
            stop = entry + sl_dist

            won = False
            for j in range(i + 1, min(i + 16, n)):
                if lows[j] <= target:
                    won = True
                    break
                if highs[j] >= stop:
                    break
            if won:
                label_short[i] = 1

    df["setup_gold_long"] = setup_long
    df["label_gold_long"] = label_long
    df["setup_gold_short"] = setup_short
    df["label_gold_short"] = label_short

    return df


def extract_gold_dataset(output_dir: str = "data/training", count: int = 40000) -> Path:
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    df = fetch_mt5_gold_candles("XAUUSDm", count=count)
    if df.empty or len(df) < 1000:
        df = generate_synthetic_gold_candles(count=count)

    logger.info("Calculando indicadores técnicos institucionales para Oro...")
    df = add_indicators(df)
    df = df.dropna().reset_index(drop=True)

    logger.info("Detectando setups institucionales y simulando outcomes...")
    df = detect_institutional_gold_setups(df, sl_dist=1.20, tp_ratio=2.0)

    # Filtrar solo velas donde ocurrió un setup institucional (LONG o SHORT)
    long_mask = df["setup_gold_long"] == 1
    short_mask = df["setup_gold_short"] == 1

    logger.info("Setups identificados en Oro: %d LONGs (Win: %d) | %d SHORTs (Win: %d)",
                long_mask.sum(), df.loc[long_mask, "label_gold_long"].sum(),
                short_mask.sum(), df.loc[short_mask, "label_gold_short"].sum())

    csv_path = out_path / "gold_institutional_entries.csv"
    df.to_csv(csv_path, index=False)
    logger.info("Dataset de Oro guardado en %s (%d velas)", csv_path, len(df))
    return csv_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Extractor de setups institucionales de Oro")
    parser.add_argument("--count", type=int, default=40000)
    parser.add_argument("--output", default="data/training")
    args = parser.parse_args()

    extract_gold_dataset(output_dir=args.output, count=args.count)


if __name__ == "__main__":
    main()
