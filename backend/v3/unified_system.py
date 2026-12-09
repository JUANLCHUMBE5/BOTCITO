"""BOTXRP V3.0 Unified System Orchestrator and Unified Shadow Lab."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import re
from typing import Any, Callable, Mapping, Sequence
import uuid

from backend.risk.adaptive_capital import (
    AdaptiveCapitalConfig,
    AdaptiveCapitalManager,
    CapitalState,
    SymbolSpec,
)
from backend.risk.portfolio_profit import PortfolioActionType, PortfolioTrailingConfig
from backend.risk.portfolio_profit_observer import PortfolioProfitLogOnlyObserver
from backend.services.prospective_shadow_runner import (
    ProspectiveShadowConfig,
    ProspectiveShadowRunner,
)
from backend.signals.adaptive_router import (
    AdaptiveStrategyRouter,
    EngineId,
    EngineSignal,
    MarketRegime,
)
from backend.v3.contracts import (
    ExecutionDecision,
    LearningEvent,
    MarketSnapshot,
    PortfolioState,
    ProfitProtectionDecision,
    RiskDecision,
    ShadowResult,
    StrategyDecision,
    TradingSignal,
)
from backend.v3.feature_flags import (
    ComponentMode,
    FeatureFlagError,
    V3FeatureFlags,
)
from backend.v3.intelligence import (
    ContinuousMarketIntelligence,
    LiquidityIntelligenceEngine,
    MultiTimeframeAnalyzer,
    OpportunityIntelligenceEngine,
)
from backend.v3.rag_knowledge import (
    ContinuousLearningPipeline,
    OperationalExperienceRecord,
    RAGKnowledgeIntelligence,
)

V21_FREEZE_TIMESTAMP_UTC = "2026-12-04T18:55:00Z"
V3_FREEZE_TIMESTAMP_UTC = "2026-12-04T19:15:00Z"

VIRTUAL_ACCOUNTS_USD: tuple[float, ...] = (50.0, 100.0, 200.0, 300.0, 500.0, 1000.0)

SHADOW_LAB_MODELS: tuple[str, ...] = (
    "Champion",
    "P_Core3+P7",
    "V21_Calibrated_NoRAG",
    "V3_Unified_System",
    "TF",
    "MB",
    "TR",
    "SMC/ICT",
    "Scalping",
)

NON_EXECUTING_MODES: frozenset[ComponentMode] = frozenset(
    {
        ComponentMode.DISABLED,
        ComponentMode.PASSIVE,
        ComponentMode.LOG_ONLY,
        ComponentMode.SHADOW,
        ComponentMode.OFFLINE,
        ComponentMode.SIMULATION,
    }
)

_CORE3_SYMBOLS: frozenset[str] = frozenset({"USTECm", "XAUUSDm", "EURJPYm"})


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_utc(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_strict_utc_timestamp(ts: str) -> datetime:
    """Parse an ISO-8601 timestamp requiring explicit time and valid timezone (rejects date-only, naive, or out-of-range offsets)."""
    raw = str(ts or "").strip()
    if not raw or ("T" not in raw and " " not in raw):
        raise ValueError(f"Timestamp must include explicit time component: {ts!r}")
    if not re.search(r"(?:Z|[+-](?:[01]\d|2[0-3]):?[0-5]\d)$", raw):
        raise ValueError(f"Timestamp must include valid explicit timezone (Z or +/-HH:MM): {ts!r}")
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError(f"Timestamp must include explicit timezone (UTC/+00:00): {ts!r}")
    return dt.astimezone(timezone.utc)


def _engine_matches(engine: EngineId | str, target: EngineId | str) -> bool:
    e_val = engine.value if isinstance(engine, EngineId) else str(engine).strip().lower()
    t_val = target.value if isinstance(target, EngineId) else str(target).strip().lower()
    return e_val == t_val


def _safe_to_engine_signals(signals: Sequence[TradingSignal]) -> list[EngineSignal]:
    out: list[EngineSignal] = []
    valid_values = {e.value for e in EngineId}
    for sig in signals:
        e_val = sig.engine.value if isinstance(sig.engine, EngineId) else str(sig.engine).strip().lower()
        if e_val in valid_values:
            out.append(sig.to_engine_signal())
    return out


@dataclass(frozen=True)
class SystemErrorRecord:
    """Isolated subsystem error captured without altering Champion decisions."""

    timestamp_utc: str
    component: str
    error_type: str
    message: str
    isolated_from_champion: bool = True


@dataclass(frozen=True)
class FlagReloadResult:
    """Outcome of an atomic `UnifiedV3System.reload_flags` operation."""

    accepted: bool
    previous_hash: str
    current_hash: str
    error: str = ""
    timestamp_utc: str = field(default_factory=_utc_now_iso)


@dataclass
class VirtualAccountState:
    """Virtual shadow account state ($50, $100, $500) with zero real orders."""

    account_label: str
    initial_balance_usd: float
    equity_usd: float
    peak_equity_usd: float
    realized_r: float = 0.0
    realized_pnl_usd: float = 0.0
    max_drawdown_usd: float = 0.0
    max_drawdown_pct: float = 0.0
    trades_count: int = 0
    wins: int = 0
    losses: int = 0
    gross_profit_usd: float = 0.0
    gross_loss_usd: float = 0.0
    orders_sent: int = 0

    @property
    def win_rate(self) -> float:
        return (self.wins / self.trades_count) if self.trades_count > 0 else 0.0

    @property
    def profit_factor(self) -> float:
        if self.gross_loss_usd <= 0:
            return float("inf") if self.gross_profit_usd > 0 else 0.0
        return self.gross_profit_usd / self.gross_loss_usd

    @property
    def expectancy_r(self) -> float:
        return (self.realized_r / self.trades_count) if self.trades_count > 0 else 0.0

    def record_outcome(self, pnl_r: float, *, risk_pct: float = 0.01) -> None:
        """Apply a simulated trade outcome in R-multiples (orders_sent remains 0)."""
        risk_usd = max(0.0, self.equity_usd * risk_pct)
        pnl_usd = pnl_r * risk_usd
        self.equity_usd = max(0.0, round(self.equity_usd + pnl_usd, 4))
        self.realized_r = round(self.realized_r + pnl_r, 4)
        self.realized_pnl_usd = round(self.realized_pnl_usd + pnl_usd, 4)
        self.trades_count += 1
        if pnl_r > 0:
            self.wins += 1
            self.gross_profit_usd += pnl_usd
        elif pnl_r < 0:
            self.losses += 1
            self.gross_loss_usd += abs(pnl_usd)
        if self.equity_usd > self.peak_equity_usd:
            self.peak_equity_usd = self.equity_usd
        dd_usd = max(0.0, self.peak_equity_usd - self.equity_usd)
        if dd_usd > self.max_drawdown_usd:
            self.max_drawdown_usd = round(dd_usd, 4)
        dd_pct = (dd_usd / self.peak_equity_usd * 100.0) if self.peak_equity_usd > 0 else 0.0
        if dd_pct > self.max_drawdown_pct:
            self.max_drawdown_pct = round(dd_pct, 4)


@dataclass
class ShadowModelComparison:
    """Comparison metrics for a single strategy/engine in `UnifiedShadowLab`."""

    model_name: str
    signals_seen: int = 0
    approved_entries: int = 0
    vetoed_entries: int = 0
    orders_sent: int = 0
    accounts: dict[str, VirtualAccountState] = field(default_factory=dict)


@dataclass(frozen=True)
class UnifiedShadowLabConfig:
    """Frozen configuration for V3 UnifiedShadowLab (zero orders, zero credentials)."""

    v21_freeze_timestamp_utc: str = V21_FREEZE_TIMESTAMP_UTC
    v3_freeze_timestamp_utc: str = V3_FREEZE_TIMESTAMP_UTC
    virtual_accounts_usd: tuple[float, ...] = VIRTUAL_ACCOUNTS_USD
    shadow_only: bool = True
    zero_credentials: bool = True
    orders_sent_allowed: bool = False

    def __post_init__(self) -> None:
        if not self.shadow_only:
            raise ValueError("UnifiedShadowLab must operate with shadow_only=True")
        if not self.zero_credentials:
            raise ValueError("UnifiedShadowLab must operate with zero_credentials=True")
        if self.orders_sent_allowed:
            raise ValueError("UnifiedShadowLab cannot allow orders_sent_allowed=True")
        v21_dt = _parse_utc(self.v21_freeze_timestamp_utc)
        v3_dt = _parse_utc(self.v3_freeze_timestamp_utc)
        if v3_dt < v21_dt:
            raise ValueError("V3 freeze timestamp cannot precede V2.1 freeze timestamp")
        if not self.virtual_accounts_usd or any(a <= 0 for a in self.virtual_accounts_usd):
            raise ValueError("virtual_accounts_usd must contain positive balances")


class UnifiedShadowLab:
    """Parallel V3 Shadow Lab comparing Champion, V2.1, V3 Unified, and individual engines.

        Operates on virtual accounts ($50, $100, $200, $300, $500, $1,000) with strictly `orders_sent=0`,
    zero credentials, V3 freeze (`2026-12-04T19:15:00Z`), and preserved V2.1 freeze
    (`2026-12-04T18:55:00Z`).
    """

    def __init__(self, config: UnifiedShadowLabConfig | None = None) -> None:
        self.config = config or UnifiedShadowLabConfig()
        self.orders_sent: int = 0
        self.credentials_used: tuple[str, ...] = ()
        self._v21_freeze_dt = _parse_utc(self.config.v21_freeze_timestamp_utc)
        self._v3_freeze_dt = _parse_utc(self.config.v3_freeze_timestamp_utc)
        self._last_bar_by_symbol: dict[str, datetime] = {}
        self.router = AdaptiveStrategyRouter(strict_sessions=True)
        self.acm = AdaptiveCapitalManager(AdaptiveCapitalConfig(enforce_recovery_risk_cap=True))
        self.models: dict[str, ShadowModelComparison] = {
            name: self._init_model(name) for name in SHADOW_LAB_MODELS
        }

    def _init_model(self, name: str) -> ShadowModelComparison:
        accounts = {
            f"${int(bal)}": VirtualAccountState(
                account_label=f"${int(bal)}",
                initial_balance_usd=float(bal),
                equity_usd=float(bal),
                peak_equity_usd=float(bal),
            )
            for bal in self.config.virtual_accounts_usd
        }
        return ShadowModelComparison(model_name=name, accounts=accounts)

    def evaluate_bar(
        self,
        snapshot: MarketSnapshot,
        candidates: Sequence[TradingSignal],
        portfolio: PortfolioState,
        *,
        entry_price: float,
        spec: SymbolSpec,
        mtf_alignment_score: float = 1.0,
        liquidity_bias: str = "NEUTRAL",
        rag_would_veto: bool = False,
        ml_prob: float | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Evaluate a prospective bar (>= V3 freeze) across all 9 models with 0 orders."""
        if not snapshot.bar_timestamp_utc:
            raise ValueError("snapshot.bar_timestamp_utc is required for prospective ShadowLab")
        bar_dt = _parse_utc(snapshot.bar_timestamp_utc)
        if bar_dt < self._v3_freeze_dt:
            raise ValueError(
                f"Bar precedes V3 freeze ({snapshot.bar_timestamp_utc} < {self.config.v3_freeze_timestamp_utc})"
            )
        prev_dt = self._last_bar_by_symbol.get(snapshot.symbol)
        if prev_dt is not None and bar_dt <= prev_dt:
            raise ValueError(
                f"Duplicate or out-of-order bar for {snapshot.symbol}: {bar_dt.isoformat()} <= {prev_dt.isoformat()}"
            )
        for sig in candidates:
            if sig.as_of_utc and _parse_utc(sig.as_of_utc) > bar_dt:
                raise ValueError(
                    f"Lookahead detected in signal {sig.signal_id}: {sig.as_of_utc} > {snapshot.bar_timestamp_utc}"
                )

        router_snap = snapshot.to_router_snapshot()
        router_port = portfolio.to_router_portfolio_state()
        engine_sigs = _safe_to_engine_signals(candidates)
        try:
            router_decision = self.router.route(
                router_snap,
                engine_sigs,
                router_port,
                entry_price=entry_price,
            )
        except Exception as exc:
            from backend.signals.adaptive_router import MarketRegime, RouterDecision
            router_decision = RouterDecision(
                approved=False,
                symbol=snapshot.symbol,
                regime=MarketRegime.NO_TRADE_TOXIC,
                rejection_reason=f"router_error:{exc}",
            )

        zbr_sigs = [s for s in candidates if _engine_matches(s.engine, EngineId.INTRADAY_ZBR)]
        tf_sigs = [s for s in candidates if _engine_matches(s.engine, EngineId.TREND_FOLLOWING)]
        mb_sigs = [s for s in candidates if _engine_matches(s.engine, EngineId.MOMENTUM_BREAKOUT)]
        tr_sigs = [s for s in candidates if _engine_matches(s.engine, EngineId.TREND_REVERSAL)]
        smc_sigs = [s for s in candidates if _engine_matches(s.engine, "smc_ict")]
        scalp_sigs = [s for s in candidates if _engine_matches(s.engine, EngineId.SCALPING)]

        blocked = snapshot.macro_blocked or snapshot.news_blocked
        results: dict[str, dict[str, Any]] = {}

        for model_name in SHADOW_LAB_MODELS:
            approved = False
            reason = "no_signal"
            lots_by_account: dict[str, float] = {}

            if model_name == "Champion":
                approved = bool(zbr_sigs) and not blocked
                reason = "champion_zbr" if approved else ("blocked" if blocked else "no_zbr_signal")
            elif model_name == "P_Core3+P7":
                approved = (snapshot.symbol in _CORE3_SYMBOLS) and router_decision.approved
                reason = "p_core3_p7_approved" if approved else (router_decision.rejection_reason or "outside_core3")
            elif model_name == "V21_Calibrated_NoRAG":
                if snapshot.symbol not in _CORE3_SYMBOLS:
                    approved = False
                    reason = "outside_core3"
                elif router_decision.approved and router_decision.selected_engine is not None:
                    sl_price = (
                        entry_price - router_decision.sl_distance
                        if router_decision.direction == "LONG"
                        else entry_price + router_decision.sl_distance
                    )
                    top_score = max(
                        (s.score for s in candidates if _engine_matches(s.engine, router_decision.selected_engine)),
                        default=75.0,
                    )
                    for acct_bal in self.config.virtual_accounts_usd:
                        sz = self.acm.compute_position_size(
                            CapitalState(equity=acct_bal),
                            spec,
                            entry_price,
                            sl_price,
                            setup_score=top_score,
                            strategy=router_decision.selected_engine.value,
                            regime=router_decision.regime.value,
                        )
                        lots_by_account[f"${int(acct_bal)}"] = sz.lots if sz.allowed else 0.0
                    approved = any(v > 0 for v in lots_by_account.values())
                    reason = "v21_calibrated_sized" if approved else "acm_rejected"
                else:
                    approved = False
                    reason = router_decision.rejection_reason or "router_rejected"
            elif model_name == "V3_Unified_System":
                if blocked:
                    approved = False
                    reason = "macro_or_news_blocked"
                elif router_decision.approved and mtf_alignment_score >= 0.5:
                    sl_price = (
                        entry_price - router_decision.sl_distance
                        if router_decision.direction == "LONG"
                        else entry_price + router_decision.sl_distance
                    )
                    top_score = max(
                        (s.score for s in candidates if router_decision.selected_engine and _engine_matches(s.engine, router_decision.selected_engine)),
                        default=75.0,
                    )
                    for acct_bal in self.config.virtual_accounts_usd:
                        sz = self.acm.compute_position_size(
                            CapitalState(equity=acct_bal),
                            spec,
                            entry_price,
                            sl_price,
                            setup_score=top_score,
                            strategy=router_decision.selected_engine.value if router_decision.selected_engine else "v3",
                            regime=router_decision.regime.value,
                        )
                        lots_by_account[f"${int(acct_bal)}"] = sz.lots if sz.allowed else 0.0
                    approved = any(v > 0 for v in lots_by_account.values())
                    reason = f"v3_unified_{liquidity_bias.lower()}" if approved else "acm_rejected"
                else:
                    approved = False
                    reason = "low_mtf_alignment" if router_decision.approved else (router_decision.rejection_reason or "router_rejected")
            elif model_name == "TF":
                approved = bool(tf_sigs) and not blocked
                reason = "tf_signal" if approved else "no_tf_signal"
            elif model_name == "MB":
                approved = bool(mb_sigs) and not blocked
                reason = "mb_signal" if approved else "no_mb_signal"
            elif model_name == "TR":
                approved = bool(tr_sigs) and not blocked
                reason = "tr_signal" if approved else "no_tr_signal"
            elif model_name == "SMC/ICT":
                approved = bool(smc_sigs) and not blocked
                reason = "smc_ict_signal" if approved else "no_smc_ict_signal"
            elif model_name == "Scalping":
                approved = bool(scalp_sigs) and not blocked
                reason = "scalping_signal" if approved else "no_scalping_signal"

            m = self.models[model_name]
            m.signals_seen += 1
            if approved:
                m.approved_entries += 1
            else:
                m.vetoed_entries += 1

            results[model_name] = {
                "shadow_only": True,
                "orders_sent": 0,
                "zero_credentials": True,
                "approved": approved,
                "reason": reason,
                "lots_by_account": lots_by_account,
                "rag_observed_only": rag_would_veto,
                "ml_prob_observed_only": ml_prob,
            }

        self._last_bar_by_symbol[snapshot.symbol] = bar_dt
        return results

    def record_trade_outcome(
        self,
        model_name: str,
        pnl_r: float,
        *,
        risk_pct: float = 0.01,
    ) -> None:
        """Record a virtual trade outcome across all virtual accounts ($50, $100, $500)."""
        if model_name not in self.models:
            raise KeyError(f"Unknown ShadowLab model: {model_name!r}")
        for acct in self.models[model_name].accounts.values():
            acct.record_outcome(pnl_r, risk_pct=risk_pct)

    def summary(self) -> dict[str, Any]:
        """Return full ShadowLab comparison metrics across models and virtual accounts."""
        models_out: dict[str, Any] = {}
        for name, comp in self.models.items():
            models_out[name] = {
                "signals_seen": comp.signals_seen,
                "approved_entries": comp.approved_entries,
                "vetoed_entries": comp.vetoed_entries,
                "orders_sent": comp.orders_sent,
                "accounts": {
                    label: {
                        "initial_balance_usd": acct.initial_balance_usd,
                        "equity_usd": acct.equity_usd,
                        "realized_r": acct.realized_r,
                        "realized_pnl_usd": acct.realized_pnl_usd,
                        "max_drawdown_pct": acct.max_drawdown_pct,
                        "trades_count": acct.trades_count,
                        "win_rate": round(acct.win_rate, 4),
                        "expectancy_r": round(acct.expectancy_r, 4),
                        "orders_sent": acct.orders_sent,
                    }
                    for label, acct in comp.accounts.items()
                },
            }
        return {
            "shadow_only": True,
            "zero_credentials": self.config.zero_credentials,
            "orders_sent": self.orders_sent,
            "v21_freeze_timestamp_utc": self.config.v21_freeze_timestamp_utc,
            "v3_freeze_timestamp_utc": self.config.v3_freeze_timestamp_utc,
            "virtual_accounts_usd": [float(a) for a in self.config.virtual_accounts_usd],
            "models": models_out,
        }


@dataclass(frozen=True)
class UnifiedCycleResult:
    """Complete immutable output of a single `UnifiedV3System.run_cycle` call."""

    cycle_id: str
    symbol: str
    bar_timestamp_utc: str
    champion_decision: StrategyDecision
    champion_execution: ExecutionDecision
    router_decision: StrategyDecision | None = None
    risk_decision: RiskDecision | None = None
    profit_protection: ProfitProtectionDecision | None = None
    market_intelligence: Any | None = None
    shadow_results: tuple[ShadowResult, ...] = ()
    learning_events: tuple[LearningEvent, ...] = ()
    shadow_lab_snapshot: Mapping[str, Any] | None = None
    prospective_runner_snapshot: Mapping[str, Any] | None = None
    system_errors: tuple[SystemErrorRecord, ...] = ()
    orders_sent_by_v3: int = 0
    positions_modified_by_v3: int = 0
    config_hash: str = ""


class UnifiedV3System:
    """Coordinates all BOTXRP V3.0 intelligence, routing, risk, RAG/ML, and shadow layers.

    Strict Codex CLI (`task-4028`) invariants:
    1. Never sends orders or modifies real positions for any component in
       `SHADOW`, `LOG_ONLY`, `PASSIVE`, `OFFLINE`, `SIMULATION`, or `DISABLED`,
       nor when `real_trading=DISABLED`.
    2. Decision & state isolation: Champion receives unmutated inputs and any
       exception or timeout in P7, Router, RAG/ML, or ShadowLab is captured in
       `system_errors` without altering Champion's decision.
    3. Atomic flag reload (`reload_flags`): invalid, contradictory, or missing
       flags are rejected atomically while preserving previous valid flags.
    """

    def __init__(
        self,
        flags: V3FeatureFlags | None = None,
        *,
        mtf_analyzer: MultiTimeframeAnalyzer | None = None,
        liquidity_engine: LiquidityIntelligenceEngine | None = None,
        market_intelligence: ContinuousMarketIntelligence | None = None,
        opportunity_engine: OpportunityIntelligenceEngine | None = None,
        adaptive_router: AdaptiveStrategyRouter | None = None,
        adaptive_capital: AdaptiveCapitalManager | None = None,
        p7_observer: PortfolioProfitLogOnlyObserver | None = None,
        rag_intelligence: RAGKnowledgeIntelligence | None = None,
        learning_pipeline: ContinuousLearningPipeline | None = None,
        prospective_runner: ProspectiveShadowRunner | None = None,
        shadow_lab: UnifiedShadowLab | None = None,
        p7_log_path: str = "data/shadow/v3_p7_log_only.jsonl",
        p7_state_path: str | None = None,
        champion_order_hook: Callable[[StrategyDecision], str] | None = None,
    ) -> None:
        self.flags: V3FeatureFlags = flags if flags is not None else V3FeatureFlags()
        self.flags.validate()

        self.mtf_analyzer = mtf_analyzer or MultiTimeframeAnalyzer()
        self.liquidity_engine = liquidity_engine or LiquidityIntelligenceEngine()
        self.market_intelligence = market_intelligence or ContinuousMarketIntelligence(
            mtf_analyzer=self.mtf_analyzer,
            liquidity_engine=self.liquidity_engine,
        )
        self.opportunity_engine = opportunity_engine or OpportunityIntelligenceEngine()
        self.adaptive_router = adaptive_router or AdaptiveStrategyRouter(strict_sessions=True)
        self._champion_regime_classifier = AdaptiveStrategyRouter(strict_sessions=True)
        self.adaptive_capital = adaptive_capital or AdaptiveCapitalManager(
            AdaptiveCapitalConfig(enforce_recovery_risk_cap=True)
        )
        self.p7_observer = p7_observer or PortfolioProfitLogOnlyObserver(
            session_id="v3_p7_observer",
            log_path=p7_log_path,
            state_path=p7_state_path,
            config=PortfolioTrailingConfig(),
        )
        self.rag_intelligence = rag_intelligence or RAGKnowledgeIntelligence()
        self.learning_pipeline = learning_pipeline or ContinuousLearningPipeline()
        self.prospective_runner = prospective_runner or ProspectiveShadowRunner(
            ProspectiveShadowConfig(freeze_timestamp_utc=V21_FREEZE_TIMESTAMP_UTC)
        )
        self.shadow_lab = shadow_lab or UnifiedShadowLab()
        self._champion_order_hook = champion_order_hook

        self.system_errors: list[SystemErrorRecord] = []
        self.flag_reload_history: list[FlagReloadResult] = []
        self.orders_sent_by_v3: int = 0
        self.positions_modified_by_v3: int = 0

    @classmethod
    def from_config(cls, raw_cfg: Mapping[str, Any], **kwargs: Any) -> "UnifiedV3System":
        """Fail-safe startup: invalid config falls back to safe Demo defaults."""
        flags = V3FeatureFlags.from_dict(raw_cfg, fail_safe=True)
        instance = cls(flags=flags, **kwargs)
        if flags.fallback_used:
            instance._record_error(
                "feature_flags",
                FeatureFlagError("Startup config invalid; fell back to safe Demo defaults"),
            )
        return instance

    def _record_error(self, component: str, exc: BaseException) -> SystemErrorRecord:
        err = SystemErrorRecord(
            timestamp_utc=_utc_now_iso(),
            component=component,
            error_type=type(exc).__name__,
            message=str(exc),
            isolated_from_champion=True,
        )
        self.system_errors.append(err)
        return err

    def reload_flags(self, new_cfg: V3FeatureFlags | Mapping[str, Any]) -> FlagReloadResult:
        """Atomically validate and apply new flags, or reject preserving prior valid flags."""
        prev_hash = self.flags.config_hash
        try:
            if isinstance(new_cfg, V3FeatureFlags):
                new_cfg.validate()
                validated = new_cfg
            elif isinstance(new_cfg, Mapping):
                validated = V3FeatureFlags.from_dict(new_cfg, fail_safe=False)
            else:
                raise FeatureFlagError(f"Unsupported flag config type: {type(new_cfg).__name__}")
        except Exception as exc:
            self._record_error("feature_flags", exc)
            result = FlagReloadResult(
                accepted=False,
                previous_hash=prev_hash,
                current_hash=prev_hash,
                error=str(exc),
            )
            self.flag_reload_history.append(result)
            return result

        self.flags = validated
        result = FlagReloadResult(
            accepted=True,
            previous_hash=prev_hash,
            current_hash=validated.config_hash,
        )
        self.flag_reload_history.append(result)
        return result

    def can_component_execute(self, component: str) -> bool:
        """True only when component is ACTIVE, trade-capable, and real_trading rules allow it."""
        mode = self.flags.get_mode(component)
        if mode in NON_EXECUTING_MODES:
            return False
        if self.flags.get_mode("real_trading") == ComponentMode.DISABLED and self.flags.trading_mode == "real":
            return False
        return self.flags.can_execute_orders(component)

    def can_component_modify_positions(self, component: str) -> bool:
        """True only when component is ACTIVE, modify-capable, and real_trading rules allow it."""
        mode = self.flags.get_mode(component)
        if mode in NON_EXECUTING_MODES:
            return False
        if self.flags.get_mode("real_trading") == ComponentMode.DISABLED and self.flags.trading_mode == "real":
            return False
        return self.flags.can_modify_positions(component)

    def evaluate_champion(
        self,
        snapshot: MarketSnapshot,
        signals: Sequence[TradingSignal],
        portfolio: PortfolioState,
        *,
        entry_price: float = 0.0,
    ) -> tuple[StrategyDecision, ExecutionDecision]:
        """Pure, isolated Champion ZBR evaluation using only immutable inputs."""
        regime = self._champion_regime_classifier.classify_regime(snapshot.to_router_snapshot())
        zbr_signals = [s for s in signals if _engine_matches(s.engine, EngineId.INTRADAY_ZBR)]
        champ_mode = self.flags.get_mode("champion_zbr")

        if champ_mode == ComponentMode.DISABLED:
            decision = StrategyDecision(
                approved=False,
                symbol=snapshot.symbol,
                regime=regime,
                rejection_reason="champion_disabled",
                shadow_only=True,
            )
        elif snapshot.macro_blocked or snapshot.news_blocked:
            decision = StrategyDecision(
                approved=False,
                symbol=snapshot.symbol,
                regime=regime,
                rejection_reason="macro_or_news_blocked",
                shadow_only=(champ_mode != ComponentMode.ACTIVE),
            )
        elif portfolio.daily_realized_r <= portfolio.daily_loss_limit_r:
            decision = StrategyDecision(
                approved=False,
                symbol=snapshot.symbol,
                regime=regime,
                rejection_reason="daily_loss_limit_reached",
                shadow_only=(champ_mode != ComponentMode.ACTIVE),
            )
        elif not zbr_signals:
            decision = StrategyDecision(
                approved=False,
                symbol=snapshot.symbol,
                regime=regime,
                rejection_reason="no_zbr_signal",
                shadow_only=(champ_mode != ComponentMode.ACTIVE),
            )
        else:
            best = max(zbr_signals, key=lambda s: s.score)
            decision = StrategyDecision(
                approved=True,
                symbol=snapshot.symbol,
                regime=regime,
                selected_engine=EngineId.INTRADAY_ZBR,
                direction=best.direction.upper(),
                sl_distance=best.sl_distance,
                shadow_only=(champ_mode != ComponentMode.ACTIVE),
            )

        can_exec = (
            decision.approved
            and self.can_component_execute("champion_zbr")
            and self._champion_order_hook is not None
        )
        order_id = ""
        executed = False
        if can_exec and self._champion_order_hook is not None:
            order_id = self._champion_order_hook(decision)
            executed = True

        exec_decision = ExecutionDecision(
            executed=executed,
            symbol=snapshot.symbol,
            side="BUY" if decision.direction == "LONG" else ("SELL" if decision.direction == "SHORT" else ""),
            volume=0.0,
            mode=champ_mode.value,
            dry_run=not executed,
            order_id=order_id,
            fill_price=entry_price if executed else 0.0,
            reason=decision.rejection_reason or ("champion_executed" if executed else "champion_dry_run"),
        )
        return decision, exec_decision

    def run_cycle(
        self,
        snapshot: MarketSnapshot,
        signals: Sequence[TradingSignal],
        portfolio: PortfolioState,
        *,
        entry_price: float = 0.0,
        spec: SymbolSpec | None = None,
        capital_state: CapitalState | None = None,
        frames: Mapping[str, Any] | None = None,
        rag_would_veto: bool = False,
        ml_prob: float | None = None,
    ) -> UnifiedCycleResult:
        """Run one unified cycle with strict Champion isolation and zero V3 order execution."""
        cycle_id = f"v3-{uuid.uuid4().hex[:12]}"
        cycle_errors: list[SystemErrorRecord] = []
        shadow_results: list[ShadowResult] = []
        learning_events: list[LearningEvent] = []

        # 0. Strict causal pre-filter BEFORE Champion evaluation (no future/unverified signals reach Champion, hook, router, sizing, or shadow).
        causal_signals: list[TradingSignal] = []
        bar_dt = None
        if not snapshot.bar_timestamp_utc:
            if signals:
                cycle_errors.append(
                    self._record_error(
                        "causality_guard",
                        ValueError("Missing snapshot.bar_timestamp_utc; stripping all signals for causality safety"),
                    )
                )
        else:
            try:
                bar_dt = _parse_strict_utc_timestamp(snapshot.bar_timestamp_utc)
            except Exception as exc:
                cycle_errors.append(
                    self._record_error(
                        "causality_guard",
                        ValueError(f"Invalid snapshot.bar_timestamp_utc ({snapshot.bar_timestamp_utc}): {exc}"),
                    )
                )
                bar_dt = None

        if bar_dt is not None:
            for sig in signals:
                if not sig.as_of_utc:
                    cycle_errors.append(
                        self._record_error(
                            "causality_guard",
                            ValueError(f"Missing signal.as_of_utc stripped: {sig.signal_id}"),
                        )
                    )
                    continue
                try:
                    sig_dt = _parse_strict_utc_timestamp(sig.as_of_utc)
                except Exception as exc:
                    cycle_errors.append(
                        self._record_error(
                            "causality_guard",
                            ValueError(f"Invalid signal.as_of_utc stripped: {sig.signal_id} ({sig.as_of_utc}): {exc}"),
                        )
                    )
                    continue
                if sig_dt > bar_dt:
                    cycle_errors.append(
                        self._record_error(
                            "causality_guard",
                            ValueError(f"Lookahead signal stripped: {sig.signal_id} ({sig.as_of_utc} > {snapshot.bar_timestamp_utc})"),
                        )
                    )
                    continue
                causal_signals.append(sig)

        # 1. Evaluate Champion FIRST with immutable causal inputs, isolated from all V3 components.
        champion_decision, champion_execution = self.evaluate_champion(
            snapshot,
            causal_signals,
            portfolio,
            entry_price=entry_price or snapshot.h1_close,
        )

        # 2. Continuous Market Intelligence (passive/observation).
        intel_snap = None
        mtf_alignment = 1.0
        liquidity_bias = "NEUTRAL"
        if self.flags.get_mode("market_intelligence") != ComponentMode.DISABLED and frames:
            try:
                intel_snap = self.market_intelligence.on_candle_close(
                    snapshot.symbol,
                    frames,
                    spread=snapshot.spread_pct,
                )
                if intel_snap is not None:
                    mtf_alignment = intel_snap.mtf_alignment_score
                    liquidity_bias = intel_snap.trend_direction
            except Exception as exc:
                cycle_errors.append(self._record_error("market_intelligence", exc))

        # 3. Opportunity Intelligence (passive telemetry; only the selected ZBR signal is marked ACCEPTED).
        try:
            zbr_candidates = [s for s in causal_signals if _engine_matches(s.engine, EngineId.INTRADAY_ZBR)]
            selected_zbr_id = (
                max(zbr_candidates, key=lambda s: s.score).signal_id
                if champion_decision.approved and zbr_candidates
                else None
            )
            for sig in causal_signals:
                opp = self.opportunity_engine.record_detected(
                    timestamp=sig.as_of_utc or snapshot.bar_timestamp_utc or _utc_now_iso(),
                    symbol=sig.symbol,
                    timeframe="M5",
                    engine_id=sig.engine.value if isinstance(sig.engine, EngineId) else str(sig.engine),
                    direction=sig.direction,
                    entry_price=sig.entry_price or entry_price or snapshot.h1_close,
                    stop_loss=(sig.entry_price or entry_price or snapshot.h1_close) - sig.sl_distance,
                    take_profit=(sig.entry_price or entry_price or snapshot.h1_close) + (sig.tp_distance or sig.sl_distance * 2.0),
                    opportunity_id=sig.signal_id,
                )
                if selected_zbr_id is not None and sig.signal_id == selected_zbr_id:
                    self.opportunity_engine.mark_accepted(opp.opportunity_id, latency_ms=0.5, reason="champion_approved")
                else:
                    self.opportunity_engine.mark_rejected(
                        opp.opportunity_id,
                        latency_ms=0.5,
                        reason=champion_decision.rejection_reason or "not_selected",
                    )
        except Exception as exc:
            cycle_errors.append(self._record_error("opportunity_intelligence", exc))

        # 4. Adaptive Strategy Router (isolated; never executes orders in SHADOW/LOG_ONLY/DISABLED).
        router_decision: StrategyDecision | None = None
        router_mode = self.flags.get_mode("adaptive_router")
        if router_mode != ComponentMode.DISABLED:
            try:
                r_dec = self.adaptive_router.route(
                    snapshot.to_router_snapshot(),
                    _safe_to_engine_signals(causal_signals),
                    portfolio.to_router_portfolio_state(),
                    entry_price=entry_price or snapshot.h1_close,
                )
                router_shadow = router_mode in NON_EXECUTING_MODES or not self.can_component_execute("adaptive_router")
                router_decision = StrategyDecision.from_router_decision(r_dec, shadow_only=router_shadow)
                shadow_results.append(
                    ShadowResult(
                        component="adaptive_router",
                        symbol=snapshot.symbol,
                        signal_id=cycle_id,
                        would_execute=router_decision.approved,
                        decision_summary=router_decision.rejection_reason or (
                            router_decision.selected_engine.value
                            if isinstance(router_decision.selected_engine, EngineId)
                            else str(router_decision.selected_engine or "approved")
                        ),
                        config_hash=self.flags.config_hash,
                        metadata={"shadow_only": router_shadow, "orders_sent": 0},
                    )
                )
            except Exception as exc:
                cycle_errors.append(self._record_error("adaptive_router", exc))

        # 5. Adaptive Capital Manager (sizing in SHADOW/LOG_ONLY, never sends orders).
        risk_decision: RiskDecision | None = None
        acm_mode = self.flags.get_mode("adaptive_capital_manager")
        if acm_mode != ComponentMode.DISABLED and spec is not None:
            try:
                cap_state = capital_state or CapitalState(equity=portfolio.equity_usd)
                sl_dist = (
                    router_decision.sl_distance
                    if router_decision and router_decision.sl_distance > 0
                    else (causal_signals[0].sl_distance if causal_signals else max(snapshot.h1_atr, 0.001))
                )
                ref_price = entry_price or snapshot.h1_close or 1.0
                sl_price = ref_price - sl_dist
                sizing = self.adaptive_capital.compute_position_size(
                    cap_state,
                    spec,
                    ref_price,
                    sl_price,
                    setup_score=max((s.score for s in causal_signals), default=75.0),
                    strategy=(
                        router_decision.selected_engine.value
                        if router_decision and isinstance(router_decision.selected_engine, EngineId)
                        else "champion_zbr"
                    ),
                    regime=(router_decision.regime.value if router_decision else MarketRegime.TREND_MODERATE.value),
                )
                risk_decision = RiskDecision.from_sizing_decision(
                    sizing,
                    symbol=snapshot.symbol,
                    shadow_only=(acm_mode in NON_EXECUTING_MODES),
                    metadata={"orders_sent": 0},
                )
            except Exception as exc:
                cycle_errors.append(self._record_error("adaptive_capital_manager", exc))

        # 6. Portfolio Profit Supervisor P7 (isolated; log-only unless explicitly ACTIVE & authorized).
        profit_protection: ProfitProtectionDecision | None = None
        p7_mode = self.flags.get_mode("portfolio_profit_p7")
        if p7_mode != ComponentMode.DISABLED:
            try:
                obs_ts = _parse_utc(snapshot.bar_timestamp_utc) if snapshot.bar_timestamp_utc else datetime.now(timezone.utc)
                p7_obs = self.p7_observer.observe(
                    [p.to_portfolio_snapshot() for p in portfolio.open_positions],
                    realized_session_pnl_usd=portfolio.realized_session_pnl_usd,
                    champion_actual_pnl_usd=portfolio.realized_session_pnl_usd + portfolio.unrealized_floating_pnl_usd,
                    now_utc=obs_ts,
                )
                allow_modify = self.can_component_modify_positions("portfolio_profit_p7")
                profit_protection = ProfitProtectionDecision(
                    session_id=str(p7_obs.get("session_id", "v3_p7_observer")),
                    mode=p7_mode.value,
                    net_session_profit_usd=float(p7_obs.get("net_session_profit_usd", 0.0)),
                    flow_adjusted_peak_usd=float(p7_obs.get("flow_adjusted_peak_usd", 0.0)),
                    trailing_floor_usd=float(p7_obs.get("trailing_floor_usd", 0.0)),
                    drawdown_from_peak_usd=float(p7_obs.get("drawdown_from_peak_usd", 0.0)),
                    drawdown_from_peak_pct=float(p7_obs.get("drawdown_from_peak_pct", 0.0)),
                    effective_trailing_pct=float(p7_obs.get("effective_trailing_pct", 0.0)),
                    unprotected_floating_usd=float(p7_obs.get("unprotected_floating_usd", 0.0)),
                    block_new_entries=bool(p7_obs.get("block_new_entries", False)) if allow_modify else False,
                    apply_modifications=allow_modify,
                )
            except Exception as exc:
                cycle_errors.append(self._record_error("portfolio_profit_p7", exc))

        # 7. RAG Knowledge & Continuous Learning (passive observation, zero order authority).
        rag_mode = self.flags.get_mode("rag_experience")
        ml_mode = self.flags.get_mode("ml_filter")
        if rag_mode != ComponentMode.DISABLED or ml_mode != ComponentMode.DISABLED:
            try:
                regime_str = (
                    router_decision.regime.value
                    if router_decision is not None
                    else champion_decision.regime.value
                )
                matches = self.rag_intelligence.search(
                    query=f"{snapshot.symbol} {regime_str}",
                    market=snapshot.symbol,
                    regime=regime_str,
                    top_k=3,
                )
                evt = LearningEvent(
                    event_id=f"le-{uuid.uuid4().hex[:10]}",
                    event_type="SIGNAL_EVALUATED",
                    symbol=snapshot.symbol,
                    engine="champion_zbr",
                    source_component="rag_experience",
                    regime=regime_str,
                    features={
                        "h1_adx": snapshot.h1_adx,
                        "spread_pct": snapshot.spread_pct,
                        "rag_matches": float(len(matches)),
                        "ml_prob": float(ml_prob) if ml_prob is not None else 0.0,
                    },
                    metadata={"rag_would_veto": rag_would_veto, "can_execute_orders": False},
                )
                learning_events.append(evt)
            except Exception as exc:
                cycle_errors.append(self._record_error("rag_ml", exc))

        # 8. ProspectiveShadowRunner (V2.1 freeze >= 2026-12-04T18:55:00Z).
        prospective_snap = None
        if bar_dt is not None and spec is not None:
            try:
                if bar_dt >= _parse_utc(V21_FREEZE_TIMESTAMP_UTC):
                    prospective_snap = self.prospective_runner.evaluate_bar(
                        snapshot.to_router_snapshot(),
                        _safe_to_engine_signals(causal_signals),
                        portfolio.to_router_portfolio_state(),
                        entry_price=entry_price or snapshot.h1_close or 1.0,
                        spec=spec,
                        capital_state=capital_state or CapitalState(equity=portfolio.equity_usd),
                        rag_would_veto=rag_would_veto,
                        ml_prob=ml_prob,
                    )
            except Exception as exc:
                cycle_errors.append(self._record_error("prospective_shadow_runner", exc))

        # 9. UnifiedShadowLab (V3 freeze >= 2026-12-04T19:15:00Z, virtual $50/$100/$500, orders_sent=0).
        shadow_lab_snap = None
        if bar_dt is not None and spec is not None:
            try:
                if bar_dt >= _parse_utc(V3_FREEZE_TIMESTAMP_UTC):
                    shadow_lab_snap = self.shadow_lab.evaluate_bar(
                        snapshot,
                        causal_signals,
                        portfolio,
                        entry_price=entry_price or snapshot.h1_close or 1.0,
                        spec=spec,
                        mtf_alignment_score=mtf_alignment,
                        liquidity_bias=liquidity_bias,
                        rag_would_veto=rag_would_veto,
                        ml_prob=ml_prob,
                    )
            except Exception as exc:
                cycle_errors.append(self._record_error("unified_shadow_lab", exc))

        return UnifiedCycleResult(
            cycle_id=cycle_id,
            symbol=snapshot.symbol,
            bar_timestamp_utc=snapshot.bar_timestamp_utc,
            champion_decision=champion_decision,
            champion_execution=champion_execution,
            router_decision=router_decision,
            risk_decision=risk_decision,
            profit_protection=profit_protection,
            market_intelligence=intel_snap,
            shadow_results=tuple(shadow_results),
            learning_events=tuple(learning_events),
            shadow_lab_snapshot=shadow_lab_snap,
            prospective_runner_snapshot=prospective_snap,
            system_errors=tuple(cycle_errors),
            orders_sent_by_v3=self.orders_sent_by_v3,
            positions_modified_by_v3=self.positions_modified_by_v3,
            config_hash=self.flags.config_hash,
        )
