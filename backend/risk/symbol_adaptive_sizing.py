"""Symbol-Adaptive Position Sizing Engine for BOTXRP V3.0 (never forces entries or inflates risk)."""
from __future__ import annotations

from dataclasses import dataclass
import math

from backend.risk.adaptive_capital import SymbolSpec


@dataclass(frozen=True)
class AdaptiveSizingRequest:
    symbol: str
    equity_usd: float
    available_margin_usd: float
    authorized_risk_pct: float  # e.g., 0.005, 0.01, 0.02
    entry_price: float
    stop_loss_price: float
    take_profit_price: float
    spec: SymbolSpec
    atr_ratio: float = 1.0  # current ATR / baseline ATR (>1 means elevated volatility)
    accumulated_exposure_r: float = 0.0
    max_portfolio_exposure_r: float = 3.0
    correlation_factor: float = 1.0  # >1 reduces sizing for correlated open exposure
    margin_per_min_lot_usd: float = 0.0


@dataclass(frozen=True)
class AdaptiveSizingResult:
    symbol: str
    allowed: bool
    lots: float
    risk_budget_usd: float
    effective_risk_usd: float
    effective_risk_pct: float
    margin_required_usd: float
    potential_profit_usd: float
    potential_loss_usd: float
    rejection_reason: str = ""


class SymbolAdaptiveSizingEngine:
    """Computes symbol-specific lot sizes using real broker specs without arbitrary global lot caps."""

    @staticmethod
    def _loss_per_lot_usd(spec: SymbolSpec, price_dist: float, jpy_usd_rate: float = 0.0) -> float:
        if price_dist <= 0:
            return 0.0
        if spec.tick_value > 0 and spec.tick_size > 0:
            return (price_dist / spec.tick_size) * spec.tick_value
        raw = price_dist * max(spec.contract_size, 1.0)
        if "JPY" in spec.symbol.upper() and jpy_usd_rate > 0:
            return raw / jpy_usd_rate
        return raw

    def evaluate(
        self,
        req: AdaptiveSizingRequest,
        *,
        jpy_usd_rate: float = 0.0,
    ) -> AdaptiveSizingResult:
        sl_dist = abs(req.entry_price - req.stop_loss_price)
        tp_dist = abs(req.take_profit_price - req.entry_price)
        if req.equity_usd <= 0 or sl_dist <= 0:
            return AdaptiveSizingResult(
                symbol=req.symbol,
                allowed=False,
                lots=0.0,
                risk_budget_usd=0.0,
                effective_risk_usd=0.0,
                effective_risk_pct=0.0,
                margin_required_usd=0.0,
                potential_profit_usd=0.0,
                potential_loss_usd=0.0,
                rejection_reason="invalid_equity_or_sl_distance",
            )

        remaining_r = max(0.0, req.max_portfolio_exposure_r - req.accumulated_exposure_r)
        if remaining_r < 0.25:
            return AdaptiveSizingResult(
                symbol=req.symbol,
                allowed=False,
                lots=0.0,
                risk_budget_usd=0.0,
                effective_risk_usd=0.0,
                effective_risk_pct=0.0,
                margin_required_usd=0.0,
                potential_profit_usd=0.0,
                potential_loss_usd=0.0,
                rejection_reason="portfolio_exposure_limit_reached",
            )

        vol_scalar = 1.0 / max(1.0, req.atr_ratio)
        corr_scalar = 1.0 / max(1.0, req.correlation_factor)
        base_budget = req.equity_usd * req.authorized_risk_pct
        adjusted_budget = base_budget * vol_scalar * corr_scalar

        loss_per_lot = self._loss_per_lot_usd(req.spec, sl_dist, jpy_usd_rate=jpy_usd_rate)
        if loss_per_lot <= 0:
            return AdaptiveSizingResult(
                symbol=req.symbol,
                allowed=False,
                lots=0.0,
                risk_budget_usd=round(adjusted_budget, 4),
                effective_risk_usd=0.0,
                effective_risk_pct=0.0,
                margin_required_usd=0.0,
                potential_profit_usd=0.0,
                potential_loss_usd=0.0,
                rejection_reason="invalid_loss_per_lot",
            )

        vmin = max(req.spec.volume_min, 0.01)
        vstep = max(req.spec.volume_step, 0.01)
        vmax = max(req.spec.volume_max, vmin)

        min_lot_loss = vmin * loss_per_lot
        if min_lot_loss > adjusted_budget + 1e-9:
            return AdaptiveSizingResult(
                symbol=req.symbol,
                allowed=False,
                lots=0.0,
                risk_budget_usd=round(adjusted_budget, 4),
                effective_risk_usd=round(min_lot_loss, 4),
                effective_risk_pct=round(min_lot_loss / req.equity_usd * 100.0, 2),
                margin_required_usd=round(req.margin_per_min_lot_usd, 4),
                potential_profit_usd=0.0,
                potential_loss_usd=round(min_lot_loss, 4),
                rejection_reason="volume_min_exceeds_risk_budget",
            )

        raw_lots = adjusted_budget / loss_per_lot
        steps = math.floor(raw_lots / vstep)
        lots = round(min(vmax, max(vmin, steps * vstep)), 4)
        eff_loss = round(lots * loss_per_lot, 4)
        if eff_loss > adjusted_budget + 1e-9:
            return AdaptiveSizingResult(
                symbol=req.symbol,
                allowed=False,
                lots=0.0,
                risk_budget_usd=round(adjusted_budget, 4),
                effective_risk_usd=eff_loss,
                effective_risk_pct=round(eff_loss / req.equity_usd * 100.0, 2),
                margin_required_usd=0.0,
                potential_profit_usd=0.0,
                potential_loss_usd=eff_loss,
                rejection_reason="volume_min_exceeds_risk_budget",
            )

        margin_req = round((lots / vmin) * req.margin_per_min_lot_usd, 4) if req.margin_per_min_lot_usd > 0 else 0.0
        if req.available_margin_usd <= 0 or (margin_req > 0 and margin_req > req.available_margin_usd):
            return AdaptiveSizingResult(
                symbol=req.symbol,
                allowed=False,
                lots=0.0,
                risk_budget_usd=round(adjusted_budget, 4),
                effective_risk_usd=eff_loss,
                effective_risk_pct=round(eff_loss / req.equity_usd * 100.0, 2),
                margin_required_usd=margin_req,
                potential_profit_usd=0.0,
                potential_loss_usd=eff_loss,
                rejection_reason="insufficient_margin",
            )

        profit_per_lot = self._loss_per_lot_usd(req.spec, tp_dist, jpy_usd_rate=jpy_usd_rate) if tp_dist > 0 else 0.0
        pot_profit = round(lots * profit_per_lot, 4)
        return AdaptiveSizingResult(
            symbol=req.symbol,
            allowed=True,
            lots=lots,
            risk_budget_usd=round(adjusted_budget, 4),
            effective_risk_usd=eff_loss,
            effective_risk_pct=round(eff_loss / req.equity_usd * 100.0, 2),
            margin_required_usd=margin_req,
            potential_profit_usd=pot_profit,
            potential_loss_usd=eff_loss,
        )
