"""Market breadth tracker: shared cross-symbol H1 trend direction.

Each AccountTrader worker publishes its own H1 bias; every worker reads the
aggregate to know whether the whole market is rising, falling or mixed.
Thread-safe singleton — all workers live in the same process.
"""

from __future__ import annotations

import threading
import time
from typing import Any


class MarketBreadthTracker:
    """Aggregates per-symbol trend bias into a market-wide breadth reading."""

    STALE_SECONDS = 900.0  # 15 min: un símbolo sin latido no cuenta

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._beats: dict[str, tuple[str, float]] = {}

    def publish(self, symbol: str, bias: str) -> None:
        """bias: 'BULL' | 'BEAR' | 'NEUTRAL'."""
        b = str(bias or "").upper()
        if b not in {"BULL", "BEAR", "NEUTRAL"}:
            b = "NEUTRAL"
        with self._lock:
            self._beats[str(symbol)] = (b, time.monotonic())

    def snapshot(self, max_age_seconds: float | None = None) -> dict[str, Any]:
        """Devuelve recuento bull/bear/neutral y régimen agregado."""
        max_age = self.STALE_SECONDS if max_age_seconds is None else max_age_seconds
        now = time.monotonic()
        with self._lock:
            fresh = {
                sym: bias for sym, (bias, ts) in self._beats.items()
                if now - ts <= max_age
            }
        bull = sum(1 for b in fresh.values() if b == "BULL")
        bear = sum(1 for b in fresh.values() if b == "BEAR")
        neutral = sum(1 for b in fresh.values() if b == "NEUTRAL")
        directional = bull + bear
        score = (bull - bear) / directional if directional > 0 else 0.0
        if directional >= 6:
            if score >= 0.5:
                regime = "RISK_ON"
            elif score <= -0.5:
                regime = "RISK_OFF"
            else:
                regime = "MIXED"
        else:
            regime = "UNKNOWN"
        return {
            "bull": bull,
            "bear": bear,
            "neutral": neutral,
            "total": len(fresh),
            "score": round(score, 3),
            "regime": regime,
        }


_TRACKER: MarketBreadthTracker | None = None
_TRACKER_LOCK = threading.Lock()


def get_market_breadth_tracker() -> MarketBreadthTracker:
    global _TRACKER
    with _TRACKER_LOCK:
        if _TRACKER is None:
            _TRACKER = MarketBreadthTracker()
        return _TRACKER
