"""Real-time inference and prediction service."""

from __future__ import annotations

import logging
from typing import Any
import numpy as np

from backend.ml.features.feature_pipeline import MLFeaturePipeline
from backend.ml.registry.model_registry import MLModelRegistry

logger = logging.getLogger("MLInferenceService")


class MLInferenceService:
    """Provides high-performance, resilient inference scoring with fallback."""

    def __init__(
        self,
        registry: MLModelRegistry | None = None,
        pipeline: MLFeaturePipeline | None = None,
    ) -> None:
        self.registry = registry or MLModelRegistry()
        self.pipeline = pipeline or MLFeaturePipeline()

    def predict_trade_quality(
        self,
        symbol: str,
        side: str,
        setup: str,
        market_state: dict[str, Any],
        indicators_state: dict[str, Any] | None = None,
        default_probability: float = 0.50,
    ) -> float:
        """Calculates success probability [0.0 - 1.0] for the given entry setup."""
        model = self.registry.get_model("entry_quality")
        if model is None:
            return default_probability

        try:
            features_dict = self.pipeline.extract_features(
                symbol=symbol,
                side=side,
                setup=setup,
                market_state=market_state,
                indicators_state=indicators_state,
            )
            vector = self.pipeline.to_feature_vector(features_dict)
            X = vector.reshape(1, -1)

            if hasattr(model, "predict_proba"):
                probs = model.predict_proba(X)
                # Return probability of winning class (class 1)
                prob = float(probs[0][1]) if probs.shape[1] > 1 else float(probs[0][0])
            elif hasattr(model, "predict"):
                pred = model.predict(X)
                prob = float(pred[0])
            else:
                prob = default_probability

            return max(0.0, min(1.0, prob))
        except Exception as exc:
            logger.warning("Fallo en inferencia ML para %s (%s): %s. Usando fallback.", symbol, setup, exc)
            return default_probability
