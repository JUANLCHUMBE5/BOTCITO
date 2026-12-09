"""Tests validating the new modular ML layer (data split, feature pipeline, registry, inference)."""

from __future__ import annotations

import numpy as np
import pandas as pd
from unittest.mock import Mock

from backend.ml.data import TimeSeriesPurgedKFold, validate_ohlcv_dataframe
from backend.ml.features import MLFeaturePipeline
from backend.ml.registry import MLModelRegistry
from backend.ml.serving import MLInferenceService


def test_time_series_purged_kfold():
    data = np.arange(100)
    splitter = TimeSeriesPurgedKFold(n_splits=3, embargo_pct=0.02)
    splits = list(splitter.split(data))

    assert len(splits) > 0
    for train_idx, test_idx in splits:
        # Check no overlap between train and test
        assert len(set(train_idx).intersection(set(test_idx))) == 0
        # Check train comes before test (no future data leakage)
        assert train_idx.max() < test_idx.min()


def test_ohlcv_validation():
    valid_df = pd.DataFrame({
        "open": [10.0, 11.0],
        "high": [12.0, 13.0],
        "low": [9.0, 10.0],
        "close": [11.0, 12.0],
    })
    assert validate_ohlcv_dataframe(valid_df) is True

    invalid_df = pd.DataFrame({"close": [10.0, None]})
    assert validate_ohlcv_dataframe(invalid_df) is False


def test_feature_pipeline_vector_generation():
    pipeline = MLFeaturePipeline()
    assert len(pipeline.feature_names) > 0

    dummy_features = {"directional_rsi": 55.0, "volume_ratio": 1.5}
    vector = pipeline.to_feature_vector(dummy_features)
    assert isinstance(vector, np.ndarray)
    assert len(vector) == len(pipeline.feature_names)


def test_inference_service_graceful_fallback():
    # If no model is found in registry, service gracefully returns default probability
    empty_registry = Mock()
    empty_registry.get_model.return_value = None

    service = MLInferenceService(registry=empty_registry)
    prob = service.predict_trade_quality(
        symbol="BTCUSDTm",
        side="LONG",
        setup="breakout",
        market_state={},
        default_probability=0.55,
    )
    assert prob == 0.55
