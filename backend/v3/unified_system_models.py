"""Constantes, helpers y DTOs del sistema unificado V3 (shadow lab y ciclos)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
from typing import Any, Mapping, Sequence

from backend.signals.adaptive_router import EngineId, EngineSignal
from backend.v3.contracts import (
    ExecutionDecision,
    LearningEvent,
    ProfitProtectionDecision,
    RiskDecision,
    ShadowResult,
    StrategyDecision,
    TradingSignal,
)
from backend.v3.feature_flags import ComponentMode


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

