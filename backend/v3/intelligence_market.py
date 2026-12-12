"""Inteligencia continua de mercado v3 (snapshot + análisis continuouo)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

import pandas as pd

from backend.v3.intelligence_liquidity import (
    LiquidityAnalysisResult,
    LiquidityIntelligenceEngine,
)
from backend.v3.intelligence_mtf import (
    MultiTimeframeAnalyzer,
    _ensure_indicators,
    filter_closed_candles,
)


@dataclass(frozen=True)
class MarketIntelligenceSnapshot:
    symbol: str
    timeframe: str
    timestamp: str
    analysis_active: bool
    analysis_mode: str  # CONTINUOUS_OBSERVATION
    trading_allowed: bool
    abstention_reason: str
    trend_direction: str
    structure_sequence: str
    momentum_state: str
    volatility_regime: str  # COMPRESSION | EXPANSION | NORMAL
    market_regime: str
    spread: float
    spread_to_atr_ratio: float
    session: str  # ASIA | LONDON | NEW_YORK | OFF_HOURS
    mtf_alignment_score: float
    liquidity: LiquidityAnalysisResult | None = None


class ContinuousMarketIntelligence:
    """Event/candle-close continuous market observer.

    Explicitly separates continuous market analysis (``analysis_active=True``)
    from continuous trading (``trading_allowed`` gated by regime, spread, and session).
    """

    def __init__(
        self,
        *,
        mtf_analyzer: MultiTimeframeAnalyzer | None = None,
        liquidity_engine: LiquidityIntelligenceEngine | None = None,
        max_spread_atr_ratio: float = 0.25,
    ) -> None:
        self.mtf_analyzer = mtf_analyzer or MultiTimeframeAnalyzer()
        self.liquidity_engine = liquidity_engine or LiquidityIntelligenceEngine()
        self.max_spread_atr_ratio = max_spread_atr_ratio
        self._last_processed_ts: dict[str, str] = {}

    @staticmethod
    def _classify_session(ts: pd.Timestamp) -> str:
        hour = int(ts.hour)
        if 13 <= hour < 22:
            return "NEW_YORK"
        if 7 <= hour < 16:
            return "LONDON"
        if 0 <= hour < 8:
            return "ASIA"
        return "OFF_HOURS"

    def on_candle_close(
        self,
        symbol: str,
        frames: Mapping[str, pd.DataFrame],
        *,
        primary_tf: str = "M5",
        spread: float = 0.0,
        incomplete_timeframes: Sequence[str] = (),
        blocked_sessions: Sequence[str] = (),
        force: bool = False,
    ) -> MarketIntelligenceSnapshot | None:
        """Process a closed-candle event; returns None if already processed for this bar."""
        primary_frame = frames.get(primary_tf)
        closed_primary = filter_closed_candles(
            primary_frame, drop_last_incomplete=(primary_tf in incomplete_timeframes)
        )
        if len(closed_primary) < 5:
            return None

        df = _ensure_indicators(closed_primary)
        last_row = df.iloc[-1]
        ts = pd.to_datetime(last_row["timestamp"], utc=True)
        ts_key = f"{symbol}:{primary_tf}"
        ts_str = str(ts)

        if not force and self._last_processed_ts.get(ts_key) == ts_str:
            return None
        self._last_processed_ts[ts_key] = ts_str

        mtf = self.mtf_analyzer.analyze(frames, incomplete_timeframes=incomplete_timeframes)
        liq = self.liquidity_engine.analyze(
            closed_primary, drop_last_incomplete=False
        )

        atr = max(float(last_row.get("atr_14", 0.0)), 1e-9)
        atr_ratio = float(last_row.get("atr_ratio_20", 1.0))
        bb_width = float(last_row.get("bb_width_pct", 0.0))
        if atr_ratio <= 0.75 or (0.0 < bb_width < 0.008):
            vol_regime = "COMPRESSION"
        elif atr_ratio >= 1.35:
            vol_regime = "EXPANSION"
        else:
            vol_regime = "NORMAL"

        macd_hist = float(last_row.get("macd_hist", 0.0))
        prev_hist = float(df.iloc[-2].get("macd_hist", 0.0))
        if abs(macd_hist) > abs(prev_hist) and macd_hist != 0:
            momentum_state = "ACCELERATING"
        elif abs(macd_hist) < abs(prev_hist):
            momentum_state = "DECELERATING"
        else:
            momentum_state = "NEUTRAL"

        spread_ratio = float(spread) / atr if atr > 0 else 0.0
        session = self._classify_session(ts)
        primary_state = mtf.base_timeframes.get(primary_tf) or mtf.optional_timeframes.get(primary_tf)
        trend_dir = primary_state.trend_direction if primary_state else mtf.htf_bias
        struct_seq = primary_state.structure_sequence if primary_state else "MIXED"
        raw_regime = str(last_row.get("market_regime", "RANGING_NO_TRADE"))

        trading_allowed = True
        abstention_reason = ""
        if spread_ratio > self.max_spread_atr_ratio:
            trading_allowed = False
            abstention_reason = f"spread_to_atr_exceeded:{spread_ratio:.3f}"
        elif session in set(blocked_sessions):
            trading_allowed = False
            abstention_reason = f"session_blocked:{session}"
        elif raw_regime == "RANGING_NO_TRADE" and vol_regime == "COMPRESSION":
            trading_allowed = False
            abstention_reason = "compression_no_trade"

        return MarketIntelligenceSnapshot(
            symbol=symbol,
            timeframe=primary_tf,
            timestamp=ts_str,
            analysis_active=True,
            analysis_mode="CONTINUOUS_OBSERVATION",
            trading_allowed=trading_allowed,
            abstention_reason=abstention_reason,
            trend_direction=trend_dir,
            structure_sequence=struct_seq,
            momentum_state=momentum_state,
            volatility_regime=vol_regime,
            market_regime=raw_regime,
            spread=float(spread),
            spread_to_atr_ratio=round(spread_ratio, 6),
            session=session,
            mtf_alignment_score=mtf.alignment_score,
            liquidity=liq,
        )


# ============================================================================
# 4. OPPORTUNITY INTELLIGENCE ENGINE
# ============================================================================

