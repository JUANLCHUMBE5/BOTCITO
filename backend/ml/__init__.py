"""Nexus ML Layer: Modular MLOps Pipeline for Algorithmic Trading.

Layers:
- data: Dataset ingestion, OHLCV validation, purged time-series cross validation.
- features: Feature extraction, normalization, and vectorization pipeline.
- registry: Artifact storage, metadata tracking, and model caching.
- serving: Real-time low-latency inference engine with fallback.
- feedback: Post-mortem trade analysis and negative pattern filtering.
"""

from backend.ml.data import TimeSeriesPurgedKFold, validate_ohlcv_dataframe
from backend.ml.features import MLFeaturePipeline
from backend.ml.feedback import MLFeedbackLoop
from backend.ml.registry import MLModelRegistry
from backend.ml.serving import MLInferenceService

__all__ = [
    "MLFeaturePipeline",
    "MLFeedbackLoop",
    "MLInferenceService",
    "MLModelRegistry",
    "TimeSeriesPurgedKFold",
    "validate_ohlcv_dataframe",
]
