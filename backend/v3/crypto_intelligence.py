"""24/7 Crypto Intelligence Engine for BTCUSDm / BTCUSDTm (Shadow-only, separates external spot/derivatives vs Exness CFD)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
import pandas as pd


@dataclass(frozen=True)
class ExternalCryptoMetrics:
    """External spot/derivatives market data (never confused with Exness CFD executable quotes)."""

    source: str
    as_of_utc: str
    spot_price_usd: float
    spot_volume_24h_usd: float
    open_interest_usd: float
    funding_rate: float  # e.g. -0.0003
    long_liquidations_1h_usd: float
    short_liquidations_1h_usd: float


@dataclass(frozen=True)
class ExnessCFDSnapshot:
    """Executable Exness CFD quote and contract constraints for BTC."""

    symbol: str  # e.g. "BTCUSDTm" or "BTCUSDm"
    bid: float
    ask: float
    spread_usd: float
    volume_min: float = 0.01
    contract_size: float = 1.0


@dataclass(frozen=True)
class CryptoIntelligenceReport:
    symbol: str
    as_of_utc: str
    market_open_24_7: bool
    abnormal_move_detected: bool
    move_pct: float
    liquidation_cascade: str  # "NONE" | "LONG_SQUEEZE_DOWN" | "SHORT_SQUEEZE_UP"
    funding_bias: str  # "NEUTRAL" | "CROWDED_LONG" | "CROWDED_SHORT"
    structure_bias: str  # "BULLISH" | "BEARISH" | "RANGE"
    basis_cfd_vs_spot_usd: float
    candidate_strategy: str  # "none" | "liquidation_cascade" | "news_event" | "trend_following"
    orders_sent: int = 0


class CryptoIntelligenceEngine:
    """Analyzes BTC 24/7 in Shadow mode without mixing external derivatives feeds with Exness CFD quotes."""

    def analyze(
        self,
        cfd: ExnessCFDSnapshot,
        frames: Mapping[str, pd.DataFrame],
        external: ExternalCryptoMetrics | None = None,
        *,
        as_of_utc: str,
        news_impact_level: str = "NONE",
        news_sentiment: float = 0.0,
    ) -> CryptoIntelligenceReport:
        m5 = (frames.get("M5") if frames else None)
        if m5 is None or m5.empty:
            m5 = frames.get("5m") if frames else None
        if m5 is None or m5.empty:
            m5 = frames.get("H1") if frames else None
        if m5 is None or m5.empty:
            m5 = frames.get("1h") if frames else None

        move_pct = 0.0
        abnormal = False
        structure_bias = "RANGE"
        if m5 is not None and len(m5) >= 12 and "close" in m5.columns:
            close = pd.to_numeric(m5["close"], errors="coerce").dropna()
            if len(close) >= 12 and close.iloc[-12] > 0:
                move_pct = float((close.iloc[-1] - close.iloc[-12]) / close.iloc[-12] * 100.0)
                abnormal = abs(move_pct) >= 2.0
                ema20 = close.ewm(span=min(20, len(close)), adjust=False).mean()
                if close.iloc[-1] > ema20.iloc[-1] * 1.002:
                    structure_bias = "BULLISH"
                elif close.iloc[-1] < ema20.iloc[-1] * 0.998:
                    structure_bias = "BEARISH"

        liq_cascade = "NONE"
        funding_bias = "NEUTRAL"
        basis_usd = 0.0
        if external is not None:
            mid_cfd = (cfd.bid + cfd.ask) / 2.0 if cfd.bid > 0 and cfd.ask > 0 else cfd.bid or cfd.ask
            if mid_cfd > 0 and external.spot_price_usd > 0:
                basis_usd = round(mid_cfd - external.spot_price_usd, 2)
            if external.long_liquidations_1h_usd >= 50_000_000.0 and move_pct <= -1.5:
                liq_cascade = "LONG_SQUEEZE_DOWN"
            elif external.short_liquidations_1h_usd >= 50_000_000.0 and move_pct >= 1.5:
                liq_cascade = "SHORT_SQUEEZE_UP"
            if external.funding_rate >= 0.0005:
                funding_bias = "CROWDED_LONG"
            elif external.funding_rate <= -0.0005:
                funding_bias = "CROWDED_SHORT"

        candidate = "none"
        if liq_cascade != "NONE" and structure_bias != "RANGE":
            candidate = "liquidation_cascade"
        elif news_impact_level in {"CRITICAL", "HIGH"} and abs(news_sentiment) >= 0.4 and structure_bias != "RANGE":
            candidate = "news_event"
        elif structure_bias != "RANGE":
            candidate = "trend_following"

        return CryptoIntelligenceReport(
            symbol=cfd.symbol,
            as_of_utc=as_of_utc,
            market_open_24_7=True,
            abnormal_move_detected=abnormal,
            move_pct=round(move_pct, 3),
            liquidation_cascade=liq_cascade,
            funding_bias=funding_bias,
            structure_bias=structure_bias,
            basis_cfd_vs_spot_usd=basis_usd,
            candidate_strategy=candidate,
            orders_sent=0,
        )
