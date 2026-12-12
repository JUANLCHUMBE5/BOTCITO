"""API pública del store de trazabilidad prospectiva (Shadow/Demo)."""
from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any, Mapping, Sequence
import uuid

from backend.v3.prospective_trace_analytics import TraceAnalyticsMixin
from backend.v3.prospective_trace_models import (
    ChainVerificationResult,
    NetOutcome,
    ProspectiveTraceRecord,
    TraceCausalityError,
    TraceDealLeg,
    TraceError,
    TraceIntegrityError,
    TraceMode,
    TraceStatus,
    _coerce_mode,
    _parse_utc,
    _QUARANTINED_CLOSE_REASONS,
    _require_non_empty,
    _sha256_json,
    _utc_now_iso,
)
from backend.v3.prospective_trace_persistence import TracePersistenceMixin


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


class ProspectiveTraceStore(TraceAnalyticsMixin, TracePersistenceMixin):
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
