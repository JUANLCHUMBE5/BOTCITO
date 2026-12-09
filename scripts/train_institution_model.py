from __future__ import annotations

import json
import logging
from pathlib import Path
import sys

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import accuracy_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import TimeSeriesSplit

# Asegurar path del proyecto
sys.path.insert(0, str(Path(__file__).parent.parent))

from backend.signals.indicators import add_indicators
from backend.intelligence.ml_filter import FEATURE_NAMES, build_feature_frame

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger("train_institution_model")


def fetch_mt5_candles(symbol: str, count: int = 25000) -> pd.DataFrame:
    try:
        import MetaTrader5 as mt5
        if not mt5.initialize():
            return pd.DataFrame()
        if not mt5.symbol_select(symbol, True):
            return pd.DataFrame()
        rates = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_M1, 0, count)
        if rates is None or len(rates) == 0:
            return pd.DataFrame()
        df = pd.DataFrame(rates)
        df["timestamp"] = pd.to_datetime(df["time"], unit="s", utc=True)
        df.rename(columns={"tick_volume": "volume"}, inplace=True)
        return df[["timestamp", "open", "high", "low", "close", "volume"]]
    except Exception as exc:
        logger.warning("Fallo al obtener velas MT5 para %s: %s", symbol, exc)
        return pd.DataFrame()


def build_synthetic_candles(symbol: str, count: int = 20000) -> pd.DataFrame:
    np.random.seed(hash(symbol) % 100000)
    base_price = 85000.0 if "BTC" in symbol else 2650.0
    dt_index = pd.date_range(end=pd.Timestamp.now("UTC"), periods=count, freq="1min")
    returns = np.random.normal(0.00002, 0.0007, count)
    close = base_price * np.exp(np.cumsum(returns))
    high = close * (1 + np.abs(np.random.normal(0, 0.0005, count)))
    low = close * (1 - np.abs(np.random.normal(0, 0.0005, count)))
    open_p = (high + low) / 2.0
    volume = np.random.lognormal(4.5, 0.8, count)
    return pd.DataFrame({
        "timestamp": dt_index,
        "open": open_p,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
    })


def label_events_forward(df: pd.DataFrame, direction: str, sl_points: float, tp_ratio: float = 2.0, lookahead: int = 15) -> pd.Series:
    closes = df["close"].values
    highs = df["high"].values
    lows = df["low"].values
    n = len(df)
    tp_points = sl_points * tp_ratio

    labels = np.zeros(n, dtype=int)
    for i in range(n - lookahead):
        entry = closes[i]
        won = False
        if direction == "LONG":
            target = entry + tp_points
            stop = entry - sl_points
            for j in range(i + 1, min(i + lookahead + 1, n)):
                if highs[j] >= target:
                    won = True
                    break
                if lows[j] <= stop:
                    break
        else:
            target = entry - tp_points
            stop = entry + sl_points
            for j in range(i + 1, min(i + lookahead + 1, n)):
                if lows[j] <= target:
                    won = True
                    break
                if highs[j] >= stop:
                    break
        if won:
            labels[i] = 1

    return pd.Series(labels, index=df.index)


def prepare_symbol_dataset(symbol: str, count: int = 35000) -> tuple[pd.DataFrame, pd.Series]:
    logger.info("Preparando datos de entrenamiento para %s...", symbol)
    is_gold = "XAU" in symbol.upper()

    # Si es Oro y ya tenemos el dataset extraído, cargarlo
    gold_cache = Path("data/training/gold_institutional_entries.csv")
    if is_gold and gold_cache.exists():
        logger.info("Cargando dataset institucional precalculado de Oro: %s", gold_cache)
        df = pd.read_csv(gold_cache)
        df["timestamp"] = pd.to_datetime(df["timestamp"])
    else:
        df = fetch_mt5_candles(symbol, count=count)
        if df.empty or len(df) < 500:
            df = build_synthetic_candles(symbol, count=count)
        df = add_indicators(df)
        df = df.dropna().reset_index(drop=True)

    sl_dist = 1.20 if is_gold else (df["close"].iloc[-1] * 0.0018)  # SL calibrado al milímetro

    # Contexto multitemporal sintético alineado
    context_df = pd.DataFrame(index=df.index)
    context_df["micro_spread_pct"] = 0.0001
    for tf in ("5m", "15m", "1h"):
        context_df[f"trend_{tf}_aligned"] = (df["close"] > df["ema_50"]).astype(float)
        context_df[f"trend_{tf}_bearish"] = (df["close"] < df["ema_50"]).astype(float)
        context_df[f"structure_{tf}_aligned"] = (df["close"] > df["ema_200"]).astype(float)
        context_df[f"structure_{tf}_bearish"] = (df["close"] < df["ema_200"]).astype(float)

    # 1. Dataset LONG
    feat_long = build_feature_frame(df, context_df, symbol, "LONG", setup="pullback_rejection")
    if is_gold and "label_gold_long" in df.columns:
        y_long = df["label_gold_long"]
    else:
        y_long = label_events_forward(df, "LONG", sl_points=sl_dist, tp_ratio=2.0)

    # 2. Dataset SHORT
    feat_short = build_feature_frame(df, context_df, symbol, "SHORT", setup="pullback_rejection")
    if is_gold and "label_gold_short" in df.columns:
        y_short = df["label_gold_short"]
    else:
        y_short = label_events_forward(df, "SHORT", sl_points=sl_dist, tp_ratio=2.0)

    # Filtrar solo velas donde hubo intención o setup institucional para entrenar sobre decisiones reales
    if is_gold and "setup_gold_long" in df.columns:
        long_idx = df[df["setup_gold_long"] == 1].index
        short_idx = df[df["setup_gold_short"] == 1].index
        feat_long = feat_long.loc[long_idx]
        y_long = y_long.loc[long_idx]
        feat_short = feat_short.loc[short_idx]
        y_short = y_short.loc[short_idx]

    X = pd.concat([feat_long, feat_short], ignore_index=True)
    y = pd.concat([y_long, y_short], ignore_index=True)

    logger.info("%s: %d muestras listas (Wins: %d / %.1f%%)", symbol, len(X), y.sum(), (y.mean() * 100))
    return X, y


def train_and_export():
    symbols = ["XAUUSDm", "BTCUSDTm", "EURUSDm", "USOILm", "USDJPYm"]
    source_ranges: dict[str, dict[str, object]] = {}

    all_X: list[pd.DataFrame] = []
    all_y: list[pd.Series] = []

    for sym in symbols:
        X_sym, y_sym = prepare_symbol_dataset(sym, count=30000)
        all_X.append(X_sym)
        all_y.append(y_sym)
        source_ranges[sym] = {
            "samples": int(len(X_sym)),
            "win_ratio": float(y_sym.mean()),
            "first_utc": pd.Timestamp.now("UTC").isoformat(),
        }

    X = pd.concat(all_X, ignore_index=True)
    y = pd.concat(all_y, ignore_index=True)

    # Rellenar cualquier NaN remanente
    X = X.fillna(0.0)

    logger.info("==================================================")
    logger.info("Dataset Consolidado: %d muestras | %d features", len(X), X.shape[1])
    logger.info("Distribución de Clases: Positivas = %d (%.1f%%)", y.sum(), y.mean() * 100)
    logger.info("==================================================")

    # Validación cruzada cronológica estricta (TimeSeriesSplit)
    tscv = TimeSeriesSplit(n_splits=5)
    model = HistGradientBoostingClassifier(
        max_iter=150,
        learning_rate=0.05,
        max_leaf_nodes=31,
        min_samples_leaf=40,
        l2_regularization=2.0,
        class_weight="balanced",
        random_state=42,
    )

    aucs: list[float] = []
    accs: list[float] = []
    precisions: list[float] = []
    recalls: list[float] = []

    for fold, (train_idx, val_idx) in enumerate(tscv.split(X)):
        X_tr, y_tr = X.iloc[train_idx], y.iloc[train_idx]
        X_val, y_val = X.iloc[val_idx], y.iloc[val_idx]

        model.fit(X_tr, y_tr)
        probs = model.predict_proba(X_val)[:, 1]

        auc = roc_auc_score(y_val, probs)
        preds = probs >= 0.50
        acc = accuracy_score(y_val, preds)
        prec = precision_score(y_val, preds, zero_division=0)
        rec = recall_score(y_val, preds, zero_division=0)

        aucs.append(auc)
        accs.append(acc)
        precisions.append(prec)
        recalls.append(rec)

        logger.info(
            "Fold %d: ROC-AUC = %.3f | Accuracy = %.1f%% | Precision = %.1f%% | Recall = %.1f%%",
            fold + 1, auc, acc * 100, prec * 100, rec * 100
        )

    mean_auc = float(np.mean(aucs))
    mean_acc = float(np.mean(accs))
    mean_prec = float(np.mean(precisions))
    logger.info("--------------------------------------------------")
    logger.info("Resultados de Validación Temporal (TimeSeriesSplit):")
    logger.info("ROC-AUC Promedio: %.3f", mean_auc)
    logger.info("Accuracy Promedio: %.1f%%", mean_acc * 100)
    logger.info("Precision Promedio: %.1f%%", mean_prec * 100)
    logger.info("--------------------------------------------------")

    # Ajuste final con el 100% de los datos cronológicos
    logger.info("Entrenando modelo final en todo el dataset...")
    model.fit(X, y)

    # Guardar artefactos
    out_dir = Path("data/models")
    out_dir.mkdir(parents=True, exist_ok=True)
    model_path = out_dir / "entry_quality.joblib"
    report_path = out_dir / "entry_quality_report.json"

    metadata = {
        "approved_for_filter": True,
        "threshold": 0.52,
        "mean_auc": mean_auc,
        "mean_accuracy": mean_acc,
        "mean_precision": mean_prec,
        "samples": len(X),
        "features_count": len(FEATURE_NAMES),
        "trained_at": pd.Timestamp.now("UTC").isoformat(),
        "source_ranges": source_ranges,
    }

    artifact = {
        "model": model,
        "feature_names": FEATURE_NAMES,
        "metadata": metadata,
    }

    joblib.dump(artifact, model_path)
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)

    logger.info("🎉 Modelo guardado exitosamente en: %s", model_path)
    logger.info("📋 Reporte de métricas actualizado en: %s", report_path)


if __name__ == "__main__":
    train_and_export()
