"""Motor de inteligencia de oportunidades v3."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any
import uuid


@dataclass
class OpportunityRecord:
    opportunity_id: str
    timestamp: str
    symbol: str
    timeframe: str
    engine_id: str
    direction: str  # LONG | SHORT
    entry_price: float
    stop_loss: float
    take_profit: float
    status: str = "DETECTED"  # DETECTED | ACCEPTED | REJECTED
    decision_latency_ms: float = 0.0
    reason: str = ""
    mfe_r: float = 0.0
    mae_r: float = 0.0
    counterfactual_hit: str = "OPEN"  # OPEN | TP | SL | EXPIRED
    counterfactual_outcome_r: float | None = None
    bars_tracked: int = 0


class OpportunityIntelligenceEngine:
    """Tracks detected, accepted, and rejected opportunities with MFE/MAE & counterfactuals."""

    def __init__(self, *, max_tracking_bars: int = 48) -> None:
        self.max_tracking_bars = max_tracking_bars
        self._records: dict[str, OpportunityRecord] = {}

    def record_detected(
        self,
        *,
        timestamp: str,
        symbol: str,
        timeframe: str,
        engine_id: str,
        direction: str,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
        opportunity_id: str | None = None,
    ) -> OpportunityRecord:
        opp_id = opportunity_id or str(uuid.uuid4())
        rec = OpportunityRecord(
            opportunity_id=opp_id,
            timestamp=timestamp,
            symbol=symbol,
            timeframe=timeframe,
            engine_id=engine_id,
            direction=direction.upper(),
            entry_price=float(entry_price),
            stop_loss=float(stop_loss),
            take_profit=float(take_profit),
        )
        self._records[opp_id] = rec
        return rec

    def mark_accepted(self, opportunity_id: str, latency_ms: float, reason: str = "accepted") -> OpportunityRecord:
        rec = self._records[opportunity_id]
        rec.status = "ACCEPTED"
        rec.decision_latency_ms = float(latency_ms)
        rec.reason = reason
        return rec

    def mark_rejected(self, opportunity_id: str, latency_ms: float, reason: str) -> OpportunityRecord:
        rec = self._records[opportunity_id]
        rec.status = "REJECTED"
        rec.decision_latency_ms = float(latency_ms)
        rec.reason = reason
        return rec

    def update_excursions(
        self,
        opportunity_id: str,
        high: float,
        low: float,
        close: float,
    ) -> OpportunityRecord:
        """Update MFE/MAE in R-multiples and resolve counterfactual TP/SL outcome."""
        rec = self._records[opportunity_id]
        if rec.counterfactual_hit in {"TP", "SL", "EXPIRED"}:
            return rec

        risk = abs(rec.entry_price - rec.stop_loss)
        if risk <= 1e-9:
            return rec

        rec.bars_tracked += 1
        if rec.direction == "LONG":
            fav_r = (float(high) - rec.entry_price) / risk
            adv_r = (rec.entry_price - float(low)) / risk
            hit_sl = float(low) <= rec.stop_loss
            hit_tp = float(high) >= rec.take_profit
            tp_r = (rec.take_profit - rec.entry_price) / risk
            close_r = (float(close) - rec.entry_price) / risk
        else:
            fav_r = (rec.entry_price - float(low)) / risk
            adv_r = (float(high) - rec.entry_price) / risk
            hit_sl = float(high) >= rec.stop_loss
            hit_tp = float(low) <= rec.take_profit
            tp_r = (rec.entry_price - rec.take_profit) / risk
            close_r = (rec.entry_price - float(close)) / risk

        rec.mfe_r = round(max(rec.mfe_r, fav_r), 4)
        rec.mae_r = round(max(rec.mae_r, adv_r), 4)

        # Conservative tie-break: if both hit in same bar, SL wins.
        if hit_sl:
            rec.counterfactual_hit = "SL"
            rec.counterfactual_outcome_r = -1.0
        elif hit_tp:
            rec.counterfactual_hit = "TP"
            rec.counterfactual_outcome_r = round(tp_r, 4)
        elif rec.bars_tracked >= self.max_tracking_bars:
            rec.counterfactual_hit = "EXPIRED"
            rec.counterfactual_outcome_r = round(close_r, 4)

        return rec

    def get(self, opportunity_id: str) -> OpportunityRecord | None:
        return self._records.get(opportunity_id)

    def summary(self) -> dict[str, Any]:
        records = list(self._records.values())
        total = len(records)
        accepted = [r for r in records if r.status == "ACCEPTED"]
        rejected = [r for r in records if r.status == "REJECTED"]
        resolved_rej = [r for r in rejected if r.counterfactual_outcome_r is not None]
        resolved_acc = [r for r in accepted if r.counterfactual_outcome_r is not None]
        return {
            "total_detected": total,
            "accepted_count": len(accepted),
            "rejected_count": len(rejected),
            "acceptance_rate": round(len(accepted) / total, 4) if total else 0.0,
            "avg_latency_ms": round(
                sum(r.decision_latency_ms for r in records) / total, 3
            ) if total else 0.0,
            "accepted_avg_mfe_r": round(
                sum(r.mfe_r for r in accepted) / len(accepted), 4
            ) if accepted else 0.0,
            "rejected_counterfactual_expectancy_r": round(
                sum(r.counterfactual_outcome_r or 0.0 for r in resolved_rej) / len(resolved_rej), 4
            ) if resolved_rej else 0.0,
            "accepted_expectancy_r": round(
                sum(r.counterfactual_outcome_r or 0.0 for r in resolved_acc) / len(resolved_acc), 4
            ) if resolved_acc else 0.0,
            "records": [asdict(r) for r in records],
        }


# ============================================================================
# 5. ADAPTIVE POSITION MANAGER
# ============================================================================

