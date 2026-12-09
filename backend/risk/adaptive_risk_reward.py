"""Adaptive Risk/Reward Engine for BOTXRP V3.1 (experimental, causal, no artificial SL shrinking)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RiskRewardRequest:
    symbol: str
    strategy: str
    direction: str  # "LONG" | "SHORT"
    entry_price: float
    structural_sl_price: float
    structural_tp_price: float
    regime: str = "TREND_MODERATE"
    mtf_alignment_score: float = 0.7
    trend_strength_adx: float = 25.0
    min_rr: float = 2.0
    habitual_rr: float = 3.0
    extended_rr: float = 4.0
    runner_enabled: bool = True


@dataclass(frozen=True)
class RiskRewardDecision:
    allowed: bool
    symbol: str
    strategy: str
    planned_rr: float
    target_rr: float
    structural_sl_price: float
    target_tp_price: float
    sl_distance: float
    available_room_r: float
    runner_eligible: bool
    rejection_reason: str = ""


class AdaptiveRiskRewardEngine:
    """Enforces minimum 1:2 RR, targets 1:3 habitually and 1:4 in strong aligned trends without shrinking SL."""

    def evaluate(self, req: RiskRewardRequest) -> RiskRewardDecision:
        sl_dist = abs(req.entry_price - req.structural_sl_price)
        if req.entry_price <= 0 or sl_dist <= 0:
            return RiskRewardDecision(
                allowed=False,
                symbol=req.symbol,
                strategy=req.strategy,
                planned_rr=0.0,
                target_rr=0.0,
                structural_sl_price=req.structural_sl_price,
                target_tp_price=req.structural_tp_price,
                sl_distance=0.0,
                available_room_r=0.0,
                runner_eligible=False,
                rejection_reason="invalid_entry_or_structural_sl",
            )

        side = req.direction.upper()
        if side == "LONG" and req.structural_sl_price >= req.entry_price:
            return RiskRewardDecision(
                allowed=False,
                symbol=req.symbol,
                strategy=req.strategy,
                planned_rr=0.0,
                target_rr=0.0,
                structural_sl_price=req.structural_sl_price,
                target_tp_price=req.structural_tp_price,
                sl_distance=sl_dist,
                available_room_r=0.0,
                runner_eligible=False,
                rejection_reason="invalid_long_sl_above_entry",
            )
        if side == "SHORT" and req.structural_sl_price <= req.entry_price:
            return RiskRewardDecision(
                allowed=False,
                symbol=req.symbol,
                strategy=req.strategy,
                planned_rr=0.0,
                target_rr=0.0,
                structural_sl_price=req.structural_sl_price,
                target_tp_price=req.structural_tp_price,
                sl_distance=sl_dist,
                available_room_r=0.0,
                runner_eligible=False,
                rejection_reason="invalid_short_sl_below_entry",
            )

        tp_room = (
            (req.structural_tp_price - req.entry_price)
            if side == "LONG"
            else (req.entry_price - req.structural_tp_price)
        )
        available_room_r = tp_room / sl_dist if tp_room > 0 else 0.0

        if available_room_r + 1e-9 < req.min_rr:
            return RiskRewardDecision(
                allowed=False,
                symbol=req.symbol,
                strategy=req.strategy,
                planned_rr=round(available_room_r, 3),
                target_rr=0.0,
                structural_sl_price=req.structural_sl_price,
                target_tp_price=req.structural_tp_price,
                sl_distance=sl_dist,
                available_room_r=round(available_room_r, 3),
                runner_eligible=False,
                rejection_reason="insufficient_structural_rr_below_min",
            )

        strong_trend = (
            req.regime in {"TREND_STRONG", "STRONG_TREND_BULLISH", "STRONG_TREND_BEARISH"}
            and req.mtf_alignment_score >= 0.75
            and req.trend_strength_adx >= 25.0
        )
        if strong_trend and available_room_r >= req.extended_rr:
            target_rr = req.extended_rr
        elif available_room_r >= req.habitual_rr:
            target_rr = req.habitual_rr
        else:
            target_rr = round(min(req.habitual_rr, max(req.min_rr, available_room_r)), 3)

        target_tp = (
            req.entry_price + sl_dist * target_rr
            if side == "LONG"
            else req.entry_price - sl_dist * target_rr
        )
        runner_eligible = bool(req.runner_enabled and strong_trend and available_room_r >= req.extended_rr)

        return RiskRewardDecision(
            allowed=True,
            symbol=req.symbol,
            strategy=req.strategy,
            planned_rr=round(available_room_r, 3),
            target_rr=round(target_rr, 3),
            structural_sl_price=req.structural_sl_price,
            target_tp_price=round(target_tp, 6),
            sl_distance=round(sl_dist, 6),
            available_room_r=round(available_room_r, 3),
            runner_eligible=runner_eligible,
        )
