"""NOTA DE CONSOLIDACIÓN ML: este módulo es la implementación OPERATIVA del
filtro ML en producción (EntryQualityModel, FEATURE_NAMES, build_feature_frame).
Existe una arquitectura alternativa en construcción bajo ``backend/ml/``
(data/features/feedback/registry/serving); es el objetivo de consolidación
futura. NO mover código entre ambos sin una pasada de migración dedicada.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import math
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd


SETUP_NAMES = [
    "ema_cross",
    "breakout",
    "pullback_rejection",
    "rsi_reversal",
    "macd_momentum",
    "trend_continuation",
    "mean_reversion",
    "candle_impulse",
    "swing_reversal",
]

ASSET_FAMILIES = ("gold", "crypto", "indices", "energy", "forex")

_GOLD_TOKENS = ("XAU", "GOLD", "XAG", "SILVER")
_CRYPTO_TOKENS = ("BTC", "ETH", "SOL", "XRP", "BNB", "ADA", "DOGE")
_INDICES_TOKENS = ("USTEC", "US30", "US500", "NAS", "SPX", "SP500", "NDX", "DAX", "DJ30", "US100")
_ENERGY_TOKENS = ("USOIL", "UKOIL", "OIL", "WTI", "BRENT", "NGAS")
_FOREX_TOKENS = (
    "EUR", "GBP", "JPY", "AUD", "CAD", "CHF", "NZD",
    "CNH", "MXN", "ZAR", "SGD", "HKD", "NOK", "SEK", "PLN", "TRY",
)
_STABLECOIN_TOKENS = ("USDT", "USDC", "BUSD", "TUSD", "FDUSD")


def asset_family_for_symbol(symbol: str) -> str:
    """Map a trading symbol to its asset-class family for ML model routing."""
    sym = str(symbol or "").strip().upper()
    if not sym:
        return "general"
    if any(token in sym for token in _GOLD_TOKENS):
        return "gold"
    if any(token in sym for token in _CRYPTO_TOKENS):
        return "crypto"
    if any(token in sym for token in _INDICES_TOKENS):
        return "indices"
    if any(token in sym for token in _ENERGY_TOKENS):
        return "energy"
    if any(token in sym for token in _FOREX_TOKENS) or (
        "USD" in sym and not any(st in sym for st in _STABLECOIN_TOKENS)
    ):
        return "forex"
    return "general"


def canonical_setup_name(setup: str) -> str:
    """Mapea nombres especializados al contrato común usado al entrenar ML."""
    value = str(setup or "").lower()
    if value in SETUP_NAMES:
        return value
    if any(token in value for token in ("ema_pullback", "htf_trend_pullback", "smc_fvg_fib", "volume_profile_poc", "equilibrium_50")):
        return "pullback_rejection"
    if "trend_continuation" in value or "_trend_" in value:
        return "trend_continuation"
    if any(token in value for token in ("impulse_breakout", "momentum_breakout", "range_breakout", "orb_breakout", "volume_imbalance")):
        return "breakout"
    if "early_impulse" in value or "big_candle" in value:
        return "candle_impulse"
    if "liquidity_hunt" in value or "liquidity_sweep" in value:
        return "swing_reversal"
    if "grid" in value or "mean_reversion" in value:
        return "mean_reversion"
    if any(token in value for token in ("wave_exhaustion", "support_rebound", "resistance_rebound", "hammer", "shooting_star")):
        return "swing_reversal"
    return ""


def allow_paper_btc_impulse_ml_override(
    trading_mode: str,
    symbol: str,
    setup: str,
    score: float,
) -> bool:
    """Permite que el setup BTC de impulso validado no dependa solo de un ML débil en PAPER."""
    return bool(
        str(trading_mode).lower() == "paper"
        and str(symbol).upper().startswith("BTC")
        and "impulse_breakout" in str(setup).lower()
        and float(score) >= 80.0
    )


FEATURE_NAMES = [
    "directional_rsi",
    "directional_momentum_1_atr",
    "directional_momentum_3_atr",
    "directional_momentum_5_atr",
    "directional_momentum_20_atr",
    "directional_macd_hist_atr",
    "directional_ema20_distance_atr",
    "directional_ema50_distance_atr",
    "directional_vwap_distance_atr",
    "directional_candle_body_atr",
    "directional_wick_bias_atr",
    "directional_di_balance",
    "directional_pattern_bias",
    "directional_trend_5m",
    "directional_trend_15m",
    "directional_trend_1h",
    "directional_structure_5m",
    "directional_structure_15m",
    "directional_structure_1h",
] + [f"directional_return_lag_{lag}_atr" for lag in range(1, 11)] + [
    "directional_ema9_slope_3_atr",
    "directional_ema20_slope_5_atr",
    "directional_range_position_10",
    "directional_range_position_20",
    "atr_pct",
    "range_atr",
    "body_atr",
    "volume_ratio",
    "volume_zscore",
    "adx_scaled",
    "bb_width_atr",
    "spread_atr",
    "hour_sin",
    "hour_cos",
    "weekday_sin",
    "weekday_cos",
    "is_btc",
    "is_long",
] + [
    "realized_vol_10_atr",
    "atr_ratio_20",
    "volume_trend_3",
] + [f"setup_{name}" for name in SETUP_NAMES] + [
    "body_to_range_ratio",
    "directional_clv",
    "favorable_wick_rejection_ratio",
    "adverse_wick_rejection_ratio",
    "vpa_effort_vs_result",
    "directional_vpa_delta_norm",
    "directional_cvd_slope_norm",
    "directional_absorption_signal",
    "directional_stop_hunt_signal",
    "vol_regime_compression",
    "kaufman_efficiency_ratio_10",
    "choppiness_index_14",
    "directional_vol_norm_momentum_20",
    "directional_donchian_breakout_prox_20",
    "directional_mean_reversion_zscore_20",
    "directional_consecutive_impulse_bars",
]


def _series(frame: pd.DataFrame, name: str, default: float = 0.0) -> pd.Series:
    if name in frame:
        return pd.to_numeric(frame[name], errors="coerce").fillna(default)
    return pd.Series(default, index=frame.index, dtype=float)


def _context_direction(context: pd.DataFrame, prefix: str) -> pd.Series:
    bullish = _series(context, f"{prefix}_aligned") > 0
    bearish = _series(context, f"{prefix}_bearish") > 0
    return bullish.astype(float) - bearish.astype(float)


def build_feature_frame(
    frame: pd.DataFrame,
    context: pd.DataFrame,
    symbol: str,
    direction: str,
    setup: str = "",
) -> pd.DataFrame:
    """Build the exact feature vector shared by offline training and live inference."""
    if len(frame) != len(context):
        raise ValueError("frame y context deben tener la misma cantidad de filas")
    sign = 1.0 if direction.upper() == "LONG" else -1.0
    setup = canonical_setup_name(setup)
    close = _series(frame, "close", 1.0).replace(0, np.nan).ffill().fillna(1.0)
    atr_pct = _series(frame, "atr_pct").clip(lower=1e-9)
    body_atr = (_series(frame, "candle_body_pct") / atr_pct).clip(0, 10)
    range_atr = (_series(frame, "range_pct") / atr_pct).clip(0, 15)
    macd_hist_pct = (_series(frame, "macd") - _series(frame, "macd_signal")) / close
    wick_bias = _series(frame, "lower_wick_pct") - _series(frame, "upper_wick_pct")
    candle_direction = np.sign(_series(frame, "close") - _series(frame, "open"))
    pattern_bias = (
        (_series(frame, "is_bullish_pinbar") > 0).astype(float)
        + (_series(frame, "is_bullish_engulfing") > 0).astype(float)
        - (_series(frame, "is_bearish_pinbar") > 0).astype(float)
        - (_series(frame, "is_bearish_engulfing") > 0).astype(float)
    )
    ts_val = frame["timestamp"] if "timestamp" in frame else pd.Series(pd.Timestamp.now("UTC"), index=frame.index)
    timestamp = pd.to_datetime(ts_val, utc=True, errors="coerce")
    hour = timestamp.dt.hour.fillna(0).astype(float)
    weekday = timestamp.dt.dayofweek.fillna(0).astype(float)

    features = pd.DataFrame(index=frame.index)
    features["directional_rsi"] = sign * (_series(frame, "rsi_14", 50.0) - 50.0) / 50.0
    for period in (1, 3, 5, 20):
        features[f"directional_momentum_{period}_atr"] = (
            sign * _series(frame, f"momentum_{period}") / atr_pct
        ).clip(-20, 20)
    features["directional_macd_hist_atr"] = (sign * macd_hist_pct / atr_pct).clip(-20, 20)
    features["directional_ema20_distance_atr"] = (
        sign * _series(frame, "distance_from_ema20_pct") / atr_pct
    ).clip(-20, 20)
    features["directional_ema50_distance_atr"] = (
        sign * _series(frame, "distance_from_ema50_pct") / atr_pct
    ).clip(-20, 20)
    features["directional_vwap_distance_atr"] = (
        sign * _series(frame, "distance_from_vwap_pct") / atr_pct
    ).clip(-20, 20)
    features["directional_candle_body_atr"] = sign * candle_direction * body_atr
    features["directional_wick_bias_atr"] = (sign * wick_bias / atr_pct).clip(-15, 15)
    features["directional_di_balance"] = (
        sign * (_series(frame, "plus_di") - _series(frame, "minus_di")) / 100.0
    ).clip(-1, 1)
    features["directional_pattern_bias"] = sign * pattern_bias.clip(-2, 2)
    for timeframe in ("5m", "15m", "1h"):
        features[f"directional_trend_{timeframe}"] = sign * _context_direction(
            context, f"trend_{timeframe}"
        )
        features[f"directional_structure_{timeframe}"] = sign * _context_direction(
            context, f"structure_{timeframe}"
        )
    for lag in range(1, 11):
        features[f"directional_return_lag_{lag}_atr"] = (
            sign * _series(frame, f"return_lag_{lag}") / atr_pct
        ).clip(-15, 15)
    features["directional_ema9_slope_3_atr"] = (
        sign * _series(frame, "ema9_slope_3_pct") / atr_pct
    ).clip(-20, 20)
    features["directional_ema20_slope_5_atr"] = (
        sign * _series(frame, "ema20_slope_5_pct") / atr_pct
    ).clip(-20, 20)
    features["directional_range_position_10"] = sign * (
        _series(frame, "range_position_10", 0.5) - 0.5
    ) * 2.0
    features["directional_range_position_20"] = sign * (
        _series(frame, "range_position_20", 0.5) - 0.5
    ) * 2.0
    features["atr_pct"] = atr_pct.clip(0, 0.05)
    features["range_atr"] = range_atr
    features["body_atr"] = body_atr
    features["volume_ratio"] = _series(frame, "volume_ratio", 1.0).clip(0, 10)
    features["volume_zscore"] = _series(frame, "volume_zscore").clip(-5, 10)
    features["adx_scaled"] = (_series(frame, "adx") / 100.0).clip(0, 1)
    features["bb_width_atr"] = (_series(frame, "bb_width_pct") / atr_pct).clip(0, 50)
    features["spread_atr"] = (_series(context, "micro_spread_pct") / atr_pct).clip(0, 10)
    features["hour_sin"] = np.sin(2 * np.pi * hour / 24.0)
    features["hour_cos"] = np.cos(2 * np.pi * hour / 24.0)
    features["weekday_sin"] = np.sin(2 * np.pi * weekday / 7.0)
    features["weekday_cos"] = np.cos(2 * np.pi * weekday / 7.0)
    features["is_btc"] = float("BTC" in symbol.upper())
    features["is_long"] = float(direction.upper() == "LONG")
    features["realized_vol_10_atr"] = (
        _series(frame, "realized_vol_10") / atr_pct
    ).clip(0, 10)
    features["atr_ratio_20"] = _series(frame, "atr_ratio_20", 1.0).clip(0, 5)
    features["volume_trend_3"] = _series(frame, "volume_trend_3").clip(-10, 10)
    for setup_name in SETUP_NAMES:
        features[f"setup_{setup_name}"] = float(setup == setup_name)

    price = _series(frame, "close", np.nan)
    opening = _series(frame, "open", np.nan)
    high = _series(frame, "high", np.nan)
    low = _series(frame, "low", np.nan)
    candle_range = (high - low).where(high > low)
    body_ratio = ((price - opening).abs() / candle_range).clip(0, 1)
    clv = ((2 * price - low - high) / candle_range).clip(-1, 1)
    lower_wick = ((np.minimum(opening, price) - low) / candle_range).clip(0, 1)
    upper_wick = ((high - np.maximum(opening, price)) / candle_range).clip(0, 1)
    volume = _series(frame, "volume")
    positive_volume = volume.where(volume > 0)
    relative_volume = _series(frame, "volume_ratio").clip(0, 10)
    features["body_to_range_ratio"] = body_ratio
    features["directional_clv"] = sign * clv
    features["favorable_wick_rejection_ratio"] = lower_wick if sign > 0 else upper_wick
    features["adverse_wick_rejection_ratio"] = upper_wick if sign > 0 else lower_wick
    features["vpa_effort_vs_result"] = (relative_volume / body_ratio.clip(lower=0.05)).clip(0, 20)
    features["directional_vpa_delta_norm"] = (
        sign * _series(frame, "bar_delta_proxy", np.nan).fillna(clv * volume) / positive_volume
    ).clip(-1, 1)
    features["directional_cvd_slope_norm"] = (
        sign * _series(frame, "cvd_slope_5") / (5 * positive_volume)
    ).clip(-5, 5)
    for signal in ("absorption", "stop_hunt"):
        features[f"directional_{signal}_signal"] = sign * (
            (_series(frame, f"is_bullish_{signal}") > 0).astype(float)
            - (_series(frame, f"is_bearish_{signal}") > 0).astype(float)
        )
    features["vol_regime_compression"] = (1.0 - features["atr_ratio_20"]).clip(0, 1)

    price = price.where(np.isfinite(price) & (price > 0))
    price_change = price.diff()
    travel = price_change.abs().rolling(10).sum()
    features["kaufman_efficiency_ratio_10"] = (price.diff(10).abs() / travel.where(travel > 0)).clip(0, 1)
    previous_close = price.shift()
    true_range = pd.concat(
        [high - low, (high - previous_close).abs(), (low - previous_close).abs()], axis=1
    ).max(axis=1).where(high >= low)
    price_range = (high.rolling(14).max() - low.rolling(14).min()).clip(lower=1e-9)
    range_ratio = true_range.rolling(14).sum() / price_range
    features["choppiness_index_14"] = (np.log10(range_ratio.where(range_ratio > 0)) / np.log10(14)).clip(0, 1)
    volatility = np.log(price).diff().rolling(20).std()
    momentum_scale = (price.shift(20) * volatility * np.sqrt(20)).clip(lower=1e-9)
    features["directional_vol_norm_momentum_20"] = (sign * price.diff(20) / momentum_scale).clip(-5, 5)
    prior_boundary = high.rolling(20).max().shift() if sign > 0 else low.rolling(20).min().shift()
    atr_value = (price * _series(frame, "atr_pct")).clip(lower=1e-9)
    features["directional_donchian_breakout_prox_20"] = (sign * (price - prior_boundary) / atr_value).clip(-10, 10)
    price_window = price.rolling(20)
    deviation = price_window.std().clip(lower=1e-9)
    features["directional_mean_reversion_zscore_20"] = (
        sign * (price - price_window.mean()) / deviation
    ).clip(-5, 5)
    impulse = np.sign(price_change).fillna(0)
    streak = impulse.groupby(impulse.ne(impulse.shift()).cumsum(), sort=False).cumcount() + 1
    features["directional_consecutive_impulse_bars"] = (sign * impulse * streak / 6.0).clip(-1, 1)
    return features[FEATURE_NAMES].replace([np.inf, -np.inf], 0.0).fillna(0.0)


@dataclass(frozen=True)
class MLFilterDecision:
    available: bool
    approved: bool
    probability: float | None
    threshold: float | None
    reason: str


@dataclass(frozen=True)
class _LoadedArtifact:
    model: Any
    feature_names: tuple[str, ...]
    metadata: dict[str, Any]
    model_path: Path
    report_path: Path
    family: str | None = None


class EntryQualityModel:
    """Loads a chronologically validated model (per asset family or global fallback) and evaluates setup candidates."""

    def __init__(
        self,
        enabled: bool,
        model_path: str | Path,
        minimum_probability: float = 0.0,
        fail_open: bool = True,
        report_path: str | Path | None = None,
        symbol: str | None = None,
    ) -> None:
        self.enabled = bool(enabled)
        self.model_path = Path(model_path)
        self.report_path = (
            Path(report_path)
            if report_path is not None
            else self.model_path.with_name(f"{self.model_path.stem}_report.json")
        )
        self.minimum_probability = float(minimum_probability)
        self.fail_open = bool(fail_open)
        self.symbol = symbol
        self.model: Any | None = None
        self.metadata: dict[str, Any] = {}
        self.active_model_path: Path | None = None
        self._global_artifact: _LoadedArtifact | None = None
        self._family_cache: dict[str, _LoadedArtifact | None] = {}
        self.logger = logging.getLogger(__name__)
        if self.enabled:
            self._load()

    def family_model_path(self, family: str) -> Path:
        family_name = str(family or "").strip().lower()
        if not family_name or family_name == "general":
            return self.model_path
        if self.model_path.stem.endswith(f"_{family_name}"):
            return self.model_path
        return self.model_path.with_name(
            f"{self.model_path.stem}_{family_name}{self.model_path.suffix}"
        )

    def family_report_path(self, family: str) -> Path:
        family_name = str(family or "").strip().lower()
        if not family_name or family_name == "general":
            return self.report_path
        family_model = self.family_model_path(family_name)
        if self.report_path.stem.endswith("_report"):
            base_stem = self.report_path.stem[: -len("_report")]
            if not base_stem.endswith(f"_{family_name}"):
                return self.report_path.with_name(
                    f"{base_stem}_{family_name}_report{self.report_path.suffix}"
                )
            return self.report_path
        return family_model.with_name(f"{family_model.stem}_report.json")

    def _load_artifact_pair(
        self,
        model_path: Path,
        report_path: Path,
        family: str | None = None,
    ) -> _LoadedArtifact | None:
        if not model_path.exists():
            return None
        try:
            artifact = joblib.load(model_path)
            artifact_features = tuple(artifact.get("feature_names", ()))
            if not artifact_features or not set(artifact_features).issubset(FEATURE_NAMES):
                raise ValueError("las columnas del modelo no coinciden con el runtime")
            model = artifact["model"]
            metadata = dict(artifact.get("metadata") or {})
            if report_path.is_file():
                try:
                    report_payload = json.loads(report_path.read_text(encoding="utf-8"))
                    if isinstance(report_payload, dict):
                        metadata = {**metadata, **report_payload}
                except Exception as report_exc:
                    self.logger.warning("No se pudo leer reporte ML %s: %s", report_path, report_exc)
            return _LoadedArtifact(
                model=model,
                feature_names=artifact_features,
                metadata=metadata,
                model_path=model_path,
                report_path=report_path,
                family=family,
            )
        except Exception as exc:
            self.logger.warning("No se pudo cargar filtro ML %s: %s", model_path, exc)
            return None

    def _resolve_artifact(self, symbol: str) -> _LoadedArtifact | None:
        family = asset_family_for_symbol(symbol)
        if family != "general":
            if family not in self._family_cache:
                fam_model_path = self.family_model_path(family)
                fam_report_path = self.family_report_path(family)
                if fam_model_path != self.model_path and fam_model_path.exists():
                    self._family_cache[family] = self._load_artifact_pair(
                        fam_model_path,
                        fam_report_path,
                        family=family,
                    )
                else:
                    self._family_cache[family] = None
            cached_family = self._family_cache[family]
            if cached_family is not None:
                return cached_family
        return self._global_artifact

    def resolved_model_path(self, symbol: str | None = None) -> Path | None:
        if not self.enabled:
            return None
        if symbol is None:
            return self.active_model_path
        artifact = self._resolve_artifact(symbol)
        return artifact.model_path if artifact is not None else None

    def _load(self) -> None:
        self._global_artifact = self._load_artifact_pair(
            self.model_path,
            self.report_path,
            family=None,
        )
        if self.symbol:
            resolved = self._resolve_artifact(self.symbol)
            if resolved is not None:
                self.model = resolved.model
                self.metadata = resolved.metadata
                self.active_model_path = resolved.model_path
                return
            if not self.model_path.exists():
                self.logger.warning(
                    "Filtro ML no disponible para %s: %s",
                    self.symbol,
                    self.model_path,
                )
            return
        if self._global_artifact is None:
            if not self.model_path.exists():
                self.logger.warning("Filtro ML no disponible: %s", self.model_path)
            return
        self.model = self._global_artifact.model
        self.metadata = self._global_artifact.metadata
        self.active_model_path = self._global_artifact.model_path

    def evaluate(
        self,
        row: pd.Series,
        market_context: dict[str, Any],
        symbol: str,
        direction: str,
        setup: str = "",
        *,
        history: pd.DataFrame | None = None,
    ) -> MLFilterDecision:
        if not self.enabled:
            return MLFilterDecision(False, self.fail_open, None, None, "modelo no disponible")
        artifact = self._resolve_artifact(symbol)
        if artifact is None or artifact.model is None:
            return MLFilterDecision(False, self.fail_open, None, None, "modelo no disponible")
        metadata = artifact.metadata
        if not bool(metadata.get("approved_for_filter", False)):
            return MLFilterDecision(False, True, None, None, "modelo conservado sólo para auditoría")

        symbol_family = asset_family_for_symbol(symbol)
        model_family = str(metadata.get("asset_family") or "").strip().lower()
        family_match = bool(
            symbol_family != "general"
            and (model_family == symbol_family or artifact.family == symbol_family)
        )
        source_ranges = metadata.get("source_ranges")
        if isinstance(source_ranges, dict) and source_ranges and symbol not in source_ranges:
            same_family_sources = family_match and (
                model_family == symbol_family
                or any(asset_family_for_symbol(src) == symbol_family for src in source_ranges)
            )
            if not same_family_sources:
                return MLFilterDecision(
                    False,
                    True,
                    None,
                    None,
                    f"ML sin entrenamiento validado para {symbol}; abstención segura",
                )
        # Los artefactos antiguos no declaraban dominio y el único indicador
        # de activo era is_btc. No se permite tratarlos como modelos de oro.
        if not source_ranges and not family_match and "XAU" in symbol.upper():
            return MLFilterDecision(
                False,
                True,
                None,
                None,
                "ML legado sin muestras XAU verificables; abstención segura",
            )
        try:
            row_frame = history if history is not None else pd.DataFrame([row.to_dict()])
            context_frame = pd.DataFrame([market_context] * len(row_frame), index=row_frame.index)
            vector = build_feature_frame(row_frame, context_frame, symbol, direction, setup)
            probability = float(artifact.model.predict_proba(vector[list(artifact.feature_names)].iloc[[-1]])[0, 1])
            if not math.isfinite(probability):
                raise ValueError("probabilidad no finita")
            trained_threshold = float(metadata.get("threshold", 0.5))
            threshold = self.minimum_probability if self.minimum_probability > 0 else trained_threshold
            approved = probability >= threshold
            scope_label = f" [{artifact.family}]" if artifact.family else ""
            return MLFilterDecision(
                True,
                approved,
                probability,
                threshold,
                f"ML{scope_label} {probability:.1%} (mínimo {threshold:.1%})",
            )
        except Exception as exc:
            self.logger.warning("Fallo evaluando filtro ML para %s: %s", symbol, exc)
            return MLFilterDecision(False, self.fail_open, None, None, "fallo ML; reglas base activas")
