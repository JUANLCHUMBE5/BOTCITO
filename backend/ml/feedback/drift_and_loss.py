"""Continuous feedback loop and drift detection for ML models."""

from __future__ import annotations

import logging
from typing import Any
from backend.intelligence.loss_learning import LossPatternGuard, LossPolicyDecision

logger = logging.getLogger("MLFeedbackLoop")


class MLFeedbackLoop:
    """Monitors trade post-mortems and evaluates negative filter policies."""

    def __init__(self, loss_guard: LossPatternGuard | None = None) -> None:
        self.loss_guard = loss_guard

    def evaluate_entry(
        self,
        symbol: str,
        setup: str,
        direction: str,
        trading_mode: str = "demo",
    ) -> LossPolicyDecision:
        """Evaluates whether this entry should be blocked based on learned loss rules."""
        if self.loss_guard is None:
            return LossPolicyDecision(blocked=False)
        return self.loss_guard.evaluate(
            symbol=symbol,
            setup=setup,
            direction=direction,
            trading_mode=trading_mode,
        )
