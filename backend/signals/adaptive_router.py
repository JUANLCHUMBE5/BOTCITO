"""Adaptive Strategy Router for BOTXRP's 5 trading engines.

Coordinates:
1. Scalping (`scalping`)
2. Intraday Zone-BOS-Retest (`intraday_zbr`)
3. Trend Following (`trend_following`)
4. Momentum Breakout (`momentum_breakout`)
5. Trend Reversal (`trend_reversal`)

Implements a deterministic 5-gate pipeline:
- Gate 0: Pre-flight operational, session, spread/SL cost, and small-account viability.
- Gate 1: Mutual-exclusive market regime classification (H4/H1/M15/M5 causal features).
- Gate 2: Eligible engine selection by (Market x Regime x Session).
- Gate 3: Conflict arbitration (abstain on LONG vs SHORT conflict; priority on same direction).
- Gate 4: Portfolio, correlation-cluster, cooldown, and daily circuit-breaker controls.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Mapping, Sequence


class EngineId(str, Enum):
    SCALPING = "scalping"
    INTRADAY_ZBR = "intraday_zbr"
    TREND_FOLLOWING = "trend_following"
    MOMENTUM_BREAKOUT = "momentum_breakout"
    TREND_REVERSAL = "trend_reversal"


class MarketRegime(str, Enum):
    TREND_STRONG = "TREND_STRONG"
    TREND_MODERATE = "TREND_MODERATE"
    COMPRESSION_SQUEEZE = "COMPRESSION_SQUEEZE"
    RANGE_MEAN_REVERT = "RANGE_MEAN_REVERT"
    EXHAUSTION_EXTREME = "EXHAUSTION_EXTREME"
    NO_TRADE_TOXIC = "NO_TRADE_TOXIC"


@dataclass(frozen=True)
class ExitProfile:
    tp_rr: float
    be_trigger_r: float
    partial_r: float
    trail_atr_mult: float
    time_stop_bars: int = 0
    risk_multiplier: float = 1.0


ENGINE_EXIT_PROFILES: dict[EngineId, ExitProfile] = {
    EngineId.SCALPING: ExitProfile(
        tp_rr=1.5, be_trigger_r=0.75, partial_r=0.0, trail_atr_mult=0.0, time_stop_bars=0, risk_multiplier=0.5
    ),
    EngineId.INTRADAY_ZBR: ExitProfile(
        tp_rr=3.0, be_trigger_r=1.0, partial_r=1.0, trail_atr_mult=2.0, time_stop_bars=0, risk_multiplier=1.0
    ),
    EngineId.MOMENTUM_BREAKOUT: ExitProfile(
        tp_rr=3.0, be_trigger_r=1.0, partial_r=1.0, trail_atr_mult=2.0, time_stop_bars=2, risk_multiplier=1.0
    ),
    EngineId.TREND_FOLLOWING: ExitProfile(
        tp_rr=4.5, be_trigger_r=1.2, partial_r=1.5, trail_atr_mult=2.5, time_stop_bars=0, risk_multiplier=1.0
    ),
    EngineId.TREND_REVERSAL: ExitProfile(
        tp_rr=2.5, be_trigger_r=0.8, partial_r=1.0, trail_atr_mult=1.8, time_stop_bars=0, risk_multiplier=0.5
    ),
}


@dataclass(frozen=True)
class MarketProfile:
    symbol: str
    allowed_hours_lima: tuple[int, ...]
    blocked_hours_lima: tuple[int, ...]
    allowed_engines: tuple[EngineId, ...]
    min_lot_risk_usd: float
    max_spread_sl_ratio: float
    cluster: str
    experimental: bool = False


DEFAULT_MARKET_PROFILES: dict[str, MarketProfile] = {
    "USTECm": MarketProfile(
        symbol="USTECm",
        allowed_hours_lima=(8, 9, 10, 11, 18, 19, 20, 21),
        blocked_hours_lima=(0, 1, 2, 3, 4, 12, 13, 14),
        allowed_engines=(EngineId.TREND_FOLLOWING, EngineId.MOMENTUM_BREAKOUT, EngineId.INTRADAY_ZBR),
        min_lot_risk_usd=1.67,
        max_spread_sl_ratio=0.10,
        cluster="US_INDICES",
    ),
    "US500m": MarketProfile(
        symbol="US500m",
        allowed_hours_lima=(8, 9, 10, 11),
        blocked_hours_lima=(0, 1, 2, 3, 4, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23),
        allowed_engines=(EngineId.INTRADAY_ZBR, EngineId.TREND_FOLLOWING),
        min_lot_risk_usd=0.32,
        max_spread_sl_ratio=0.10,
        cluster="US_INDICES",
    ),
    "US30m": MarketProfile(
        symbol="US30m",
        allowed_hours_lima=(8, 9, 10, 11),
        blocked_hours_lima=(0, 1, 2, 3, 4, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23),
        allowed_engines=(EngineId.TREND_REVERSAL, EngineId.TREND_FOLLOWING),
        min_lot_risk_usd=2.31,
        max_spread_sl_ratio=0.10,
        cluster="US_INDICES",
    ),
    "XAUUSDm": MarketProfile(
        symbol="XAUUSDm",
        allowed_hours_lima=(5, 6, 7, 8, 9, 10, 11),
        blocked_hours_lima=(0, 1, 2, 3, 4, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23),
        allowed_engines=(
            EngineId.TREND_FOLLOWING,
            EngineId.MOMENTUM_BREAKOUT,
            EngineId.TREND_REVERSAL,
            EngineId.INTRADAY_ZBR,
        ),
        min_lot_risk_usd=11.45,
        max_spread_sl_ratio=0.10,
        cluster="USD_ANTI",
    ),
    "EURUSDm": MarketProfile(
        symbol="EURUSDm",
        allowed_hours_lima=(5, 6, 7, 8, 9, 10, 11, 16),
        blocked_hours_lima=(0, 1, 2, 3, 4, 12, 13, 14, 20, 21, 22, 23),
        allowed_engines=(EngineId.INTRADAY_ZBR, EngineId.TREND_FOLLOWING, EngineId.SCALPING),
        min_lot_risk_usd=1.77,
        max_spread_sl_ratio=0.12,
        cluster="EUR_USD",
    ),
    "EURJPYm": MarketProfile(
        symbol="EURJPYm",
        allowed_hours_lima=(5, 6, 7, 8, 9, 10, 11),
        blocked_hours_lima=(0, 1, 2, 3, 4, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23),
        allowed_engines=(EngineId.TREND_FOLLOWING, EngineId.MOMENTUM_BREAKOUT, EngineId.INTRADAY_ZBR),
        min_lot_risk_usd=2.07,
        max_spread_sl_ratio=0.12,
        cluster="EUR_JPY",
    ),
    "BTCUSDTm": MarketProfile(
        symbol="BTCUSDTm",
        allowed_hours_lima=tuple(range(24)),
        blocked_hours_lima=(),
        allowed_engines=(EngineId.TREND_FOLLOWING, EngineId.MOMENTUM_BREAKOUT, EngineId.INTRADAY_ZBR),
        min_lot_risk_usd=1.50,
        max_spread_sl_ratio=0.12,
        cluster="CRYPTO_EXP",
        experimental=True,
    ),
}


REGIME_ENGINE_PRIORITY: dict[MarketRegime, tuple[EngineId, ...]] = {
    MarketRegime.TREND_STRONG: (EngineId.TREND_FOLLOWING, EngineId.INTRADAY_ZBR),
    MarketRegime.TREND_MODERATE: (EngineId.INTRADAY_ZBR, EngineId.TREND_FOLLOWING),
    MarketRegime.COMPRESSION_SQUEEZE: (EngineId.MOMENTUM_BREAKOUT,),
    MarketRegime.RANGE_MEAN_REVERT: (EngineId.TREND_REVERSAL, EngineId.SCALPING),
    MarketRegime.EXHAUSTION_EXTREME: (EngineId.TREND_REVERSAL,),
    MarketRegime.NO_TRADE_TOXIC: (),
}


@dataclass(frozen=True)
class EngineSignal:
    engine: EngineId
    direction: str  # "LONG" or "SHORT"
    sl_distance: float
    score: float = 0.0
    reason: str = ""
    zone_id: str = ""
    as_of_utc: str = ""


@dataclass(frozen=True)
class MarketSnapshot:
    symbol: str
    hour_lima: int
    h1_adx: float
    h1_ema20: float
    h1_ema50: float
    h1_close: float
    h1_atr: float
    atr7: float
    atr50: float
    spread_pct: float
    spread_median_pct: float = 0.0
    macro_blocked: bool = False
    news_blocked: bool = False
    bar_timestamp_utc: str = ""


@dataclass(frozen=True)
class PortfolioState:
    equity_usd: float = 500.0
    max_risk_pct_per_trade: float = 0.03
    open_positions: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    daily_realized_r: float = 0.0
    daily_loss_limit_r: float = -3.0
    consecutive_losses_by_symbol: Mapping[str, int] = field(default_factory=dict)
    cooldown_bars_by_symbol_dir: Mapping[tuple[str, str], int] = field(default_factory=dict)
    consumed_zone_ids: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True)
class RouterDecision:
    approved: bool
    symbol: str
    regime: MarketRegime
    selected_engine: EngineId | None = None
    direction: str = ""
    sl_distance: float = 0.0
    exit_profile: ExitProfile | None = None
    risk_multiplier: float = 1.0
    confluence_tags: tuple[str, ...] = ()
    rejection_reason: str = ""
    eligible_engines: tuple[EngineId, ...] = ()


def normalize_symbol(symbol: str) -> str:
    raw = symbol.strip()
    if raw in DEFAULT_MARKET_PROFILES:
        return raw
    upper = raw.upper()
    for key in DEFAULT_MARKET_PROFILES:
        if key.upper() == upper or key.upper().rstrip("M") == upper.rstrip("M"):
            return key
    return raw


class AdaptiveStrategyRouter:
    """Deterministic 5-gate router coordinating 5 engines across 6+ markets."""

    def __init__(
        self,
        profiles: Mapping[str, MarketProfile] | None = None,
        allow_experimental: bool = False,
        strict_sessions: bool = True,
        btc_shadow_enabled: bool = False,
    ) -> None:
        self.profiles = dict(profiles or DEFAULT_MARKET_PROFILES)
        self.allow_experimental = allow_experimental
        self.strict_sessions = strict_sessions
        self.btc_shadow_enabled = btc_shadow_enabled

    def classify_regime(self, snap: MarketSnapshot) -> MarketRegime:
        atr_ratio = snap.atr7 / snap.atr50 if snap.atr50 > 0 else 1.0
        spread_ratio = (
            snap.spread_pct / snap.spread_median_pct
            if snap.spread_median_pct > 0
            else 1.0
        )

        if snap.macro_blocked or snap.news_blocked:
            return MarketRegime.NO_TRADE_TOXIC
        if spread_ratio > 1.85 or atr_ratio > 2.80:
            return MarketRegime.NO_TRADE_TOXIC

        dist_h1_ema = abs(snap.h1_close - snap.h1_ema20) / snap.h1_atr if snap.h1_atr > 0 else 0.0
        if dist_h1_ema >= 2.50 or atr_ratio >= 2.20:
            return MarketRegime.EXHAUSTION_EXTREME

        if atr_ratio <= 0.78:
            return MarketRegime.COMPRESSION_SQUEEZE

        ema_bull = snap.h1_ema20 > snap.h1_ema50 and snap.h1_close > snap.h1_ema20
        ema_bear = snap.h1_ema20 < snap.h1_ema50 and snap.h1_close < snap.h1_ema20
        if snap.h1_adx >= 25.0 and (ema_bull or ema_bear):
            return MarketRegime.TREND_STRONG
        if snap.h1_adx >= 18.0 and (ema_bull or ema_bear):
            return MarketRegime.TREND_MODERATE
        return MarketRegime.RANGE_MEAN_REVERT

    def _preflight_rejection(
        self, profile: MarketProfile, snap: MarketSnapshot, portfolio: PortfolioState
    ) -> str:
        if profile.experimental and not self.allow_experimental:
            if not (self.btc_shadow_enabled and profile.symbol == "BTCUSDTm"):
                return f"experimental_market_disabled:{profile.symbol}"
        if portfolio.daily_realized_r <= portfolio.daily_loss_limit_r:
            return f"daily_loss_limit_reached:{portfolio.daily_realized_r:.2f}R"
        if portfolio.consecutive_losses_by_symbol.get(profile.symbol, 0) >= 2:
            return f"symbol_session_paused_2_losses:{profile.symbol}"
        if self.strict_sessions:
            if snap.hour_lima in profile.blocked_hours_lima or snap.hour_lima not in profile.allowed_hours_lima:
                return f"session_blocked_lima_h{snap.hour_lima:02d}"
        if portfolio.equity_usd > 0:
            min_risk_pct = profile.min_lot_risk_usd / portfolio.equity_usd
            if min_risk_pct > portfolio.max_risk_pct_per_trade:
                return f"min_lot_risk_exceeds_budget:{min_risk_pct:.3f}>{portfolio.max_risk_pct_per_trade:.3f}"
        return ""

    def _portfolio_rejection(
        self,
        profile: MarketProfile,
        signal: EngineSignal,
        portfolio: PortfolioState,
        snapshot: MarketSnapshot | None = None,
    ) -> tuple[str, float]:
        open_pos = portfolio.open_positions
        if profile.symbol in open_pos:
            return f"symbol_already_open:{profile.symbol}", 0.0

        max_concurrent = 2 if portfolio.equity_usd < 500.0 else 3
        if len(open_pos) >= max_concurrent:
            return f"max_concurrent_positions:{len(open_pos)}/{max_concurrent}", 0.0

        if portfolio.cooldown_bars_by_symbol_dir.get((profile.symbol, signal.direction), 0) > 0:
            return f"directional_cooldown_active:{profile.symbol}:{signal.direction}", 0.0

        if signal.zone_id and signal.zone_id in portfolio.consumed_zone_ids:
            return f"duplicate_zone_id:{signal.zone_id}", 0.0

        # Correlation cluster guards
        if profile.cluster == "US_INDICES":
            for open_sym in open_pos:
                open_prof = self.profiles.get(normalize_symbol(open_sym))
                if open_prof and open_prof.cluster == "US_INDICES":
                    return f"cluster_cap_US_INDICES_open:{open_sym}", 0.0

        risk_mult = ENGINE_EXIT_PROFILES[signal.engine].risk_multiplier
        if profile.cluster in ("USD_ANTI", "EUR_USD", "EUR_JPY"):
            for open_sym, pos_meta in open_pos.items():
                open_prof = self.profiles.get(normalize_symbol(open_sym))
                if not open_prof:
                    continue
                same_dir = pos_meta.get("direction") == signal.direction
                if same_dir and {profile.cluster, open_prof.cluster} <= {"USD_ANTI", "EUR_USD", "EUR_JPY"}:
                    risk_mult = min(risk_mult, 0.5)

        return "", risk_mult

    def route(
        self,
        snapshot: MarketSnapshot,
        candidates: Sequence[EngineSignal],
        portfolio: PortfolioState,
        entry_price: float,
    ) -> RouterDecision:
        sym = normalize_symbol(snapshot.symbol)
        profile = self.profiles.get(sym)
        if profile is None:
            return RouterDecision(
                approved=False,
                symbol=sym,
                regime=MarketRegime.NO_TRADE_TOXIC,
                rejection_reason=f"unknown_symbol:{sym}",
            )

        regime = self.classify_regime(snapshot)
        preflight_err = self._preflight_rejection(profile, snapshot, portfolio)
        if preflight_err:
            return RouterDecision(
                approved=False,
                symbol=sym,
                regime=regime,
                rejection_reason=preflight_err,
            )

        if regime == MarketRegime.NO_TRADE_TOXIC:
            return RouterDecision(
                approved=False,
                symbol=sym,
                regime=regime,
                rejection_reason="regime_NO_TRADE_TOXIC",
            )

        regime_order = REGIME_ENGINE_PRIORITY.get(regime, ())
        eligible_engines = tuple(eng for eng in regime_order if eng in profile.allowed_engines)
        if not eligible_engines:
            return RouterDecision(
                approved=False,
                symbol=sym,
                regime=regime,
                rejection_reason=f"no_eligible_engine_for_{regime.value}",
            )

        def _is_causal(sig: EngineSignal) -> bool:
            if not snapshot.bar_timestamp_utc or not sig.as_of_utc:
                return False
            try:
                t_sig = datetime.fromisoformat(sig.as_of_utc.replace("Z", "+00:00"))
                t_bar = datetime.fromisoformat(snapshot.bar_timestamp_utc.replace("Z", "+00:00"))
                if t_sig.tzinfo is None:
                    t_sig = t_sig.replace(tzinfo=timezone.utc)
                if t_bar.tzinfo is None:
                    t_bar = t_bar.replace(tzinfo=timezone.utc)
                return t_sig.astimezone(timezone.utc) <= t_bar.astimezone(timezone.utc)
            except ValueError:
                return False

        eligible_signals = [
            sig for sig in candidates
            if sig.engine in eligible_engines
            and sig.direction in ("LONG", "SHORT")
            and sig.sl_distance > 0
            and _is_causal(sig)
        ]
        if not eligible_signals:
            return RouterDecision(
                approved=False,
                symbol=sym,
                regime=regime,
                eligible_engines=eligible_engines,
                rejection_reason="no_matching_candidate_signal",
            )

        directions = {sig.direction for sig in eligible_signals}
        if len(directions) > 1:
            return RouterDecision(
                approved=False,
                symbol=sym,
                regime=regime,
                eligible_engines=eligible_engines,
                rejection_reason="directional_conflict",
            )

        # Priority arbitration among same-direction eligible signals
        priority_map = {eng: idx for idx, eng in enumerate(eligible_engines)}
        eligible_signals.sort(key=lambda s: (priority_map[s.engine], -s.score))
        chosen = eligible_signals[0]
        confluence_tags = tuple(s.engine.value for s in eligible_signals[1:])

        # Spread / SL cost gate
        if entry_price > 0 and snapshot.spread_pct > 0:
            spread_sl_ratio = (entry_price * snapshot.spread_pct) / chosen.sl_distance
            if spread_sl_ratio > profile.max_spread_sl_ratio:
                return RouterDecision(
                    approved=False,
                    symbol=sym,
                    regime=regime,
                    selected_engine=chosen.engine,
                    direction=chosen.direction,
                    eligible_engines=eligible_engines,
                    rejection_reason=f"spread_sl_too_high:{spread_sl_ratio:.3f}>{profile.max_spread_sl_ratio:.3f}",
                )

        port_err, risk_mult = self._portfolio_rejection(profile, chosen, portfolio, snapshot=snapshot)
        if port_err:
            return RouterDecision(
                approved=False,
                symbol=sym,
                regime=regime,
                selected_engine=chosen.engine,
                direction=chosen.direction,
                eligible_engines=eligible_engines,
                rejection_reason=port_err,
            )

        return RouterDecision(
            approved=True,
            symbol=sym,
            regime=regime,
            selected_engine=chosen.engine,
            direction=chosen.direction,
            sl_distance=chosen.sl_distance,
            exit_profile=ENGINE_EXIT_PROFILES[chosen.engine],
            risk_multiplier=risk_mult,
            confluence_tags=confluence_tags,
            eligible_engines=eligible_engines,
        )
