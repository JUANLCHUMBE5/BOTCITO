"""Adaptive Position Scaling Engine (x2, x3, x4, x5) for BOTXRP V3.1 (strictly risk-bounded)."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR

from backend.risk.adaptive_capital import AdaptiveCapitalConfig, AdaptiveCapitalManager, CapitalState, SymbolSpec
from backend.risk.symbol_adaptive_sizing import AdaptiveSizingRequest, SymbolAdaptiveSizingEngine


def _to_dec(value: float | int | Decimal) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _align_up_step(value: Decimal, step: Decimal) -> Decimal:
    if step <= Decimal("0"):
        return value
    if value <= Decimal("0"):
        return Decimal("0")
    return (value / step).to_integral_value(rounding=ROUND_CEILING) * step


def _align_down_step(value: Decimal, step: Decimal) -> Decimal:
    if step <= Decimal("0"):
        return value
    if value <= Decimal("0"):
        return Decimal("0")
    return (value / step).to_integral_value(rounding=ROUND_FLOOR) * step

BASE_LOT_CANDIDATES: dict[str, tuple[float, ...]] = {
    "USTECm": (0.02, 0.04, 0.06, 0.08, 0.10),
    "US30m": (0.02, 0.04, 0.06, 0.08, 0.10),
    "US500m": (0.05, 0.10, 0.15, 0.20, 0.25),
    "XAUUSDm": (0.02, 0.04, 0.06, 0.08, 0.10),
    "EURUSDm": (0.02, 0.04, 0.06, 0.08, 0.10),
    "EURJPYm": (0.02, 0.04, 0.06, 0.08, 0.10),
    "BTCUSDTm": (0.02, 0.04, 0.06, 0.08, 0.10),
}


@dataclass(frozen=True)
class PositionScalingRequest:
    symbol: str
    equity_usd: float
    available_margin_usd: float
    authorized_risk_pct: float  # e.g. 0.01 or 0.02
    entry_price: float
    stop_loss_price: float
    take_profit_price: float
    spec: SymbolSpec
    # Statistically calibrated quality inputs (never uncalibrated raw confidence scores)
    mtf_alignment_score: float = 0.5  # 0..1
    trend_adx: float = 20.0
    structure_quality: float = 0.5  # BOS/CHoCH/FVG/OB confluence 0..1
    pattern_oos_expectancy_r: float = 0.0  # >0 only when OOS validated
    spread_ratio: float = 1.0  # current_spread / median_spread
    atr_ratio: float = 1.0
    accumulated_exposure_r: float = 0.0
    max_portfolio_exposure_r: float = 3.0
    correlation_factor: float = 1.0
    margin_per_min_lot_usd: float = 0.0
    rag_advisory_score: float = 0.5  # advisory only, zero order authority
    ml_advisory_prob: float = 0.5  # advisory only, zero order authority
    min_multiplier: int = 1  # piso de multiplicador aplicado (2 = nunca bajar a x1)


@dataclass(frozen=True)
class PositionScalingDecision:
    symbol: str
    allowed: bool
    requested_multiplier: int  # 1, 2, 3, or 4 from calibrated signal quality
    applied_multiplier: int  # 0 if rejected, or downgraded to fit risk/margin/broker
    lots: float
    base_lot: float
    effective_risk_usd: float
    effective_risk_pct: float
    margin_required_usd: float
    calibrated_quality_score: float
    rejection_reason: str = ""


class AdaptivePositionScalingEngine:
    """Evaluates x1/x2/x3/x4 lot multipliers bounded strictly by min(risk, margin, exposure, correlation, broker)."""

    def __init__(self) -> None:
        self._sizing = SymbolAdaptiveSizingEngine()
        self._acm = AdaptiveCapitalManager(AdaptiveCapitalConfig(enforce_recovery_risk_cap=True))

    @staticmethod
    def calibrated_multiplier(req: PositionScalingRequest) -> tuple[int, float]:
        """Compute calibrated quality score and candidate multiplier (2..5); never rewards uncalibrated setups."""
        if req.pattern_oos_expectancy_r <= 0.0 or req.spread_ratio > 1.8:
            return 2, 0.35

        score = (
            0.35 * max(0.0, min(1.0, req.mtf_alignment_score))
            + 0.25 * max(0.0, min(1.0, (req.trend_adx - 15.0) / 20.0))
            + 0.25 * max(0.0, min(1.0, req.structure_quality))
            + 0.15 * max(0.0, min(1.0, req.pattern_oos_expectancy_r / 0.40))
        )
        if score >= 0.88 and req.pattern_oos_expectancy_r >= 0.25 and req.spread_ratio <= 1.3:
            return 5, round(score, 4)
        if score >= 0.78 and req.pattern_oos_expectancy_r >= 0.18:
            return 4, round(score, 4)
        if score >= 0.65 and req.pattern_oos_expectancy_r >= 0.10:
            return 3, round(score, 4)
        return 2, round(score, 4)

    def evaluate(
        self,
        req: PositionScalingRequest,
        *,
        jpy_usd_rate: float = 0.0,
    ) -> PositionScalingDecision:
        if req.spread_ratio > 1.8:
            return PositionScalingDecision(
                symbol=req.symbol,
                allowed=False,
                requested_multiplier=0,
                applied_multiplier=0,
                lots=0.0,
                base_lot=float(req.spec.volume_min),
                effective_risk_usd=0.0,
                effective_risk_pct=0.0,
                margin_required_usd=0.0,
                calibrated_quality_score=0.0,
                rejection_reason="spread_exceeds_safe_threshold",
            )
        req_mult, q_score = self.calibrated_multiplier(req)
        # First compute maximum risk-compliant lot size via SymbolAdaptiveSizingEngine
        base_res = self._sizing.evaluate(
            AdaptiveSizingRequest(
                symbol=req.symbol,
                equity_usd=req.equity_usd,
                available_margin_usd=req.available_margin_usd,
                authorized_risk_pct=req.authorized_risk_pct,
                entry_price=req.entry_price,
                stop_loss_price=req.stop_loss_price,
                take_profit_price=req.take_profit_price,
                spec=req.spec,
                atr_ratio=req.atr_ratio,
                accumulated_exposure_r=req.accumulated_exposure_r,
                max_portfolio_exposure_r=req.max_portfolio_exposure_r,
                correlation_factor=req.correlation_factor,
                margin_per_min_lot_usd=req.margin_per_min_lot_usd,
            ),
            jpy_usd_rate=jpy_usd_rate,
        )
        spec_min = _to_dec(req.spec.volume_min)
        spec_max = _to_dec(req.spec.volume_max)
        step = _to_dec(req.spec.volume_step)
        if step <= Decimal("0"):
            step = Decimal("0.0001")

        cand_tuple = BASE_LOT_CANDIDATES.get(req.symbol)
        cand_floor = _to_dec(cand_tuple[0]) if cand_tuple else max(spec_min, Decimal("0.02"))
        cand_cap = _to_dec(cand_tuple[-1]) if cand_tuple else spec_max

        effective_min_lot = _align_up_step(max(spec_min, cand_floor), step)
        effective_max_lot = _align_down_step(min(spec_max, cand_cap), step)
        base_lot = effective_min_lot

        if not base_res.allowed:
            return PositionScalingDecision(
                symbol=req.symbol,
                allowed=False,
                requested_multiplier=req_mult,
                applied_multiplier=0,
                lots=0.0,
                base_lot=float(base_lot),
                effective_risk_usd=base_res.effective_risk_usd,
                effective_risk_pct=base_res.effective_risk_pct,
                margin_required_usd=base_res.margin_required_usd,
                calibrated_quality_score=q_score,
                rejection_reason=base_res.rejection_reason,
            )

        # Apply AdaptiveCapitalManager recovery cap when operating in conservative <=2% risk mode
        raw_max_lots = _to_dec(base_res.lots)
        if req.authorized_risk_pct <= 0.02:
            acm_dec = self._acm.compute_position_size(
                CapitalState(equity=req.equity_usd),
                req.spec,
                req.entry_price,
                req.stop_loss_price,
            )
            if acm_dec.allowed:
                raw_max_lots = _to_dec(min(base_res.lots, acm_dec.lots))
        raw_max_lots = min(raw_max_lots, effective_max_lot)
        max_allowed_lots = _align_down_step(raw_max_lots, step)
        if effective_max_lot < effective_min_lot or max_allowed_lots < effective_min_lot:
            return PositionScalingDecision(
                symbol=req.symbol,
                allowed=False,
                requested_multiplier=req_mult,
                applied_multiplier=0,
                lots=0.0,
                base_lot=float(base_lot),
                effective_risk_usd=base_res.effective_risk_usd,
                effective_risk_pct=base_res.effective_risk_pct,
                margin_required_usd=base_res.margin_required_usd,
                calibrated_quality_score=q_score,
                rejection_reason="min_lot_exceeds_risk_budget",
            )

        # Evaluate candidate multiplier tiers descending (req_mult -> min_mult), NEVER exceeding max_allowed_lots
        min_mult = max(1, int(getattr(req, "min_multiplier", 1) or 1))
        applied_mult = 0
        chosen_lots_dec = Decimal("0")
        for m in range(req_mult, min_mult - 1, -1):
            cand_lots = _align_down_step(base_lot * Decimal(m), step)
            if cand_lots >= effective_min_lot and cand_lots <= max_allowed_lots and cand_lots <= effective_max_lot:
                applied_mult = m
                chosen_lots_dec = cand_lots
                break
        if chosen_lots_dec <= Decimal("0"):
            floor_mult_lots = _align_down_step(base_lot * Decimal(min_mult), step)
            if min_mult <= 1 and max_allowed_lots >= effective_min_lot:
                applied_mult = 1
                chosen_lots_dec = max_allowed_lots
            elif (
                floor_mult_lots >= effective_min_lot
                and floor_mult_lots <= max_allowed_lots
                and floor_mult_lots <= effective_max_lot
            ):
                applied_mult = min_mult
                chosen_lots_dec = floor_mult_lots
            else:
                return PositionScalingDecision(
                    symbol=req.symbol,
                    allowed=False,
                    requested_multiplier=req_mult,
                    applied_multiplier=0,
                    lots=0.0,
                    base_lot=float(base_lot),
                    effective_risk_usd=base_res.effective_risk_usd,
                    effective_risk_pct=base_res.effective_risk_pct,
                    margin_required_usd=base_res.margin_required_usd,
                    calibrated_quality_score=q_score,
                    rejection_reason="min_multiplier_exceeds_risk_budget",
                )

        chosen_lots = float(chosen_lots_dec)
        ratio = chosen_lots / max(base_res.lots, 1e-9)
        eff_risk = round(base_res.effective_risk_usd * ratio, 4)
        eff_pct = round(eff_risk / req.equity_usd * 100.0, 2) if req.equity_usd > 0 else 0.0
        margin_req = (
            round((chosen_lots / max(req.spec.volume_min, 1e-9)) * req.margin_per_min_lot_usd, 4)
            if req.margin_per_min_lot_usd > 0
            else 0.0
        )
        return PositionScalingDecision(
            symbol=req.symbol,
            allowed=True,
            requested_multiplier=req_mult,
            applied_multiplier=applied_mult,
            lots=chosen_lots,
            base_lot=float(base_lot),
            effective_risk_usd=eff_risk,
            effective_risk_pct=eff_pct,
            margin_required_usd=margin_req,
            calibrated_quality_score=q_score,
        )
