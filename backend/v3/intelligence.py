"""BOTXRP v3.0 Unified Market, Liquidity, Opportunity & Position Intelligence.

Compatibility shim: la implementación vive en los módulos
`intelligence_mtf`, `intelligence_liquidity`, `intelligence_market`,
`intelligence_opportunity` e `intelligence_position`.

All components enforce strict causality:
- Incomplete/unclosed candles (``is_closed == False`` or trailing bar when
  ``drop_last_incomplete=True``) are excluded before any indicator, pivot,
  BOS/CHoCH, or liquidity level is computed.
- Swing pivots with right-confirmation ``right_bars`` are only visible at
  ``index <= current_bar - right_bars``.
- Continuous market analysis is explicitly decoupled from continuous trading.
"""
from __future__ import annotations

from backend.v3.intelligence_liquidity import (
    FairValueGap,
    LiquidityAnalysisResult,
    LiquidityIntelligenceEngine,
    LiquidityLevels,
    LiquiditySweepEvent,
    OrderBlockZone,
)
from backend.v3.intelligence_market import (
    ContinuousMarketIntelligence,
    MarketIntelligenceSnapshot,
)
from backend.v3.intelligence_mtf import (
    ALL_SUPPORTED_TIMEFRAMES,
    BASE_TIMEFRAMES,
    MTFAnalysisResult,
    MultiTimeframeAnalyzer,
    OPTIONAL_TIMEFRAMES,
    TimeframeState,
    _causal_swings,
    _ensure_indicators,
    filter_closed_candles,
)
from backend.v3.intelligence_opportunity import (
    OpportunityIntelligenceEngine,
    OpportunityRecord,
)
from backend.v3.intelligence_position import (
    AdaptivePositionManager,
    ManagedPositionState,
    OvernightDecision,
)

__all__ = [
    "ALL_SUPPORTED_TIMEFRAMES",
    "BASE_TIMEFRAMES",
    "OPTIONAL_TIMEFRAMES",
    "AdaptivePositionManager",
    "ContinuousMarketIntelligence",
    "FairValueGap",
    "LiquidityAnalysisResult",
    "LiquidityIntelligenceEngine",
    "LiquidityLevels",
    "LiquiditySweepEvent",
    "MTFAnalysisResult",
    "MarketIntelligenceSnapshot",
    "ManagedPositionState",
    "MultiTimeframeAnalyzer",
    "OpportunityIntelligenceEngine",
    "OpportunityRecord",
    "OrderBlockZone",
    "OvernightDecision",
    "TimeframeState",
    "_causal_swings",
    "_ensure_indicators",
    "filter_closed_candles",
]
