"""Mixins de análisis del trace prospectivo: verificación de cadena y exportación."""
from __future__ import annotations

from typing import Any

from backend.v3.prospective_trace_models import (
    ChainVerificationResult,
    ProspectiveTraceRecord,
    TraceCausalityError,
    TraceMode,
    TraceStatus,
    _parse_utc,
)


class TraceAnalyticsMixin:
    """Verificación de integridad causal y exportación para aprendizaje."""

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