"""Feature extraction and engineering for ML trading models."""

from __future__ import annotations

from typing import Any
import numpy as np
import pandas as pd

from backend.intelligence.ml_filter import FEATURE_NAMES, build_feature_frame


class MLFeaturePipeline:
    """Standardized feature pipeline ensuring identical feature vectors across training and inference."""

    @property
    def feature_names(self) -> list[str]:
        return FEATURE_NAMES

    def extract_features(
        self,
        symbol: str,
        side: str,
        setup: str,
        market_state: dict[str, Any],
        indicators_state: dict[str, Any] | None = None,
    ) -> dict[str, float]:
        """Extracts normalized feature dictionary from live market state."""
        indicators = indicators_state or {}
        row = pd.DataFrame([{**market_state, **indicators}])
        context = pd.DataFrame([{**indicators, **market_state}])
        features = build_feature_frame(row, context, symbol, side, setup)
        return features.iloc[0].to_dict()

    def to_feature_vector(self, features_dict: dict[str, float]) -> np.ndarray:
        """Converts feature dictionary to an ordered numpy array matching feature_names."""
        vector = np.array([float(features_dict.get(k, 0.0)) for k in self.feature_names], dtype=float)
        return np.nan_to_num(vector, nan=0.0, posinf=1.0, neginf=-1.0)
