"""Data Transfer Objects for AI and Machine Learning services."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel


class SignalEvaluationDTO(BaseModel):
    symbol: str
    action: str
    setup: str
    score: float
    confidence: str
    reasons: list[str] = []
    ml_probability: float | None = None
    market_regime: str | None = None


class LLMAdvisorRequestDTO(BaseModel):
    symbol: str
    timeframe: str = "15m"


class LLMAdvisorResponseDTO(BaseModel):
    symbol: str
    decision: str
    bias: str
    explanation: str
    key_levels: dict[str, float] = {}
    metrics: dict[str, Any] = {}
