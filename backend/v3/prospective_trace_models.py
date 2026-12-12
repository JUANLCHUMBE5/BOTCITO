"""Modelos, enums, errores y helpers del trace prospectivo (prospective_trace)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
from typing import Any, Mapping


class TraceError(ValueError):
    """Base error for prospective trace validation and integrity failures."""


class TraceNotFoundError(TraceError):
    """Raised when a referenced decision, order, deal, or position does not exist."""


class TraceIntegrityError(TraceError):
    """Raised on broken linkage, duplicate ID binding, or invalid state transition."""


class TraceCausalityError(TraceError):
    """Raised when timestamps violate causal ordering or freeze boundaries."""


class TraceMode(str, Enum):
    """Supported isolated prospective capture modes."""

    SHADOW = "SHADOW"
    DEMO = "DEMO"


class TraceStatus(str, Enum):
    """Lifecycle states of a prospective trace."""

    DECISION_RECORDED = "DECISION_RECORDED"
    DECISION_REJECTED = "DECISION_REJECTED"
    ORDER_SUBMITTED = "ORDER_SUBMITTED"
    DEAL_FILLED = "DEAL_FILLED"
    POSITION_OPENED = "POSITION_OPENED"
    PARTIALLY_CLOSED = "PARTIALLY_CLOSED"
    CLOSED = "CLOSED"
    OUTCOME_FINALIZED = "OUTCOME_FINALIZED"


_TERMINAL_STATUSES = frozenset({TraceStatus.DECISION_REJECTED, TraceStatus.OUTCOME_FINALIZED})

_QUARANTINED_CLOSE_REASONS = frozenset(
    {
        "exchange_desync_closed",
        "mt5_stop_out",
        "unconfirmed_order",
        "broker_error",
        "corrupted_outlier",
    }
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_utc(ts: str, *, field_name: str = "timestamp") -> datetime:
    raw = str(ts or "").strip()
    if not raw:
        raise TraceCausalityError(f"{field_name} must be a non-empty ISO-8601 UTC timestamp")
    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise TraceCausalityError(f"Invalid ISO-8601 timestamp for {field_name}: {ts!r}") from exc
    if dt.tzinfo is None:
        raise TraceCausalityError(f"{field_name} must include explicit timezone (UTC/+00:00): {ts!r}")
    return dt.astimezone(timezone.utc)


def _require_non_empty(value: str, field_name: str) -> str:
    cleaned = str(value or "").strip()
    if not cleaned:
        raise TraceError(f"{field_name} must be a non-empty string")
    return cleaned


def _coerce_mode(mode: TraceMode | str) -> TraceMode:
    if isinstance(mode, TraceMode):
        return mode
    raw = str(mode or "").strip().upper()
    try:
        return TraceMode(raw)
    except ValueError as exc:
        raise TraceError(f"Unsupported prospective trace mode {mode!r}; allowed: SHADOW, DEMO") from exc


def _sha256_json(payload: Any) -> str:
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class TraceDealLeg:
    """Single execution deal leg (`IN` entry or `OUT`/`OUT_BY` exit) bound to a trace."""

    deal_id: str
    order_id: str
    position_id: str
    entry_type: str  # "IN" | "OUT" | "OUT_BY"
    volume: float
    price: float
    deal_timestamp_utc: str
    profit_usd: float = 0.0
    commission_usd: float = 0.0
    swap_usd: float = 0.0
    fee_usd: float = 0.0
    reason: str = ""
    metadata: Mapping[str, Any] = field(default_factory=dict)

    @property
    def net_usd(self) -> float:
        return float(self.profit_usd + self.commission_usd + self.swap_usd + self.fee_usd)


@dataclass(frozen=True)
class NetOutcome:
    """Reconciled closure and net financial outcome for a prospective trace."""

    close_order_id: str
    close_deal_id: str
    close_price: float
    closed_volume: float
    close_reason: str
    close_timestamp_utc: str
    gross_pnl_usd: float
    commission_usd: float
    swap_usd: float
    fee_usd: float
    net_pnl_usd: float
    won: bool
    pnl_r: float | None
    holding_seconds: float
    learning_eligible: bool
    quarantine_reasons: tuple[str, ...] = ()
    mfe_usd: float | None = None
    mae_usd: float | None = None


@dataclass(frozen=True)
class ProspectiveTraceRecord:
    """Full immutable snapshot of a single decision-to-net-outcome trace."""

    decision_id: str
    account_id: str
    mode: TraceMode
    symbol: str
    engine: str
    direction: str
    approved: bool
    status: TraceStatus
    bar_timestamp_utc: str
    decision_timestamp_utc: str
    regime: str = ""
    session: str = ""
    asset_family: str = ""
    rejection_reason: str = ""
    entry_price_ref: float = 0.0
    stop_loss_price: float = 0.0
    take_profit_price: float = 0.0
    volume_lots: float = 0.0
    risk_usd: float = 0.0
    order_id: str = ""
    order_sent: bool = False
    order_timestamp_utc: str = ""
    entry_deal_id: str = ""
    entry_fill_price: float = 0.0
    entry_fill_volume: float = 0.0
    entry_deal_timestamp_utc: str = ""
    position_id: str = ""
    position_opened_utc: str = ""
    deals: tuple[TraceDealLeg, ...] = ()
    outcome: NetOutcome | None = None
    rag_observed_only: Mapping[str, Any] = field(default_factory=dict)
    ml_observed_only: Mapping[str, Any] = field(default_factory=dict)
    features_hash: str = ""
    features_values: tuple[float, ...] | None = None
    score: float | None = None
    slippage: float | None = None
    execution_mode: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)
    chain_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["mode"] = self.mode.value
        payload["status"] = self.status.value
        return payload


@dataclass(frozen=True)
class ChainVerificationResult:
    """Verification report for a single trace's causal and ID integrity."""

    decision_id: str
    valid: bool
    complete_trade_chain: bool
    learning_eligible: bool
    missing_links: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()
    chain_hash: str = ""
