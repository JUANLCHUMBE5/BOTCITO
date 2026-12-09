"""Isolated prospective execution traceability store for BOTXRP Shadow & Demo.

Guarantees end-to-end causal linkage and reconciliation across the full
trade lifecycle:
    decision_id -> order_id -> deal_id -> position_id -> cierre -> resultado neto

Design invariants:
1. Completely isolated from operational trading loops, V3.1C/D flags,
   `data/memory/rag_trade_memory.json`, and live MT5 execution.
2. Enforces monotonic causal timestamps (`bar_ts <= decision_ts <= order_ts <=
   entry_deal_ts <= close_ts`) and optional post-freeze enforcement.
3. Rejects ambiguous or duplicate ID bindings (`order_id`, `deal_id`,
   `position_id`) across distinct `decision_id` traces (no fallback matching).
4. Reconciles net outcome (`net_pnl_usd = gross_pnl_usd + commission_usd +
   swap_usd + fee_usd`, signed MT5 convention) and `pnl_r = net_pnl_usd /
   risk_usd`, quarantining incomplete or desynchronized closures from
   future RAG/ML learning exports.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any, Mapping, Sequence
import uuid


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


_SQLITE_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS prospective_traces (
        decision_id TEXT PRIMARY KEY,
        account_id TEXT NOT NULL,
        mode TEXT NOT NULL,
        symbol TEXT NOT NULL,
        status TEXT NOT NULL,
        approved INTEGER NOT NULL,
        order_id TEXT,
        entry_deal_id TEXT,
        position_id TEXT,
        close_deal_id TEXT,
        bar_timestamp_utc TEXT NOT NULL,
        decision_timestamp_utc TEXT NOT NULL,
        close_timestamp_utc TEXT,
        net_pnl_usd REAL,
        pnl_r REAL,
        learning_eligible INTEGER NOT NULL DEFAULT 0,
        score REAL,
        slippage REAL,
        execution_mode TEXT,
        mfe_usd REAL,
        mae_usd REAL,
        chain_hash TEXT NOT NULL,
        payload_json TEXT NOT NULL,
        updated_at_utc TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS prospective_trace_deals (
        deal_id TEXT PRIMARY KEY,
        decision_id TEXT NOT NULL,
        order_id TEXT NOT NULL,
        position_id TEXT NOT NULL,
        entry_type TEXT NOT NULL,
        deal_timestamp_utc TEXT NOT NULL,
        payload_json TEXT NOT NULL
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_pt_order_id ON prospective_traces(order_id) WHERE order_id IS NOT NULL AND order_id != ''",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_pt_entry_deal_id ON prospective_traces(entry_deal_id) WHERE entry_deal_id IS NOT NULL AND entry_deal_id != ''",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_pt_position_id ON prospective_traces(position_id) WHERE position_id IS NOT NULL AND position_id != ''",
    "CREATE INDEX IF NOT EXISTS idx_pt_acct_mode_status ON prospective_traces(account_id, mode, status)",
    "CREATE INDEX IF NOT EXISTS idx_ptd_decision ON prospective_trace_deals(decision_id)",
)


class ProspectiveTraceStore:
    """Thread-safe isolated SQLite WAL store for prospective Shadow/Demo traceability."""

    def __init__(
        self,
        db_path: str | Path = ":memory:",
        *,
        freeze_timestamp_utc: str | None = None,
    ) -> None:
        self._db_path = str(db_path)
        self._freeze_dt = (
            _parse_utc(freeze_timestamp_utc, field_name="freeze_timestamp_utc")
            if freeze_timestamp_utc
            else None
        )
        self._lock = threading.RLock()
        if self._db_path != ":memory:":
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            self._db_path,
            isolation_level=None,
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        if self._db_path != ":memory:":
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA synchronous=NORMAL;")
        self._conn.execute("PRAGMA busy_timeout=5000;")
        for ddl in _SQLITE_SCHEMA:
            self._conn.execute(ddl)
        self._ensure_columns()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------------
    # Stage 1: Decision
    # ------------------------------------------------------------------

    def record_decision(
        self,
        *,
        account_id: str,
        mode: TraceMode | str,
        symbol: str,
        engine: str,
        direction: str,
        bar_timestamp_utc: str,
        approved: bool,
        decision_id: str | None = None,
        decision_timestamp_utc: str | None = None,
        regime: str = "",
        session: str = "",
        asset_family: str = "",
        rejection_reason: str = "",
        entry_price_ref: float = 0.0,
        stop_loss_price: float = 0.0,
        take_profit_price: float = 0.0,
        volume_lots: float = 0.0,
        risk_usd: float = 0.0,
        features_24d: Sequence[float] | None = None,
        rag_observed_only: Mapping[str, Any] | None = None,
        ml_observed_only: Mapping[str, Any] | None = None,
        score: float | None = None,
        execution_mode: str | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> ProspectiveTraceRecord:
        """Record the initial decision (approved or rejected) with causal timestamp validation."""
        acct = _require_non_empty(account_id, "account_id")
        trace_mode = _coerce_mode(mode)
        sym = _require_non_empty(symbol, "symbol")
        eng = _require_non_empty(engine, "engine")
        dir_norm = _require_non_empty(direction, "direction").upper()
        if dir_norm not in {"LONG", "SHORT"}:
            raise TraceError(f"direction must be LONG or SHORT, got {direction!r}")

        dec_id = (
            _require_non_empty(decision_id, "decision_id")
            if decision_id is not None
            else f"dec_{uuid.uuid4().hex[:16]}"
        )
        bar_dt = _parse_utc(bar_timestamp_utc, field_name="bar_timestamp_utc")
        dec_ts = decision_timestamp_utc or _utc_now_iso()
        dec_dt = _parse_utc(dec_ts, field_name="decision_timestamp_utc")

        if self._freeze_dt is not None and bar_dt < self._freeze_dt:
            raise TraceCausalityError(
                f"bar_timestamp_utc ({bar_dt.isoformat()}) precedes freeze ({self._freeze_dt.isoformat()})"
            )
        if dec_dt < bar_dt:
            raise TraceCausalityError(
                f"decision_timestamp_utc ({dec_dt.isoformat()}) precedes bar_timestamp_utc ({bar_dt.isoformat()})"
            )
        if not approved and not str(rejection_reason or "").strip():
            raise TraceError("rejection_reason is required when approved=False")

        feat_hash = _sha256_json([float(x) for x in features_24d]) if features_24d is not None else ""
        feat_vals = tuple(float(x) for x in features_24d) if features_24d is not None else None
        status = TraceStatus.DECISION_RECORDED if approved else TraceStatus.DECISION_REJECTED
        record = ProspectiveTraceRecord(
            decision_id=dec_id,
            account_id=acct,
            mode=trace_mode,
            symbol=sym,
            engine=eng,
            direction=dir_norm,
            approved=bool(approved),
            status=status,
            bar_timestamp_utc=bar_dt.isoformat(),
            decision_timestamp_utc=dec_dt.isoformat(),
            regime=str(regime or ""),
            session=str(session or ""),
            asset_family=str(asset_family or ""),
            rejection_reason=str(rejection_reason or ""),
            entry_price_ref=float(entry_price_ref),
            stop_loss_price=float(stop_loss_price),
            take_profit_price=float(take_profit_price),
            volume_lots=float(volume_lots),
            risk_usd=float(risk_usd),
            rag_observed_only=dict(rag_observed_only or {}),
            ml_observed_only=dict(ml_observed_only or {}),
            features_hash=feat_hash,
            features_values=feat_vals,
            score=float(score) if score is not None else None,
            execution_mode=str(execution_mode) if execution_mode is not None else None,
            metadata=dict(metadata or {}),
        )
        record = self._with_chain_hash(record)

        with self._lock:
            self._begin()
            try:
                if self._fetch_raw_by_decision(dec_id) is not None:
                    raise TraceIntegrityError(f"Duplicate decision_id {dec_id!r}")
                self._insert_trace(record)
                self._commit()
            except Exception:
                self._rollback()
                raise
        return record

    # ------------------------------------------------------------------
    # Stage 2: Order
    # ------------------------------------------------------------------

    def link_order(
        self,
        decision_id: str,
        order_id: str,
        *,
        order_sent: bool | None = None,
        order_timestamp_utc: str | None = None,
        volume_lots: float | None = None,
    ) -> ProspectiveTraceRecord:
        """Bind `decision_id -> order_id` respecting Shadow (`order_sent=False`) vs Demo."""
        dec_id = _require_non_empty(decision_id, "decision_id")
        ord_id = _require_non_empty(order_id, "order_id")
        ord_ts = order_timestamp_utc or _utc_now_iso()
        ord_dt = _parse_utc(ord_ts, field_name="order_timestamp_utc")

        with self._lock:
            self._begin()
            try:
                rec = self._require_trace(dec_id)
                self._ensure_not_terminal(rec)
                if not rec.approved:
                    raise TraceIntegrityError(f"Cannot link order to rejected decision {dec_id!r}")
                if rec.order_id and rec.order_id != ord_id:
                    raise TraceIntegrityError(
                        f"Decision {dec_id!r} already linked to order_id {rec.order_id!r}, cannot rebind to {ord_id!r}"
                    )
                self._ensure_unique_field("order_id", ord_id, dec_id)

                dec_dt = _parse_utc(rec.decision_timestamp_utc, field_name="decision_timestamp_utc")
                if ord_dt < dec_dt:
                    raise TraceCausalityError(
                        f"order_timestamp_utc ({ord_dt.isoformat()}) precedes decision_timestamp_utc ({dec_dt.isoformat()})"
                    )

                effective_sent = (rec.mode == TraceMode.DEMO) if order_sent is None else bool(order_sent)
                if rec.mode == TraceMode.SHADOW and effective_sent:
                    raise TraceIntegrityError("SHADOW trace cannot have order_sent=True")

                updated = self._replace_record(
                    rec,
                    order_id=ord_id,
                    order_sent=effective_sent,
                    order_timestamp_utc=ord_dt.isoformat(),
                    volume_lots=float(volume_lots) if volume_lots is not None else rec.volume_lots,
                    status=TraceStatus.ORDER_SUBMITTED if rec.status == TraceStatus.DECISION_RECORDED else rec.status,
                )
                self._update_trace(updated)
                self._commit()
                return updated
            except Exception:
                self._rollback()
                raise

    # ------------------------------------------------------------------
    # Stage 3: Deal Fill (entry or exit)
    # ------------------------------------------------------------------

    def link_deal(
        self,
        *,
        order_id: str,
        deal_id: str,
        entry_type: str = "IN",
        volume: float,
        price: float,
        position_id: str = "",
        deal_timestamp_utc: str | None = None,
        profit_usd: float = 0.0,
        commission_usd: float = 0.0,
        swap_usd: float = 0.0,
        fee_usd: float = 0.0,
        reason: str = "",
        metadata: Mapping[str, Any] | None = None,
    ) -> ProspectiveTraceRecord:
        """Bind `order_id -> deal_id` (and optional `position_id`) for IN or OUT/OUT_BY deals."""
        ord_id = _require_non_empty(order_id, "order_id")
        dl_id = _require_non_empty(deal_id, "deal_id")
        etype = _require_non_empty(entry_type, "entry_type").upper()
        if etype not in {"IN", "OUT", "OUT_BY"}:
            raise TraceError(f"entry_type must be IN, OUT, or OUT_BY; got {entry_type!r}")
        if float(volume) <= 0.0 or float(price) <= 0.0:
            raise TraceError("deal volume and price must be strictly positive")

        dl_ts = deal_timestamp_utc or _utc_now_iso()
        dl_dt = _parse_utc(dl_ts, field_name="deal_timestamp_utc")

        with self._lock:
            self._begin()
            try:
                rec = self._require_by_field("order_id", ord_id)
                self._ensure_not_terminal(rec)
                if self._deal_exists(dl_id):
                    raise TraceIntegrityError(f"Duplicate deal_id {dl_id!r}")

                ord_dt = _parse_utc(rec.order_timestamp_utc, field_name="order_timestamp_utc")
                if dl_dt < ord_dt:
                    raise TraceCausalityError(
                        f"deal_timestamp_utc ({dl_dt.isoformat()}) precedes order_timestamp_utc ({ord_dt.isoformat()})"
                    )

                pos_id = str(position_id or rec.position_id or "").strip()
                if pos_id:
                    self._ensure_unique_field("position_id", pos_id, rec.decision_id)

                leg = TraceDealLeg(
                    deal_id=dl_id,
                    order_id=ord_id,
                    position_id=pos_id,
                    entry_type=etype,
                    volume=float(volume),
                    price=float(price),
                    deal_timestamp_utc=dl_dt.isoformat(),
                    profit_usd=float(profit_usd),
                    commission_usd=float(commission_usd),
                    swap_usd=float(swap_usd),
                    fee_usd=float(fee_usd),
                    reason=str(reason or ""),
                    metadata=dict(metadata or {}),
                )
                self._insert_deal(rec.decision_id, leg)

                deals = (*rec.deals, leg)
                if etype == "IN":
                    if rec.entry_deal_id and rec.entry_deal_id != dl_id:
                        raise TraceIntegrityError(
                            f"Trace {rec.decision_id!r} already has entry_deal_id {rec.entry_deal_id!r}"
                        )
                    new_status = TraceStatus.POSITION_OPENED if pos_id else TraceStatus.DEAL_FILLED
                    slip: float | None = rec.slippage
                    if rec.entry_price_ref > 0.0:
                        if rec.direction in {"BUY", "LONG"}:
                            slip = float(price) - float(rec.entry_price_ref)
                        elif rec.direction in {"SELL", "SHORT"}:
                            slip = float(rec.entry_price_ref) - float(price)
                    updated = self._replace_record(
                        rec,
                        entry_deal_id=dl_id,
                        entry_fill_price=float(price),
                        entry_fill_volume=float(volume),
                        entry_deal_timestamp_utc=dl_dt.isoformat(),
                        position_id=pos_id or rec.position_id,
                        position_opened_utc=dl_dt.isoformat() if pos_id and not rec.position_opened_utc else rec.position_opened_utc,
                        slippage=slip,
                        deals=deals,
                        status=new_status,
                    )
                else:
                    updated = self._replace_record(rec, deals=deals)

                self._update_trace(updated)
                self._commit()
                return updated
            except Exception:
                self._rollback()
                raise

    # ------------------------------------------------------------------
    # Stage 4: Position Opened
    # ------------------------------------------------------------------

    def link_position(
        self,
        *,
        position_id: str,
        decision_id: str | None = None,
        order_id: str | None = None,
        deal_id: str | None = None,
        opened_timestamp_utc: str | None = None,
    ) -> ProspectiveTraceRecord:
        """Bind `position_id` to an already order- and entry-deal-linked trace."""
        pos_id = _require_non_empty(position_id, "position_id")
        open_ts = opened_timestamp_utc or _utc_now_iso()
        open_dt = _parse_utc(open_ts, field_name="opened_timestamp_utc")

        with self._lock:
            self._begin()
            try:
                rec = self._resolve_single_trace(
                    decision_id=decision_id,
                    order_id=order_id,
                    deal_id=deal_id,
                )
                self._ensure_not_terminal(rec)
                if not rec.order_id or not rec.entry_deal_id:
                    raise TraceIntegrityError(
                        f"Cannot link position_id {pos_id!r} before order_id and entry deal_id are linked on {rec.decision_id!r}"
                    )
                if rec.position_id and rec.position_id != pos_id:
                    raise TraceIntegrityError(
                        f"Trace {rec.decision_id!r} already bound to position_id {rec.position_id!r}, cannot rebind to {pos_id!r}"
                    )
                self._ensure_unique_field("position_id", pos_id, rec.decision_id)

                entry_dt = _parse_utc(rec.entry_deal_timestamp_utc, field_name="entry_deal_timestamp_utc")
                if open_dt < entry_dt:
                    raise TraceCausalityError(
                        f"opened_timestamp_utc ({open_dt.isoformat()}) precedes entry_deal_timestamp_utc ({entry_dt.isoformat()})"
                    )

                updated_deals = tuple(
                    TraceDealLeg(
                        deal_id=d.deal_id,
                        order_id=d.order_id,
                        position_id=d.position_id or pos_id,
                        entry_type=d.entry_type,
                        volume=d.volume,
                        price=d.price,
                        deal_timestamp_utc=d.deal_timestamp_utc,
                        profit_usd=d.profit_usd,
                        commission_usd=d.commission_usd,
                        swap_usd=d.swap_usd,
                        fee_usd=d.fee_usd,
                        reason=d.reason,
                        metadata=d.metadata,
                    )
                    for d in rec.deals
                )
                updated = self._replace_record(
                    rec,
                    position_id=pos_id,
                    position_opened_utc=open_dt.isoformat(),
                    deals=updated_deals,
                    status=TraceStatus.POSITION_OPENED,
                )
                self._update_trace(updated)
                self._conn.execute(
                    "UPDATE prospective_trace_deals SET position_id = ? WHERE decision_id = ? AND (position_id IS NULL OR position_id = '')",
                    (pos_id, rec.decision_id),
                )
                self._commit()
                return updated
            except Exception:
                self._rollback()
                raise

    # ------------------------------------------------------------------
    # Stage 5 & 6: Close & Net Outcome
    # ------------------------------------------------------------------

    def record_close(
        self,
        *,
        position_id: str,
        close_deal_id: str,
        close_price: float,
        closed_volume: float,
        close_reason: str,
        close_timestamp_utc: str | None = None,
        close_order_id: str = "",
        gross_pnl_usd: float = 0.0,
        commission_usd: float = 0.0,
        swap_usd: float = 0.0,
        fee_usd: float = 0.0,
        expected_net_pnl_usd: float | None = None,
        partial: bool = False,
        mfe_usd: float | None = None,
        mae_usd: float | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> ProspectiveTraceRecord:
        """Record partial or final closure of `position_id` and compute reconciled net outcome."""
        pos_id = _require_non_empty(position_id, "position_id")
        cl_deal_id = _require_non_empty(close_deal_id, "close_deal_id")
        cl_reason = _require_non_empty(close_reason, "close_reason")
        if float(close_price) <= 0.0 or float(closed_volume) <= 0.0:
            raise TraceError("close_price and closed_volume must be strictly positive")

        cl_ts = close_timestamp_utc or _utc_now_iso()
        cl_dt = _parse_utc(cl_ts, field_name="close_timestamp_utc")

        with self._lock:
            self._begin()
            try:
                rec = self._require_by_field("position_id", pos_id)
                self._ensure_not_terminal(rec)
                if not rec.decision_id or not rec.order_id or not rec.entry_deal_id:
                    raise TraceIntegrityError(f"Incomplete opening chain on {rec.decision_id!r}")
                if self._deal_exists(cl_deal_id):
                    raise TraceIntegrityError(f"Duplicate close_deal_id {cl_deal_id!r}")

                open_ref_ts = rec.position_opened_utc or rec.entry_deal_timestamp_utc
                open_dt = _parse_utc(open_ref_ts, field_name="position_opened_utc")
                if cl_dt < open_dt:
                    raise TraceCausalityError(
                        f"close_timestamp_utc ({cl_dt.isoformat()}) precedes position_opened_utc ({open_dt.isoformat()})"
                    )

                eff_close_ord = str(close_order_id or rec.order_id).strip()
                out_leg = TraceDealLeg(
                    deal_id=cl_deal_id,
                    order_id=eff_close_ord,
                    position_id=pos_id,
                    entry_type="OUT",
                    volume=float(closed_volume),
                    price=float(close_price),
                    deal_timestamp_utc=cl_dt.isoformat(),
                    profit_usd=float(gross_pnl_usd),
                    commission_usd=float(commission_usd),
                    swap_usd=float(swap_usd),
                    fee_usd=float(fee_usd),
                    reason=cl_reason,
                    metadata=dict(metadata or {}),
                )
                self._insert_deal(rec.decision_id, out_leg)
                deals = (*rec.deals, out_leg)

                exit_legs = [d for d in deals if d.entry_type in {"OUT", "OUT_BY"}]
                total_closed_vol = sum(d.volume for d in exit_legs)
                entry_vol = rec.entry_fill_volume or rec.volume_lots
                if entry_vol > 0 and total_closed_vol > entry_vol + 1e-9:
                    raise TraceIntegrityError(
                        f"Closed volume ({total_closed_vol:.6f}) exceeds entry volume ({entry_vol:.6f}) on {rec.decision_id!r}"
                    )

                is_final = (not partial) and (entry_vol <= 0 or total_closed_vol + 1e-9 >= entry_vol)
                if not is_final:
                    updated = self._replace_record(
                        rec,
                        deals=deals,
                        status=TraceStatus.PARTIALLY_CLOSED,
                    )
                    self._update_trace(updated)
                    self._commit()
                    return updated

                agg_gross = sum(d.profit_usd for d in deals)
                agg_comm = sum(d.commission_usd for d in deals)
                agg_swap = sum(d.swap_usd for d in deals)
                agg_fee = sum(d.fee_usd for d in deals)
                net_pnl = float(agg_gross + agg_comm + agg_swap + agg_fee)

                if expected_net_pnl_usd is not None and abs(net_pnl - float(expected_net_pnl_usd)) > 1e-4:
                    raise TraceIntegrityError(
                        f"Net PnL reconciliation mismatch on {rec.decision_id!r}: "
                        f"computed={net_pnl:.6f} vs expected={float(expected_net_pnl_usd):.6f}"
                    )

                pnl_r = (net_pnl / rec.risk_usd) if rec.risk_usd > 0.0 else None
                holding_sec = max(0.0, (cl_dt - open_dt).total_seconds())
                quarantine: list[str] = []
                if rec.risk_usd <= 0.0 or pnl_r is None:
                    quarantine.append("missing_risk_usd")
                if cl_reason in _QUARANTINED_CLOSE_REASONS:
                    quarantine.append(f"quarantined_close_reason:{cl_reason}")
                if not rec.regime:
                    quarantine.append("missing_regime")

                outcome = NetOutcome(
                    close_order_id=eff_close_ord,
                    close_deal_id=cl_deal_id,
                    close_price=float(close_price),
                    closed_volume=float(total_closed_vol),
                    close_reason=cl_reason,
                    close_timestamp_utc=cl_dt.isoformat(),
                    gross_pnl_usd=float(agg_gross),
                    commission_usd=float(agg_comm),
                    swap_usd=float(agg_swap),
                    fee_usd=float(agg_fee),
                    net_pnl_usd=net_pnl,
                    won=bool(net_pnl > 0.0),
                    pnl_r=pnl_r,
                    holding_seconds=holding_sec,
                    learning_eligible=(len(quarantine) == 0),
                    quarantine_reasons=tuple(quarantine),
                    mfe_usd=float(mfe_usd) if mfe_usd is not None else None,
                    mae_usd=float(mae_usd) if mae_usd is not None else None,
                )
                updated = self._replace_record(
                    rec,
                    deals=deals,
                    outcome=outcome,
                    status=TraceStatus.OUTCOME_FINALIZED,
                )
                self._update_trace(updated)
                self._commit()
                return updated
            except Exception:
                self._rollback()
                raise

    # ------------------------------------------------------------------
    # Lookup, Audit & Clean Export
    # ------------------------------------------------------------------

    def get_by_decision_id(self, decision_id: str) -> ProspectiveTraceRecord | None:
        with self._lock:
            return self._fetch_raw_by_decision(decision_id)

    def get_by_order_id(self, order_id: str) -> ProspectiveTraceRecord | None:
        with self._lock:
            rec = self._fetch_by_column("order_id", order_id)
            if rec is not None:
                return rec
            row = self._conn.execute(
                "SELECT decision_id FROM prospective_trace_deals WHERE order_id = ?",
                (str(order_id),),
            ).fetchone()
            return self._fetch_raw_by_decision(str(row["decision_id"])) if row is not None else None

    def get_by_position_id(self, position_id: str) -> ProspectiveTraceRecord | None:
        with self._lock:
            return self._fetch_by_column("position_id", position_id)

    def get_by_deal_id(self, deal_id: str) -> ProspectiveTraceRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT decision_id FROM prospective_trace_deals WHERE deal_id = ?",
                (str(deal_id),),
            ).fetchone()
            if row is not None:
                return self._fetch_raw_by_decision(str(row["decision_id"]))
            return self._fetch_by_column("entry_deal_id", deal_id)

    def list_traces(
        self,
        *,
        account_id: str | None = None,
        mode: TraceMode | str | None = None,
        status: TraceStatus | str | None = None,
    ) -> list[ProspectiveTraceRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if account_id is not None:
            clauses.append("account_id = ?")
            params.append(account_id)
        if mode is not None:
            clauses.append("mode = ?")
            params.append(_coerce_mode(mode).value)
        if status is not None:
            st = status if isinstance(status, TraceStatus) else TraceStatus(str(status).upper())
            clauses.append("status = ?")
            params.append(st.value)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._lock:
            rows = self._conn.execute(
                f"SELECT payload_json FROM prospective_traces {where} ORDER BY decision_timestamp_utc ASC, decision_id ASC",
                params,
            ).fetchall()
            return [self._deserialize(r["payload_json"]) for r in rows]

    def verify_chain(self, decision_id: str) -> ChainVerificationResult:
        """Audit full link integrity, causality, and net PnL arithmetic for one trace."""
        rec = self.get_by_decision_id(decision_id)
        if rec is None:
            return ChainVerificationResult(
                decision_id=decision_id,
                valid=False,
                complete_trade_chain=False,
                learning_eligible=False,
                missing_links=("decision_id",),
                errors=(f"Trace {decision_id!r} not found",),
            )

        missing: list[str] = []
        errors: list[str] = []
        if not rec.approved:
            valid = rec.status == TraceStatus.DECISION_REJECTED and not rec.order_id and not rec.position_id
            if not valid:
                errors.append("Rejected decision has unexpected execution state")
            return ChainVerificationResult(
                decision_id=rec.decision_id,
                valid=valid,
                complete_trade_chain=False,
                learning_eligible=False,
                missing_links=(),
                errors=tuple(errors),
                chain_hash=rec.chain_hash,
            )

        for fname, val in (
            ("order_id", rec.order_id),
            ("entry_deal_id", rec.entry_deal_id),
            ("position_id", rec.position_id),
        ):
            if not val:
                missing.append(fname)
        in_deals = [d for d in rec.deals if d.entry_type == "IN"]
        out_deals = [d for d in rec.deals if d.entry_type in {"OUT", "OUT_BY"}]
        if rec.entry_deal_id and not in_deals:
            errors.append("entry_deal_id recorded without matching IN deal leg")
        if rec.position_id and any(d.position_id and d.position_id != rec.position_id for d in rec.deals):
            errors.append("Deal leg position_id diverges from trace position_id")
        if rec.outcome is None:
            missing.extend(["close_deal_id", "net_outcome"])
        else:
            if not out_deals:
                errors.append("Outcome finalized without OUT deal leg")
            expected_net = float(
                rec.outcome.gross_pnl_usd
                + rec.outcome.commission_usd
                + rec.outcome.swap_usd
                + rec.outcome.fee_usd
            )
            if abs(expected_net - rec.outcome.net_pnl_usd) > 1e-4:
                errors.append("Outcome net_pnl_usd arithmetic mismatch")
            if rec.mode == TraceMode.SHADOW and rec.order_sent:
                errors.append("SHADOW trace cannot mark order_sent=True")

        try:
            bar_dt = _parse_utc(rec.bar_timestamp_utc)
            dec_dt = _parse_utc(rec.decision_timestamp_utc)
            if dec_dt < bar_dt:
                errors.append("decision_timestamp_utc < bar_timestamp_utc")
            if rec.order_timestamp_utc and _parse_utc(rec.order_timestamp_utc) < dec_dt:
                errors.append("order_timestamp_utc < decision_timestamp_utc")
            if rec.entry_deal_timestamp_utc and rec.order_timestamp_utc:
                if _parse_utc(rec.entry_deal_timestamp_utc) < _parse_utc(rec.order_timestamp_utc):
                    errors.append("entry_deal_timestamp_utc < order_timestamp_utc")
            if rec.outcome is not None and rec.position_opened_utc:
                if _parse_utc(rec.outcome.close_timestamp_utc) < _parse_utc(rec.position_opened_utc):
                    errors.append("close_timestamp_utc < position_opened_utc")
        except TraceCausalityError as exc:
            errors.append(str(exc))

        expected_hash = self._compute_chain_hash(rec)
        if rec.chain_hash != expected_hash:
            errors.append("chain_hash mismatch")

        complete = len(missing) == 0 and rec.status == TraceStatus.OUTCOME_FINALIZED
        return ChainVerificationResult(
            decision_id=rec.decision_id,
            valid=(len(errors) == 0),
            complete_trade_chain=complete,
            learning_eligible=bool(complete and rec.outcome is not None and rec.outcome.learning_eligible and len(errors) == 0),
            missing_links=tuple(missing),
            errors=tuple(errors),
            chain_hash=rec.chain_hash,
        )

    def export_clean_learning_records(
        self,
        *,
        mode: TraceMode | str | None = None,
        min_exit_before_utc: str | None = None,
    ) -> list[dict[str, Any]]:
        """Export only verified, complete, non-quarantined finalized traces for RAG/ML."""
        cutoff_dt = (
            _parse_utc(min_exit_before_utc, field_name="min_exit_before_utc")
            if min_exit_before_utc
            else None
        )
        traces = self.list_traces(mode=mode, status=TraceStatus.OUTCOME_FINALIZED)
        out: list[dict[str, Any]] = []
        for rec in traces:
            ver = self.verify_chain(rec.decision_id)
            if not (ver.valid and ver.complete_trade_chain and ver.learning_eligible):
                continue
            assert rec.outcome is not None
            if cutoff_dt is not None and _parse_utc(rec.outcome.close_timestamp_utc) > cutoff_dt:
                continue
            out.append(
                {
                    "decision_id": rec.decision_id,
                    "order_id": rec.order_id,
                    "entry_deal_id": rec.entry_deal_id,
                    "close_deal_id": rec.outcome.close_deal_id,
                    "position_id": rec.position_id,
                    "account_id": rec.account_id,
                    "mode": rec.mode.value,
                    "symbol": rec.symbol,
                    "asset_family": rec.asset_family,
                    "engine": rec.engine,
                    "direction": rec.direction,
                    "regime": rec.regime,
                    "session": rec.session,
                    "entry_ts": rec.entry_deal_timestamp_utc,
                    "exit_ts": rec.outcome.close_timestamp_utc,
                    "risk_usd": rec.risk_usd,
                    "net_pnl_usd": rec.outcome.net_pnl_usd,
                    "pnl_r": rec.outcome.pnl_r,
                    "won": rec.outcome.won,
                    "close_reason": rec.outcome.close_reason,
                    "features_hash": rec.features_hash,
                    "chain_hash": rec.chain_hash,
                }
            )
        return out

    # ------------------------------------------------------------------
    # Internal SQLite & Serialization Helpers
    # ------------------------------------------------------------------

    def _ensure_columns(self) -> None:
        """Add new telemetry columns to legacy SQLite databases without losing existing rows."""
        existing = {
            row[1]
            for row in self._conn.execute("PRAGMA table_info(prospective_traces)").fetchall()
        }
        migrations = (
            ("score", "REAL"),
            ("slippage", "REAL"),
            ("execution_mode", "TEXT"),
            ("mfe_usd", "REAL"),
            ("mae_usd", "REAL"),
        )
        for col, col_type in migrations:
            if col not in existing:
                self._conn.execute(f"ALTER TABLE prospective_traces ADD COLUMN {col} {col_type}")

    def _begin(self) -> None:
        self._conn.execute("BEGIN IMMEDIATE")

    def _commit(self) -> None:
        self._conn.execute("COMMIT")

    def _rollback(self) -> None:
        if self._conn.in_transaction:
            self._conn.execute("ROLLBACK")

    def _fetch_raw_by_decision(self, decision_id: str) -> ProspectiveTraceRecord | None:
        row = self._conn.execute(
            "SELECT payload_json FROM prospective_traces WHERE decision_id = ?",
            (str(decision_id),),
        ).fetchone()
        return self._deserialize(row["payload_json"]) if row is not None else None

    def _fetch_by_column(self, col: str, val: str) -> ProspectiveTraceRecord | None:
        if col not in {"order_id", "entry_deal_id", "position_id"}:
            raise TraceError(f"Unsupported lookup column {col!r}")
        row = self._conn.execute(
            f"SELECT payload_json FROM prospective_traces WHERE {col} = ?",
            (str(val),),
        ).fetchone()
        return self._deserialize(row["payload_json"]) if row is not None else None

    def _require_trace(self, decision_id: str) -> ProspectiveTraceRecord:
        rec = self._fetch_raw_by_decision(decision_id)
        if rec is None:
            raise TraceNotFoundError(f"Trace not found for decision_id={decision_id!r}")
        return rec

    def _require_by_field(self, col: str, val: str) -> ProspectiveTraceRecord:
        rec = self._fetch_by_column(col, val)
        if rec is None:
            raise TraceNotFoundError(f"Trace not found for {col}={val!r}")
        return rec

    def _resolve_single_trace(
        self,
        *,
        decision_id: str | None = None,
        order_id: str | None = None,
        deal_id: str | None = None,
    ) -> ProspectiveTraceRecord:
        if decision_id:
            return self._require_trace(decision_id)
        if order_id:
            return self._require_by_field("order_id", order_id)
        if deal_id:
            rec = self.get_by_deal_id(deal_id)
            if rec is None:
                raise TraceNotFoundError(f"Trace not found for deal_id={deal_id!r}")
            return rec
        raise TraceError("One of decision_id, order_id, or deal_id must be provided")

    def _ensure_not_terminal(self, rec: ProspectiveTraceRecord) -> None:
        if rec.status in _TERMINAL_STATUSES:
            raise TraceIntegrityError(
                f"Trace {rec.decision_id!r} is in terminal status {rec.status.value}"
            )

    def _ensure_unique_field(self, col: str, val: str, owner_decision_id: str) -> None:
        existing = self._fetch_by_column(col, val)
        if existing is not None and existing.decision_id != owner_decision_id:
            raise TraceIntegrityError(
                f"{col} {val!r} is already bound to decision_id {existing.decision_id!r}"
            )

    def _deal_exists(self, deal_id: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM prospective_trace_deals WHERE deal_id = ?",
            (str(deal_id),),
        ).fetchone()
        return row is not None

    def _insert_deal(self, decision_id: str, leg: TraceDealLeg) -> None:
        self._conn.execute(
            """
            INSERT INTO prospective_trace_deals (
                deal_id, decision_id, order_id, position_id, entry_type, deal_timestamp_utc, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                leg.deal_id,
                decision_id,
                leg.order_id,
                leg.position_id,
                leg.entry_type,
                leg.deal_timestamp_utc,
                json.dumps(asdict(leg), ensure_ascii=False),
            ),
        )

    def _insert_trace(self, rec: ProspectiveTraceRecord) -> None:
        self._conn.execute(
            """
            INSERT INTO prospective_traces (
                decision_id, account_id, mode, symbol, status, approved,
                order_id, entry_deal_id, position_id, close_deal_id,
                bar_timestamp_utc, decision_timestamp_utc, close_timestamp_utc,
                net_pnl_usd, pnl_r, learning_eligible,
                score, slippage, execution_mode, mfe_usd, mae_usd,
                chain_hash, payload_json, updated_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            self._row_params(rec),
        )

    def _update_trace(self, rec: ProspectiveTraceRecord) -> None:
        self._conn.execute(
            """
            UPDATE prospective_traces SET
                status = ?,
                order_id = ?,
                entry_deal_id = ?,
                position_id = ?,
                close_deal_id = ?,
                close_timestamp_utc = ?,
                net_pnl_usd = ?,
                pnl_r = ?,
                learning_eligible = ?,
                score = ?,
                slippage = ?,
                execution_mode = ?,
                mfe_usd = ?,
                mae_usd = ?,
                chain_hash = ?,
                payload_json = ?,
                updated_at_utc = ?
            WHERE decision_id = ?
            """,
            (
                rec.status.value,
                rec.order_id or None,
                rec.entry_deal_id or None,
                rec.position_id or None,
                rec.outcome.close_deal_id if rec.outcome else None,
                rec.outcome.close_timestamp_utc if rec.outcome else None,
                rec.outcome.net_pnl_usd if rec.outcome else None,
                rec.outcome.pnl_r if rec.outcome else None,
                1 if (rec.outcome and rec.outcome.learning_eligible) else 0,
                rec.score,
                rec.slippage,
                rec.execution_mode,
                rec.outcome.mfe_usd if rec.outcome else None,
                rec.outcome.mae_usd if rec.outcome else None,
                rec.chain_hash,
                json.dumps(rec.to_dict(), ensure_ascii=False),
                _utc_now_iso(),
                rec.decision_id,
            ),
        )

    def _row_params(self, rec: ProspectiveTraceRecord) -> tuple[Any, ...]:
        return (
            rec.decision_id,
            rec.account_id,
            rec.mode.value,
            rec.symbol,
            rec.status.value,
            1 if rec.approved else 0,
            rec.order_id or None,
            rec.entry_deal_id or None,
            rec.position_id or None,
            rec.outcome.close_deal_id if rec.outcome else None,
            rec.bar_timestamp_utc,
            rec.decision_timestamp_utc,
            rec.outcome.close_timestamp_utc if rec.outcome else None,
            rec.outcome.net_pnl_usd if rec.outcome else None,
            rec.outcome.pnl_r if rec.outcome else None,
            1 if (rec.outcome and rec.outcome.learning_eligible) else 0,
            rec.score,
            rec.slippage,
            rec.execution_mode,
            rec.outcome.mfe_usd if rec.outcome else None,
            rec.outcome.mae_usd if rec.outcome else None,
            rec.chain_hash,
            json.dumps(rec.to_dict(), ensure_ascii=False),
            _utc_now_iso(),
        )

    @staticmethod
    def _compute_chain_hash(rec: ProspectiveTraceRecord) -> str:
        raw = rec.to_dict()
        raw.pop("chain_hash", None)
        return _sha256_json(raw)

    def _with_chain_hash(self, rec: ProspectiveTraceRecord) -> ProspectiveTraceRecord:
        h = self._compute_chain_hash(rec)
        return ProspectiveTraceRecord(**{**rec.__dict__, "chain_hash": h})

    def _replace_record(self, rec: ProspectiveTraceRecord, **changes: Any) -> ProspectiveTraceRecord:
        data = dict(rec.__dict__)
        data.update(changes)
        data["chain_hash"] = ""
        return self._with_chain_hash(ProspectiveTraceRecord(**data))

    @staticmethod
    def _deserialize(payload_json: str) -> ProspectiveTraceRecord:
        raw = json.loads(payload_json)
        deals = tuple(TraceDealLeg(**d) for d in raw.get("deals", []))
        out_raw = raw.get("outcome")
        if out_raw is not None:
            out_raw = dict(out_raw)
            out_raw["quarantine_reasons"] = tuple(out_raw.get("quarantine_reasons", ()))
            outcome = NetOutcome(**out_raw)
        else:
            outcome = None
        return ProspectiveTraceRecord(
            decision_id=raw["decision_id"],
            account_id=raw["account_id"],
            mode=TraceMode(raw["mode"]),
            symbol=raw["symbol"],
            engine=raw["engine"],
            direction=raw["direction"],
            approved=bool(raw["approved"]),
            status=TraceStatus(raw["status"]),
            bar_timestamp_utc=raw["bar_timestamp_utc"],
            decision_timestamp_utc=raw["decision_timestamp_utc"],
            regime=raw.get("regime", ""),
            session=raw.get("session", ""),
            asset_family=raw.get("asset_family", ""),
            rejection_reason=raw.get("rejection_reason", ""),
            entry_price_ref=float(raw.get("entry_price_ref", 0.0)),
            stop_loss_price=float(raw.get("stop_loss_price", 0.0)),
            take_profit_price=float(raw.get("take_profit_price", 0.0)),
            volume_lots=float(raw.get("volume_lots", 0.0)),
            risk_usd=float(raw.get("risk_usd", 0.0)),
            order_id=raw.get("order_id", ""),
            order_sent=bool(raw.get("order_sent", False)),
            order_timestamp_utc=raw.get("order_timestamp_utc", ""),
            entry_deal_id=raw.get("entry_deal_id", ""),
            entry_fill_price=float(raw.get("entry_fill_price", 0.0)),
            entry_fill_volume=float(raw.get("entry_fill_volume", 0.0)),
            entry_deal_timestamp_utc=raw.get("entry_deal_timestamp_utc", ""),
            position_id=raw.get("position_id", ""),
            position_opened_utc=raw.get("position_opened_utc", ""),
            deals=deals,
            outcome=outcome,
            rag_observed_only=raw.get("rag_observed_only", {}),
            ml_observed_only=raw.get("ml_observed_only", {}),
            features_hash=raw.get("features_hash", ""),
            features_values=tuple(float(x) for x in raw["features_values"]) if raw.get("features_values") is not None else None,
            score=raw.get("score"),
            slippage=raw.get("slippage"),
            execution_mode=raw.get("execution_mode"),
            metadata=raw.get("metadata", {}),
            chain_hash=raw.get("chain_hash", ""),
        )
