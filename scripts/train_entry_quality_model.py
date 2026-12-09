from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import joblib
import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.base import clone
from sklearn.metrics import precision_score, recall_score, roc_auc_score

from backend.config import load_config
from backend.signals.indicators import add_indicators
from backend.intelligence.ml_filter import (
    FEATURE_NAMES,
    SETUP_NAMES,
    asset_family_for_symbol,
    build_feature_frame,
)


TIMEFRAME_RULES = {"5m": "5min", "15m": "15min", "1h": "60min"}
TIMEFRAME_MINUTES = {"5m": 5, "15m": 15, "1h": 60}


def _read_raw(path: Path, extended_dir: Path | None = None, max_rows: int = 200000) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    if extended_dir is not None:
        ext_path = extended_dir / path.name
        if ext_path.exists():
            ext_df = pd.read_csv(ext_path)
            frames.append(ext_df)
    if path.exists():
        frames.append(pd.read_csv(path))
    if not frames:
        return pd.DataFrame()
    frame = pd.concat(frames, ignore_index=True)
    ts_col = "timestamp" if "timestamp" in frame.columns else "time"
    frame["timestamp"] = pd.to_datetime(frame[ts_col], utc=True, errors="coerce")
    if "volume" not in frame.columns and "tick_volume" in frame.columns:
        frame["volume"] = frame["tick_volume"]
    frame = frame.dropna(subset=["timestamp"]).sort_values("timestamp").drop_duplicates("timestamp").reset_index(drop=True)
    if max_rows > 0 and len(frame) > max_rows:
        frame = frame.iloc[-max_rows:].reset_index(drop=True)
    return frame


def _spread_series(raw: pd.DataFrame) -> pd.Series:
    if "spread_pct" in raw:
        return pd.to_numeric(raw["spread_pct"], errors="coerce").fillna(0.0)
    return pd.Series(0.0, index=raw.index, dtype=float)


def _indicator_frame(raw: pd.DataFrame) -> pd.DataFrame:
    columns = ["timestamp", "open", "high", "low", "close", "volume"]
    enriched = add_indicators(raw[columns].reset_index(drop=True))
    enriched["spread_pct"] = _spread_series(raw).to_numpy()
    return enriched


def _mtf_context(raw: pd.DataFrame, base_timestamps: pd.Series) -> pd.DataFrame:
    base_available = pd.DataFrame({"available_at": base_timestamps + pd.Timedelta(minutes=1)})
    result = pd.DataFrame(index=raw.index)
    source = raw.set_index("timestamp")
    for name, rule in TIMEFRAME_RULES.items():
        aggregated = source.resample(rule, label="left", closed="left").agg({
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "volume": "sum",
        }).dropna().reset_index()
        indicators = add_indicators(aggregated.reset_index(drop=True))
        prior_high = indicators["high"].rolling(20).max().shift(1)
        prior_low = indicators["low"].rolling(20).min().shift(1)
        higher_sequence = (
            (indicators["high"].shift(2) < indicators["high"].shift(1))
            & (indicators["high"].shift(1) < indicators["high"])
            & (indicators["low"].shift(2) < indicators["low"].shift(1))
            & (indicators["low"].shift(1) < indicators["low"])
        )
        lower_sequence = (
            (indicators["high"].shift(2) > indicators["high"].shift(1))
            & (indicators["high"].shift(1) > indicators["high"])
            & (indicators["low"].shift(2) > indicators["low"].shift(1))
            & (indicators["low"].shift(1) > indicators["low"])
        )
        context = pd.DataFrame({
            "available_at": indicators["timestamp"] + pd.Timedelta(minutes=TIMEFRAME_MINUTES[name]),
            f"trend_{name}_aligned": (
                (indicators["close"] > indicators["ema_50"])
                & (indicators["ema_20"] > indicators["ema_50"])
            ).astype(float),
            f"trend_{name}_bearish": (
                (indicators["close"] < indicators["ema_50"])
                & (indicators["ema_20"] < indicators["ema_50"])
            ).astype(float),
            f"structure_{name}_aligned": (
                (indicators["close"] > prior_high) | higher_sequence
            ).astype(float),
            f"structure_{name}_bearish": (
                (indicators["close"] < prior_low) | lower_sequence
            ).astype(float),
        }).sort_values("available_at")
        joined = pd.merge_asof(
            base_available.sort_values("available_at"),
            context,
            on="available_at",
            direction="backward",
        )
        for column in context.columns:
            if column != "available_at":
                result[column] = joined[column].fillna(0.0).to_numpy()
    result["micro_spread_pct"] = _spread_series(raw).to_numpy()
    return result


def _barrier_labels(
    raw: pd.DataFrame,
    direction: str,
    stop_pct: float,
    target_pct: float,
    horizon: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Enter at the next open and measure exit offsets from the signal bar."""
    count = len(raw)
    usable = count - horizon
    full_labels = np.full(count, -1, dtype=np.int8)
    full_valid = np.zeros(count, dtype=bool)
    realized_r = np.full(count, np.nan)
    exit_offsets = np.zeros(count, dtype=int)
    if horizon < 1 or stop_pct <= 0 or target_pct <= 0:
        raise ValueError("Las barreras y el horizonte deben ser positivos.")
    if usable <= 0:
        return full_labels, full_valid, realized_r, exit_offsets
    highs = raw["high"].to_numpy(dtype=float)
    lows = raw["low"].to_numpy(dtype=float)
    opens = raw["open"].to_numpy(dtype=float)
    future_high = sliding_window_view(highs[1:], horizon)[:usable]
    future_low = sliding_window_view(lows[1:], horizon)[:usable]
    entry = opens[1:usable + 1]
    if direction == "LONG":
        target_hits = future_high >= entry[:, None] * (1.0 + target_pct)
        stop_hits = future_low <= entry[:, None] * (1.0 - stop_pct)
    else:
        target_hits = future_low <= entry[:, None] * (1.0 - target_pct)
        stop_hits = future_high >= entry[:, None] * (1.0 + stop_pct)
    sentinel = horizon + 1
    target_first = np.where(target_hits.any(axis=1), target_hits.argmax(axis=1), sentinel)
    stop_first = np.where(stop_hits.any(axis=1), stop_hits.argmax(axis=1), sentinel)
    expired = (target_first == sentinel) & (stop_first == sentinel)
    valid = (expired | (target_first != stop_first)) & np.isfinite(entry) & (entry > 0)
    sign = 1 if direction == "LONG" else -1
    expiry_close = raw["close"].to_numpy(dtype=float)[horizon:]
    expiry_r = sign * (expiry_close - entry) / (np.where(entry > 0, entry, np.nan) * stop_pct)
    returns = np.where(expired, expiry_r, np.where(target_first < stop_first, target_pct / stop_pct, -1.0))
    valid &= np.isfinite(returns)
    full_labels[:usable] = np.where(valid, returns > 0, -1)
    full_valid[:usable] = valid
    realized_r[:usable] = np.where(valid, returns, np.nan)
    exit_offsets[:usable] = np.where(valid, np.minimum(np.minimum(target_first, stop_first) + 1, horizon), 0)
    return full_labels, full_valid, realized_r, exit_offsets


def _sample_uniqueness_weights(indices, exit_offsets, total_bars: int) -> np.ndarray:
    """Average inverse concurrency across each inclusive event interval."""
    starts = np.asarray(indices, dtype=int)
    ends = np.minimum(starts + np.asarray(exit_offsets, dtype=int) + 1, total_bars)
    changes = np.zeros(total_bars + 1, dtype=int)
    np.add.at(changes, starts, 1)
    np.add.at(changes, ends, -1)
    concurrency = changes.cumsum()
    inverse = np.divide(1.0, concurrency, out=np.zeros_like(concurrency, dtype=float), where=concurrency > 0)
    cumulative = np.r_[0.0, inverse.cumsum()]
    return (cumulative[ends] - cumulative[starts]) / (ends - starts)


def _purged_cv_splits(
    timestamps, exit_offsets, n_splits: int = 5, embargo_bars: int = 0, *,
    exit_timestamps=None, embargo_timestamps=None,
):
    """Yield positional splits without crossing a test event's information interval."""
    starts = pd.to_datetime(timestamps, utc=True).to_numpy(dtype="datetime64[ns]")
    bars, positions = np.unique(starts, return_inverse=True)
    if n_splits < 2 or len(bars) < n_splits:
        return
    end_positions = np.minimum(positions + np.asarray(exit_offsets, dtype=int), len(bars) - 1)
    ends = (
        bars[end_positions] if exit_timestamps is None
        else pd.to_datetime(exit_timestamps, utc=True).to_numpy(dtype="datetime64[ns]")
    )
    embargo_ends = (
        bars[np.minimum(np.searchsorted(bars, ends) + embargo_bars, len(bars) - 1)]
        if embargo_timestamps is None
        else pd.to_datetime(embargo_timestamps, utc=True).to_numpy(dtype="datetime64[ns]")
    )
    for fold in np.array_split(bars, n_splits):
        test = (starts >= fold[0]) & (starts <= fold[-1])
        train = (ends < fold[0]) | (starts > max(ends[test].max(), embargo_ends[test].max()))
        yield np.flatnonzero(train & ~test), np.flatnonzero(test)


def _training_weights(samples: pd.DataFrame) -> np.ndarray:
    weights = np.empty(len(samples))
    for positions in samples.groupby("symbol", sort=False).indices.values():
        events = samples.iloc[positions]
        starts = events["bar_index"].to_numpy(dtype=int)
        offsets = events["exit_offset"].to_numpy(dtype=int)
        weights[positions] = _sample_uniqueness_weights(starts, offsets, int((starts + offsets).max()) + 1)
    return weights / weights.mean()


def _split_mask(row_number: np.ndarray, total: int, horizon: int) -> np.ndarray:
    train_end = int(total * 0.70)
    validation_end = int(total * 0.85)
    split = np.full(total, "discard", dtype=object)
    split[row_number < train_end - horizon] = "train"
    split[(row_number >= train_end + horizon) & (row_number < validation_end - horizon)] = "validation"
    split[row_number >= validation_end + horizon] = "test"
    return split


def _candidate_masks(
    frame: pd.DataFrame,
    context: pd.DataFrame,
    direction: str,
) -> dict[str, pd.Series]:
    """Vectorized equivalent of the experimental trigger families."""
    long_side = direction == "LONG"
    close = frame["close"]
    open_price = frame["open"]
    previous = frame.shift(1)
    candle = close > open_price if long_side else close < open_price
    momentum = frame["momentum_5"] > 0 if long_side else frame["momentum_5"] < 0
    trend_15_long = context["trend_15m_aligned"].astype(bool)
    trend_15_short = context["trend_15m_bearish"].astype(bool)
    trend_1h_long = context["trend_1h_aligned"].astype(bool)
    trend_1h_short = context["trend_1h_bearish"].astype(bool)
    context_ok = (
        (~trend_15_short & ~(trend_1h_short & ~trend_15_long))
        if long_side
        else (~trend_15_long & ~(trend_1h_long & ~trend_15_short))
    )
    bullish_pullback = (
        (frame["close"].shift(1) < frame["open"].shift(1))
        | (frame["close"].shift(2) < frame["open"].shift(2))
    )
    bearish_pullback = (
        (frame["close"].shift(1) > frame["open"].shift(1))
        | (frame["close"].shift(2) > frame["open"].shift(2))
    )
    if long_side:
        ema_cross = (
            (previous["ema_9"] <= previous["ema_20"])
            & (frame["ema_9"] > frame["ema_20"])
            & candle & momentum & context_ok
        )
        breakout = (
            (close > frame["breakout_high_20"])
            & candle & momentum & context_ok
        )
        pullback = (
            (frame["distance_from_ema20_pct"].abs() <= 0.004)
            & ~trend_15_short & (trend_15_long | trend_1h_long) & momentum
            & (frame["is_bullish_pinbar"] | frame["is_bullish_engulfing"])
        )
        rsi_reversal = (frame["rsi_14"] <= 35) & candle & momentum & context_ok
        macd = (
            (previous["macd"] <= previous["macd_signal"])
            & (frame["macd"] > frame["macd_signal"])
            & candle & momentum & context_ok
        )
        continuation = (
            trend_15_long & (close > frame["ema_20"]) & momentum & candle
            & (frame["candle_body_pct"] >= np.maximum(frame["atr_pct"] * 0.25, 0.00015))
            & bullish_pullback
        )
        mean_reversion = (
            (frame["distance_from_ema20_pct"] <= -0.006) & candle & momentum & context_ok
        )
        pivot_low = previous["low"] <= pd.concat(
            [frame["low"].shift(step) for step in range(2, 7)], axis=1
        ).min(axis=1)
        swing = pivot_low & candle & (close > previous["high"])
    else:
        ema_cross = (
            (previous["ema_9"] >= previous["ema_20"])
            & (frame["ema_9"] < frame["ema_20"])
            & candle & momentum & context_ok
        )
        breakout = (
            (close < frame["breakout_low_20"])
            & candle & momentum & context_ok
        )
        pullback = (
            (frame["distance_from_ema20_pct"].abs() <= 0.004)
            & ~trend_15_long & (trend_15_short | trend_1h_short) & momentum
            & (frame["is_bearish_pinbar"] | frame["is_bearish_engulfing"])
        )
        rsi_reversal = (frame["rsi_14"] >= 65) & candle & momentum & context_ok
        macd = (
            (previous["macd"] >= previous["macd_signal"])
            & (frame["macd"] < frame["macd_signal"])
            & candle & momentum & context_ok
        )
        continuation = (
            trend_15_short & (close < frame["ema_20"]) & momentum & candle
            & (frame["candle_body_pct"] >= np.maximum(frame["atr_pct"] * 0.25, 0.00015))
            & bearish_pullback
        )
        mean_reversion = (
            (frame["distance_from_ema20_pct"] >= 0.006) & candle & momentum & context_ok
        )
        pivot_high = previous["high"] >= pd.concat(
            [frame["high"].shift(step) for step in range(2, 7)], axis=1
        ).max(axis=1)
        swing = pivot_high & candle & (close < previous["low"])
    impulse = (
        frame["candle_body_pct"] >= np.maximum(frame["atr_pct"] * 0.6, 0.0004)
    ) & candle & momentum & context_ok
    return {
        "ema_cross": ema_cross,
        "breakout": breakout,
        "pullback_rejection": pullback,
        "rsi_reversal": rsi_reversal,
        "macd_momentum": macd,
        "trend_continuation": continuation,
        "mean_reversion": mean_reversion,
        "candle_impulse": impulse,
        "swing_reversal": swing,
    }


def build_samples(
    raw: pd.DataFrame,
    symbol: str,
    stop_pct: float,
    target_pct: float,
    horizon: int,
) -> pd.DataFrame:
    indicators = _indicator_frame(raw)
    context = _mtf_context(raw, indicators["timestamp"])
    chunks: list[pd.DataFrame] = []
    row_number = np.arange(len(raw))
    split = _split_mask(row_number, len(raw), horizon)
    warm = row_number >= 250
    for direction in ("LONG", "SHORT"):
        labels, valid, realized_r, exit_offsets = _barrier_labels(raw, direction, stop_pct, target_pct, horizon)
        candidate_masks = _candidate_masks(indicators, context, direction)
        base_features = build_feature_frame(indicators, context, symbol, direction)
        for setup in SETUP_NAMES:
            selected = valid & warm & (split != "discard") & candidate_masks[setup].fillna(False).to_numpy()
            features = base_features.loc[selected].copy()
            features[f"setup_{setup}"] = 1.0
            features["label"] = labels[selected]
            features["timestamp"] = indicators.loc[selected, "timestamp"].to_numpy()
            features["bar_index"] = row_number[selected]
            features["exit_offset"] = exit_offsets[selected]
            features["realized_r"] = realized_r[selected]
            exits = row_number[selected] + exit_offsets[selected]
            features["exit_timestamp"] = indicators["timestamp"].iloc[exits].to_numpy()
            features["embargo_timestamp"] = indicators["timestamp"].iloc[
                np.minimum(exits + horizon, len(raw) - 1)
            ].to_numpy()
            features["symbol"] = symbol
            features["direction"] = direction
            features["setup"] = setup
            features["reward_risk"] = target_pct / max(stop_pct, 1e-9)
            features["split"] = split[selected]
            chunks.append(features)
    return pd.concat(chunks, ignore_index=True)


def _metrics(
    y_true: np.ndarray,
    probability: np.ndarray,
    realized_r: np.ndarray,
    threshold: float,
) -> dict[str, float | int]:
    selected = probability >= threshold
    predictions = selected.astype(np.int8)
    selected_count = int(selected.sum())
    precision = float(precision_score(y_true, predictions, zero_division=0))
    recall = float(recall_score(y_true, predictions, zero_division=0))
    auc = float(roc_auc_score(y_true, probability)) if len(np.unique(y_true)) > 1 else 0.5
    selected_expectancy = (
        float(np.mean(realized_r[selected]))
        if selected_count
        else -1.0
    )
    baseline_expectancy = float(np.mean(realized_r))
    return {
        "rows": int(len(y_true)),
        "positive_rate": round(float(np.mean(y_true)), 6),
        "auc": round(auc, 6),
        "threshold": round(float(threshold), 6),
        "selected": selected_count,
        "coverage": round(float(selected_count / max(len(y_true), 1)), 6),
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "gross_expectancy_r": round(selected_expectancy, 6),
        "baseline_expectancy_r": round(baseline_expectancy, 6),
    }


def _select_threshold(
    y_true: np.ndarray,
    probability: np.ndarray,
    realized_r: np.ndarray,
    minimum_floor: int = 300,
) -> float:
    capped_floor = min(minimum_floor, max(1, int(len(y_true) * 0.25)))
    minimum_selected = max(capped_floor, int(len(y_true) * 0.03))
    candidates: list[tuple[float, float, int, float]] = []
    for threshold in np.arange(0.50, 0.801, 0.01):
        selected = probability >= threshold
        count = int(selected.sum())
        if count < minimum_selected:
            continue
        precision = float(y_true[selected].mean())
        expectancy = float(np.mean(realized_r[selected]))
        candidates.append((expectancy, float(threshold), count, precision))
    if not candidates:
        return 0.60
    return max(candidates, key=lambda item: (item[0], item[2]))[1]


def _family_artifact_paths(output_path: Path, report_path: Path, family: str) -> tuple[Path, Path]:
    fam_output = output_path.with_name(f"{output_path.stem}_{family}{output_path.suffix}")
    if report_path.stem.endswith("_report"):
        base_stem = report_path.stem[: -len("_report")]
        fam_report = report_path.with_name(f"{base_stem}_{family}_report{report_path.suffix}")
    else:
        fam_report = report_path.with_name(f"{report_path.stem}_{family}{report_path.suffix}")
    return fam_output, fam_report


def _train_and_save(
    dataset: pd.DataFrame,
    source_ranges: dict[str, dict[str, Any]],
    output_path: Path,
    report_path: Path,
    asset_family: str | None = None,
) -> dict[str, Any] | None:
    if dataset.empty:
        return None
    train = dataset[dataset["split"] == "train"]
    validation = dataset[dataset["split"] == "validation"]
    test = dataset[dataset["split"] == "test"]
    validation = validation[validation["exit_timestamp"] < test["timestamp"].min()]
    train = train[train["exit_timestamp"] < validation["timestamp"].min()]
    if train.empty or validation.empty or test.empty or train["label"].nunique() < 2:
        return None

    model = HistGradientBoostingClassifier(
        learning_rate=0.05,
        max_iter=220,
        max_leaf_nodes=15,
        min_samples_leaf=80,
        l2_regularization=1.0,
        class_weight="balanced",
        random_state=42,
    )
    model.fit(train[FEATURE_NAMES], train["label"].astype(int), sample_weight=_training_weights(train))
    cv_metrics = []
    horizon = max((source.get("horizon_bars", 0) for source in source_ranges.values()), default=0)
    for fit_idx, eval_idx in _purged_cv_splits(
        train["timestamp"], train["exit_offset"], embargo_bars=horizon,
        exit_timestamps=train["exit_timestamp"], embargo_timestamps=train["embargo_timestamp"],
    ):
        fit, evaluation = train.iloc[fit_idx], train.iloc[eval_idx]
        if fit["label"].nunique() < 2:
            continue
        fold_model = clone(model).fit(
            fit[FEATURE_NAMES], fit["label"].astype(int), sample_weight=_training_weights(fit),
        )
        cv_metrics.append({
            "train_rows": len(fit),
            **_metrics(
                evaluation["label"].to_numpy(dtype=int),
                fold_model.predict_proba(evaluation[FEATURE_NAMES])[:, 1],
                evaluation["realized_r"].to_numpy(dtype=float),
                0.5,
            ),
        })
    validation_probability = model.predict_proba(validation[FEATURE_NAMES])[:, 1]
    threshold = _select_threshold(
        validation["label"].to_numpy(dtype=int),
        validation_probability,
        validation["realized_r"].to_numpy(dtype=float),
        minimum_floor=50 if asset_family else 300,
    )
    test_probability = model.predict_proba(test[FEATURE_NAMES])[:, 1]
    validation_metrics = _metrics(
        validation["label"].to_numpy(dtype=int),
        validation_probability,
        validation["realized_r"].to_numpy(dtype=float),
        threshold,
    )
    test_metrics = _metrics(
        test["label"].to_numpy(dtype=int),
        test_probability,
        test["realized_r"].to_numpy(dtype=float),
        threshold,
    )
    approved = bool(
        float(test_metrics["auc"]) >= 0.52
        and float(test_metrics["gross_expectancy_r"]) >= 0.05
        and float(test_metrics["gross_expectancy_r"]) >= float(test_metrics["baseline_expectancy_r"]) + 0.03
        and float(test_metrics["coverage"]) >= 0.03
    )
    metadata: dict[str, Any] = {
        "version": 3,
        "trained_at_utc": datetime.now(timezone.utc).isoformat(),
        "model_type": "HistGradientBoostingClassifier",
        "label": "positive realized R at the first barrier",
        "purged_cv": {"n_splits": 5, "embargo_bars_by_symbol": {
            symbol: source["horizon_bars"] for symbol, source in source_ranges.items() if "horizon_bars" in source
        }, "folds": cv_metrics},
        "threshold": threshold,
        "approved_for_filter": approved,
        "source_ranges": source_ranges,
        "train_rows": int(len(train)),
        "validation": validation_metrics,
        "test": test_metrics,
    }
    if asset_family:
        metadata["asset_family"] = asset_family
    artifact = {"model": model, "feature_names": FEATURE_NAMES, "metadata": metadata}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, output_path)
    report_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return metadata


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Entrena filtro de calidad de entradas con historia MT5")
    parser.add_argument("--config", default="config/settings.json")
    parser.add_argument("--input", default="data/training/raw")
    parser.add_argument("--extended-input", default="data/training/raw_extended")
    parser.add_argument("--max-rows", type=int, default=200000)
    parser.add_argument("--all-symbols", action="store_true")
    parser.add_argument("--by-family", action="store_true")
    parser.add_argument("--output", default="data/models/entry_quality.joblib")
    parser.add_argument("--report", default="data/models/entry_quality_report.json")
    parser.add_argument("--processed", default="data/training/processed")
    args = parser.parse_args(argv)
    config = load_config(args.config)
    input_dir = Path(args.input)
    extended_dir = Path(args.extended_input) if args.extended_input else None
    processed_dir = Path(args.processed)
    processed_dir.mkdir(parents=True, exist_ok=True)
    samples: list[pd.DataFrame] = []
    trained_symbols: list[str] = []
    source_ranges: dict[str, dict[str, Any]] = {}
    symbols = list(config.symbols)
    if args.all_symbols:
        for csv_path in sorted(input_dir.glob("*_M1.csv.gz")):
            sym = csv_path.name.replace("_M1.csv.gz", "")
            if sym not in symbols:
                symbols.append(sym)
    for symbol in symbols:
        if not args.all_symbols and not config.strategy.execution_enabled_for_symbol(symbol):
            continue
        path = input_dir / f"{symbol}_M1.csv.gz"
        if not path.is_file() and (extended_dir is None or not (extended_dir / path.name).is_file()):
            if config.strategy.execution_enabled_for_symbol(symbol):
                print(f"ADVERTENCIA: falta el CSV de datos crudos para {symbol} ({path.name}).")
            continue
        raw = _read_raw(path, extended_dir=extended_dir, max_rows=args.max_rows)
        if raw.empty:
            continue
        family = asset_family_for_symbol(symbol)
        is_forex = family == "forex"
        stop_pct = float(config.strategy.value_for_symbol(symbol, "fixed_stop_loss_pct", config.strategy.stop_loss_pct))
        if is_forex:
            stop_pct = max(stop_pct, 0.0015)
        target_pct = float(config.strategy.value_for_symbol(symbol, "trailing_activation_pct", config.strategy.trailing_activation_pct))
        target_pct = max(target_pct, stop_pct * 2.0)
        horizon = 60 if family == "crypto" else (180 if is_forex else 90)
        symbol_samples = build_samples(raw, symbol, stop_pct, target_pct, horizon)
        symbol_samples.to_csv(
            processed_dir / f"{symbol}_entry_samples.csv.gz",
            index=False,
            compression="gzip",
        )
        trained_symbols.append(symbol)
        samples.append(symbol_samples)
        source_ranges[symbol] = {
            "raw_rows": int(len(raw)),
            "samples": int(len(symbol_samples)),
            "win_ratio": round(float(symbol_samples["label"].mean()), 6) if not symbol_samples.empty else 0.0,
            "first_utc": raw["timestamp"].iloc[0].isoformat(),
            "last_utc": raw["timestamp"].iloc[-1].isoformat(),
            "stop_pct": stop_pct,
            "target_pct": target_pct,
            "horizon_bars": horizon,
        }

    output_path = Path(args.output)
    report_path = Path(args.report)

    if args.by_family:
        family_samples: dict[str, list[pd.DataFrame]] = {}
        family_ranges: dict[str, dict[str, dict[str, Any]]] = {}
        for symbol, symbol_df in zip(trained_symbols, samples):
            if symbol_df.empty:
                continue
            family = asset_family_for_symbol(symbol)
            family_samples.setdefault(family, []).append(symbol_df)
            family_ranges.setdefault(family, {})[symbol] = source_ranges[symbol]
        family_reports: dict[str, dict[str, Any]] = {}
        for family, family_chunks in sorted(family_samples.items()):
            family_dataset = pd.concat(family_chunks, ignore_index=True)
            fam_output, fam_report = _family_artifact_paths(output_path, report_path, family)
            metadata = _train_and_save(
                family_dataset,
                family_ranges[family],
                fam_output,
                fam_report,
                asset_family=family,
            )
            if metadata is not None:
                family_reports[family] = metadata
        print(json.dumps(family_reports, indent=2))
        return

    if not samples:
        raise ValueError("No se encontraron muestras de entrenamiento para los símbolos seleccionados.")
    dataset = pd.concat(samples, ignore_index=True)
    metadata = _train_and_save(dataset, source_ranges, output_path, report_path)
    if metadata is None:
        raise ValueError("No hay suficientes muestras divididas en train/validation/test para entrenar.")
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
