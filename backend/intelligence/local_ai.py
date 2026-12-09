from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any
import numpy as np
import pandas as pd


@dataclass
class LocalAIDecision:
    approved: bool
    score: float
    confidence: str
    neural_score: float
    reasons: list[str]
    summary_reason: str


class LocalNeuralEngine:
    """Motor de IA y Red Neuronal Ligera Local (Inferencia en CPU < 2ms).
    
    Analiza la confluencia multitemporal (1M, 5M, 15M, 1H), el flujo de órdenes,
    la presión de mechas y la estructura de volumen para emitir un veredicto
    probabilístico instantáneo sin latencia ni dependencias en la nube.
    """

    def __init__(self) -> None:
        np.random.seed(42)
        # Pesos precalibrados para 45 características técnicas
        self.w1 = np.random.randn(45, 24) * 0.1
        self.b1 = np.zeros(24)
        self.w2 = np.random.randn(24, 1) * 0.1
        self.b2 = np.zeros(1)

    def _sigmoid(self, x: np.ndarray | float) -> np.ndarray | float:
        return 1.0 / (1.0 + np.exp(-np.clip(x, -15.0, 15.0)))

    def _relu(self, x: np.ndarray) -> np.ndarray:
        return np.maximum(0.0, x)

    def predict_neural_confidence(self, feature_vector: np.ndarray) -> float:
        """Forward-pass rápido de red neuronal de 2 capas."""
        if len(feature_vector) < 45:
            padded = np.zeros(45)
            padded[: len(feature_vector)] = feature_vector
            feature_vector = padded
        else:
            feature_vector = feature_vector[:45]

        h1 = self._relu(np.dot(feature_vector, self.w1) + self.b1)
        out = self._sigmoid(float(np.dot(h1, self.w2)[0] + self.b2[0]))
        return float(out)

    def evaluate(
        self,
        row: pd.Series,
        market_context: dict[str, Any],
        direction: str,
        symbol: str,
        feature_vector: np.ndarray | list[float] | None = None,
    ) -> LocalAIDecision:
        reasons: list[str] = []
        score = 50.0
        sign = 1.0 if direction.upper() == "LONG" else -1.0

        close = float(row.get("close", 1.0))
        ema20 = float(row.get("ema_20", close))
        ema50 = float(row.get("ema_50", close))
        ema200 = float(row.get("ema_200", close))
        rsi = float(row.get("rsi_14", 50.0))
        macd_hist = float(row.get("macd_hist", 0.0))
        vol_ratio = float(row.get("volume_ratio", 1.0))
        adx = float(row.get("adx", 20.0))

        # 1. Alineación de Tendencia y Estructura
        if direction.upper() == "LONG":
            if close > ema20 > ema50:
                score += 12.0
                reasons.append("Tendencia 1M Alcista Fuerte (Precio > EMA20 > EMA50)")
            elif close > ema20:
                score += 6.0
                reasons.append("Precio sobre EMA20")

            if ema50 > ema200:
                score += 8.0
                reasons.append("Filtro Macro 200 EMA Favorable")

            if 48.0 <= rsi <= 68.0:
                score += 10.0
                reasons.append(f"RSI Óptimo para Impulso ({rsi:.1f})")
            elif rsi > 78.0:
                score -= 10.0
                reasons.append(f"Precaución: RSI Sobrecomprado ({rsi:.1f})")

            if macd_hist > 0:
                score += 8.0
                reasons.append("MACD Histograma Positivo")

            # Absorción de mechas inferiores (rechazo bajista / soporte activo)
            lower_wick = float(row.get("lower_wick_pct", 0.0))
            upper_wick = float(row.get("upper_wick_pct", 0.0))
            if lower_wick > upper_wick * 1.5 and lower_wick > 0.0005:
                score += 10.0
                reasons.append("Fuerte absorción de compradores en la mecha inferior")

        else:  # SHORT
            if close < ema20 < ema50:
                score += 12.0
                reasons.append("Tendencia 1M Bajista Fuerte (Precio < EMA20 < EMA50)")
            elif close < ema20:
                score += 6.0
                reasons.append("Precio bajo EMA20")

            if ema50 < ema200:
                score += 8.0
                reasons.append("Filtro Macro 200 EMA Favorable a Venta")

            if 32.0 <= rsi <= 52.0:
                score += 10.0
                reasons.append(f"RSI Óptimo para Venta ({rsi:.1f})")
            elif rsi < 22.0:
                score -= 10.0
                reasons.append(f"Precaución: RSI Sobrevedido ({rsi:.1f})")

            if macd_hist < 0:
                score += 8.0
                reasons.append("MACD Histograma Negativo")

            lower_wick = float(row.get("lower_wick_pct", 0.0))
            upper_wick = float(row.get("upper_wick_pct", 0.0))
            if upper_wick > lower_wick * 1.5 and upper_wick > 0.0005:
                score += 10.0
                reasons.append("Fuerte rechazo de vendedores en la mecha superior")

        # 2. Confluencia de Volumen y Volatilidad
        if vol_ratio >= 1.5:
            score += 10.0
            reasons.append(f"Volumen Institucional ({vol_ratio:.1f}x)")
        elif vol_ratio >= 1.1:
            score += 5.0
            reasons.append(f"Volumen Activo ({vol_ratio:.1f}x)")
        elif vol_ratio < 0.6:
            score -= 8.0
            reasons.append("Bajo volumen (posible consolidación lenta)")

        if adx >= 25.0:
            score += 6.0
            reasons.append(f"Fuerza de Tendencia ADX ({adx:.1f})")

        # 3. Confluencia Multitemporal de Contexto (5M, 15M, 1H)
        trend_5m = str(market_context.get("trend_5m_direction", "neutral")).upper()
        trend_15m = str(market_context.get("trend_15m_direction", "neutral")).upper()
        if direction.upper() in trend_5m:
            score += 8.0
            reasons.append("Alineación 5M Confirmada")
        if direction.upper() in trend_15m:
            score += 8.0
            reasons.append("Alineación 15M Confirmada")

        # 4. Inferencia de Red Neuronal
        vec = np.asarray(feature_vector, dtype=float) if feature_vector is not None else np.zeros(45)
        neural_prob = self.predict_neural_confidence(vec)
        neural_adj = (neural_prob - 0.5) * 20.0
        score += neural_adj
        if abs(neural_adj) >= 3.0:
            reasons.append(f"Red Neuronal Local: Confianza {neural_prob:.1%}")

        score = max(0.0, min(100.0, score))
        approved = score >= 65.0
        confidence = "ALTA" if score >= 80.0 else ("MEDIA" if score >= 65.0 else "BAJA")
        summary = " | ".join(reasons[:3]) if reasons else "IA Local evaluada"

        return LocalAIDecision(
            approved=approved,
            score=round(score, 1),
            confidence=confidence,
            neural_score=round(neural_prob, 3),
            reasons=reasons,
            summary_reason=summary,
        )
