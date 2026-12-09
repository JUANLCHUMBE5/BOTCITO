"""Common typed, immutable contracts for BOTXRP V3.0 unified pipeline.

All contracts are frozen dataclasses designed to decouple signal generation,
routing, risk/capital management, execution, portfolio profit protection,
and offline/shadow learning while remaining compatible with existing V2.1
components (`AdaptiveStrategyRouter`, `AdaptiveCapitalManager`,
`PortfolioProfitSupervisor` / `GlobalProfitTrailingEngine`).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping

from backend.risk.adaptive_capital import AccountTier, RecoveryMode, SizingDecision
from backend.risk.portfolio_profit import (
    PortfolioAction,
    PortfolioEvaluation,
    PortfolioPositionSnapshot,
)
from backend.signals.adaptive_router import (
    EngineId,
    EngineSignal,
    ExitProfile,
    MarketRegime,
    MarketSnapshot as RouterMarketSnapshot,
    PortfolioState as RouterPortfolioState,
    RouterDecision,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class MarketSnapshot:
    """Point-in-time market and microstructure snapshot for a single symbol."""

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
    bid: float = 0.0
    ask: float = 0.0
    macro_blocked: bool = False
    news_blocked: bool = False
    bar_timestamp_utc: str = ""
    extra: Mapping[str, Any] = field(default_factory=dict)

    def to_router_snapshot(self) -> RouterMarketSnapshot:
        """Convert to `AdaptiveStrategyRouter`'s `MarketSnapshot`."""
        return RouterMarketSnapshot(
            symbol=self.symbol,
            hour_lima=self.hour_lima,
            h1_adx=self.h1_adx,
            h1_ema20=self.h1_ema20,
            h1_ema50=self.h1_ema50,
            h1_close=self.h1_close,
            h1_atr=self.h1_atr,
            atr7=self.atr7,
            atr50=self.atr50,
            spread_pct=self.spread_pct,
            spread_median_pct=self.spread_median_pct,
            macro_blocked=self.macro_blocked,
            news_blocked=self.news_blocked,
            bar_timestamp_utc=self.bar_timestamp_utc,
        )

    @classmethod
    def from_router_snapshot(cls, snap: RouterMarketSnapshot) -> "MarketSnapshot":
        """Build a V3 `MarketSnapshot` from a router `MarketSnapshot`."""
        return cls(
            symbol=snap.symbol,
            hour_lima=snap.hour_lima,
            h1_adx=snap.h1_adx,
            h1_ema20=snap.h1_ema20,
            h1_ema50=snap.h1_ema50,
            h1_close=snap.h1_close,
            h1_atr=snap.h1_atr,
            atr7=snap.atr7,
            atr50=snap.atr50,
            spread_pct=snap.spread_pct,
            spread_median_pct=snap.spread_median_pct,
            macro_blocked=snap.macro_blocked,
            news_blocked=snap.news_blocked,
            bar_timestamp_utc=snap.bar_timestamp_utc,
        )


@dataclass(frozen=True)
class MarketContext:
    """Enriched regime, session, and intelligence context derived from a snapshot."""

    symbol: str
    regime: MarketRegime
    hour_lima: int
    session_allowed: bool = True
    macro_blocked: bool = False
    news_blocked: bool = False
    atr_ratio: float = 1.0
    spread_ratio: float = 1.0
    volatility_state: str = "NORMAL"
    intelligence_bias: str = "NEUTRAL"
    intelligence_confidence: float = 0.0
    as_of_utc: str = field(default_factory=_utc_now_iso)
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TradingSignal:
    """Normalized signal emitted by any V3 trading engine (Champion ZBR, TF, MB, etc.)."""

    signal_id: str
    symbol: str
    engine: EngineId | str
    direction: str  # "LONG" | "SHORT"
    sl_distance: float
    score: float = 0.0
    entry_price: float = 0.0
    tp_distance: float = 0.0
    zone_id: str = ""
    reason: str = ""
    as_of_utc: str = field(default_factory=_utc_now_iso)
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def to_engine_signal(self) -> EngineSignal:
        """Convert to `AdaptiveStrategyRouter`'s `EngineSignal`."""
        engine_enum = (
            self.engine
            if isinstance(self.engine, EngineId)
            else EngineId(str(self.engine))
        )
        return EngineSignal(
            engine=engine_enum,
            direction=self.direction.upper(),
            sl_distance=float(self.sl_distance),
            score=float(self.score),
            reason=self.reason,
            zone_id=self.zone_id,
            as_of_utc=self.as_of_utc,
        )


@dataclass(frozen=True)
class StrategyDecision:
    """Routing and arbitration outcome from `AdaptiveStrategyRouter` or Champion bypass."""

    approved: bool
    symbol: str
    regime: MarketRegime
    selected_engine: EngineId | str | None = None
    direction: str = ""
    sl_distance: float = 0.0
    exit_profile: ExitProfile | None = None
    risk_multiplier: float = 1.0
    confluence_tags: tuple[str, ...] = ()
    eligible_engines: tuple[EngineId | str, ...] = ()
    rejection_reason: str = ""
    shadow_only: bool = False
    as_of_utc: str = field(default_factory=_utc_now_iso)

    @classmethod
    def from_router_decision(
        cls,
        decision: RouterDecision,
        *,
        shadow_only: bool = False,
    ) -> "StrategyDecision":
        """Wrap an `AdaptiveStrategyRouter.route` `RouterDecision`."""
        return cls(
            approved=decision.approved,
            symbol=decision.symbol,
            regime=decision.regime,
            selected_engine=decision.selected_engine,
            direction=decision.direction,
            sl_distance=decision.sl_distance,
            exit_profile=decision.exit_profile,
            risk_multiplier=decision.risk_multiplier,
            confluence_tags=decision.confluence_tags,
            eligible_engines=decision.eligible_engines,
            rejection_reason=decision.rejection_reason,
            shadow_only=shadow_only,
        )


@dataclass(frozen=True)
class RiskDecision:
    """Capital sizing and risk-gate decision compatible with `AdaptiveCapitalManager`."""

    allowed: bool
    symbol: str
    lots: float
    risk_pct: float
    risk_usd: float
    actual_risk_at_lots_usd: float
    actual_risk_pct: float
    recovery_mode: RecoveryMode = "NORMAL"
    tier: AccountTier = "SMALL_FOREX"
    reason: str = ""
    shadow_only: bool = False
    metadata: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def from_sizing_decision(
        cls,
        sizing: SizingDecision,
        *,
        symbol: str,
        shadow_only: bool = False,
        metadata: Mapping[str, Any] | None = None,
    ) -> "RiskDecision":
        """Wrap an `AdaptiveCapitalManager` `SizingDecision`."""
        return cls(
            allowed=sizing.allowed,
            symbol=symbol,
            lots=sizing.lots,
            risk_pct=sizing.risk_pct,
            risk_usd=sizing.risk_usd,
            actual_risk_at_lots_usd=sizing.actual_risk_at_lots_usd,
            actual_risk_pct=sizing.actual_risk_pct,
            recovery_mode=sizing.recovery_mode,
            tier=sizing.tier,
            reason=sizing.reason,
            shadow_only=shadow_only,
            metadata=dict(metadata or {}),
        )


@dataclass(frozen=True)
class ExecutionDecision:
    """Order execution intent or outcome produced by the execution boundary."""

    executed: bool
    symbol: str
    side: str
    volume: float
    mode: str  # e.g. "ACTIVE" | "SHADOW" | "LOG_ONLY" | "DISABLED"
    dry_run: bool = True
    order_id: str = ""
    fill_price: float = 0.0
    stop_loss_price: float = 0.0
    take_profit_price: float = 0.0
    reason: str = ""
    timestamp_utc: str = field(default_factory=_utc_now_iso)
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PositionState:
    """Immutable snapshot of an open position compatible with `PortfolioPositionSnapshot`."""

    position_id: str
    symbol: str
    side: str
    quantity: float
    entry_price: float
    current_price: float
    stop_loss_price: float
    unrealized_pnl_usd: float
    breakeven_armed: bool = False
    favorable_peak_pnl_usd: float = 0.0
    atr_pct: float = 0.0
    initial_risk_usd: float = 0.0
    engine: str = ""

    def to_portfolio_snapshot(self) -> PortfolioPositionSnapshot:
        """Convert to `PortfolioPositionSnapshot` for `PortfolioProfitSupervisor`."""
        return PortfolioPositionSnapshot(
            position_id=self.position_id,
            symbol=self.symbol,
            side=self.side.upper(),
            quantity=self.quantity,
            entry_price=self.entry_price,
            current_price=self.current_price,
            stop_loss_price=self.stop_loss_price,
            unrealized_pnl_usd=self.unrealized_pnl_usd,
            breakeven_armed=self.breakeven_armed,
            favorable_peak_pnl_usd=self.favorable_peak_pnl_usd,
            atr_pct=self.atr_pct,
            initial_risk_usd=self.initial_risk_usd,
        )

    @classmethod
    def from_portfolio_snapshot(
        cls,
        snap: PortfolioPositionSnapshot,
        *,
        engine: str = "",
    ) -> "PositionState":
        """Build a V3 `PositionState` from `PortfolioPositionSnapshot`."""
        return cls(
            position_id=snap.position_id,
            symbol=snap.symbol,
            side=snap.side,
            quantity=snap.quantity,
            entry_price=snap.entry_price,
            current_price=snap.current_price,
            stop_loss_price=snap.stop_loss_price,
            unrealized_pnl_usd=snap.unrealized_pnl_usd,
            breakeven_armed=snap.breakeven_armed,
            favorable_peak_pnl_usd=snap.favorable_peak_pnl_usd,
            atr_pct=snap.atr_pct,
            initial_risk_usd=snap.initial_risk_usd,
            engine=engine,
        )


@dataclass(frozen=True)
class PortfolioState:
    """Unified portfolio state compatible with `AdaptiveStrategyRouter.PortfolioState`."""

    equity_usd: float
    max_risk_pct_per_trade: float = 0.02
    open_positions: tuple[PositionState, ...] = ()
    daily_realized_r: float = 0.0
    daily_loss_limit_r: float = -3.0
    realized_session_pnl_usd: float = 0.0
    unrealized_floating_pnl_usd: float = 0.0
    consecutive_losses_by_symbol: Mapping[str, int] = field(default_factory=dict)
    cooldown_bars_by_symbol_dir: Mapping[tuple[str, str], int] = field(default_factory=dict)
    consumed_zone_ids: frozenset[str] = field(default_factory=frozenset)

    def to_router_portfolio_state(self) -> RouterPortfolioState:
        """Convert to `AdaptiveStrategyRouter`'s `PortfolioState`."""
        positions_map: dict[str, dict[str, Any]] = {}
        for pos in self.open_positions:
            positions_map[pos.position_id] = {
                "symbol": pos.symbol,
                "side": pos.side,
                "quantity": pos.quantity,
                "entry_price": pos.entry_price,
                "unrealized_pnl_usd": pos.unrealized_pnl_usd,
            }
        return RouterPortfolioState(
            equity_usd=self.equity_usd,
            max_risk_pct_per_trade=self.max_risk_pct_per_trade,
            open_positions=positions_map,
            daily_realized_r=self.daily_realized_r,
            daily_loss_limit_r=self.daily_loss_limit_r,
            consecutive_losses_by_symbol=dict(self.consecutive_losses_by_symbol),
            cooldown_bars_by_symbol_dir=dict(self.cooldown_bars_by_symbol_dir),
            consumed_zone_ids=self.consumed_zone_ids,
        )


@dataclass(frozen=True)
class ProfitProtectionDecision:
    """Session-level profit protection decision from `PortfolioProfitSupervisor` (P7)."""

    session_id: str
    mode: str  # "LOG_ONLY" | "ACTIVE" | "DISABLED"
    net_session_profit_usd: float
    flow_adjusted_peak_usd: float
    trailing_floor_usd: float
    drawdown_from_peak_usd: float
    drawdown_from_peak_pct: float
    effective_trailing_pct: float
    unprotected_floating_usd: float
    dominant_cluster: tuple[str, str] | None = None
    dominant_cluster_count: int = 0
    block_new_entries: bool = False
    actions: tuple[PortfolioAction, ...] = ()
    apply_modifications: bool = False
    as_of_utc: str = field(default_factory=_utc_now_iso)

    @classmethod
    def from_portfolio_evaluation(
        cls,
        evaluation: PortfolioEvaluation,
        *,
        mode: str = "LOG_ONLY",
        apply_modifications: bool = False,
    ) -> "ProfitProtectionDecision":
        """Build from `PortfolioProfitSupervisor.evaluate()` output."""
        return cls(
            session_id=evaluation.state.session_id,
            mode=mode,
            net_session_profit_usd=evaluation.state.net_session_profit_usd,
            flow_adjusted_peak_usd=evaluation.state.flow_adjusted_peak_usd,
            trailing_floor_usd=evaluation.state.trailing_floor_usd,
            drawdown_from_peak_usd=evaluation.drawdown_from_peak_usd,
            drawdown_from_peak_pct=evaluation.drawdown_from_peak_pct,
            effective_trailing_pct=evaluation.effective_trailing_pct,
            unprotected_floating_usd=evaluation.unprotected_floating_usd,
            dominant_cluster=evaluation.dominant_cluster,
            dominant_cluster_count=evaluation.dominant_cluster_count,
            block_new_entries=evaluation.block_new_entries,
            actions=evaluation.actions,
            apply_modifications=apply_modifications,
        )


@dataclass(frozen=True)
class LearningEvent:
    """Structured telemetry event for passive RAG/ML/Continuous-Learning observation."""

    event_id: str
    event_type: str  # e.g. "SIGNAL_EVALUATED" | "TRADE_CLOSED" | "REGIME_SHIFT"
    symbol: str
    engine: str
    source_component: str
    regime: str = ""
    outcome_r: float | None = None
    pnl_usd: float | None = None
    features: Mapping[str, float] = field(default_factory=dict)
    timestamp_utc: str = field(default_factory=_utc_now_iso)
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ShadowResult:
    """Non-executing comparison record emitted by any SHADOW / LOG_ONLY component."""

    component: str
    symbol: str
    signal_id: str
    would_execute: bool
    decision_summary: str
    config_hash: str
    simulated_r: float | None = None
    simulated_pnl_usd: float | None = None
    timestamp_utc: str = field(default_factory=_utc_now_iso)
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
