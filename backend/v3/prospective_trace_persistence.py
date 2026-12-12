"""Mixins de persistencia SQLite del trace prospectivo."""
from __future__ import annotations

from dataclasses import asdict
import json
from typing import Any

from backend.v3.prospective_trace_models import (
    NetOutcome,
    ProspectiveTraceRecord,
    TraceDealLeg,
    TraceError,
    TraceIntegrityError,
    TraceMode,
    TraceNotFoundError,
    TraceStatus,
    _sha256_json,
    _TERMINAL_STATUSES,
    _utc_now_iso,
)


class TracePersistenceMixin:
    """Helpers internos de SQLite y serialización."""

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
