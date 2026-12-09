from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Literal

from backend.risk.risk import calculate_potential_loss


AccountTier = Literal["MICRO_CENT", "SMALL_FOREX", "GROWTH", "SCALE", "PRO"]
RecoveryMode = Literal["NORMAL", "CAUTION", "RECOVERY", "PRESERVATION", "HALT"]


@dataclass(frozen=True)
class SymbolSpec:
    """Especificación mínima de instrumento MT5/Exness para dimensionamiento seguro."""

    symbol: str
    contract_size: float
    tick_value: float
    tick_size: float
    volume_min: float
    volume_max: float
    volume_step: float
    jpy_usd_rate: float = 0.0
    margin_per_lot_usd: float = 0.0


@dataclass(frozen=True)
class AdaptiveCapitalConfig:
    """Configuración del motor adaptativo de capital (sin martingala)."""

    base_risk_pct: float = 0.01  # 1.0% por operación en estado normal
    min_risk_pct: float = 0.0025  # 0.25% piso
    max_risk_pct: float = 0.02  # 2.0% techo absoluto por operación
    hard_vmin_risk_cap_pct: float = 0.02  # Bloquea si volume_min fuerza >2% de riesgo
    daily_loss_limit_pct: float = 0.035  # 3.5% pérdida máxima diaria
    weekly_loss_limit_pct: float = 0.07  # 7.0% pérdida máxima semanal
    caution_dd_pct: float = 0.05
    recovery_dd_pct: float = 0.10
    preservation_dd_pct: float = 0.15
    halt_dd_pct: float = 0.20
    recovery_min_score_default: float = 85.0
    recovery_min_score_zbr: float = 75.0
    preservation_min_score: float = 85.0
    enforce_recovery_risk_cap: bool = True
    profit_lock_arm_pct: float = 0.03  # Arma protección al +3% diario
    profit_lock_retain_ratio: float = 0.60  # Protege 60% de la ganancia pico diaria
    daily_profit_cap_pct: float = 0.08  # +8% diario: reduce riesgo para asegurar día
    margin_safety_fraction: float = 0.40  # No usar más de 40% del margen libre en 1 trade


@dataclass
class CapitalState:
    """Estado dinámico de equidad, pico, drawdown y ganancias bloqueadas."""

    equity: float
    peak_equity: float = 0.0
    daily_start_equity: float = 0.0
    weekly_start_equity: float = 0.0
    daily_peak_pnl_usd: float = 0.0
    consecutive_losses: int = 0
    consecutive_wins: int = 0
    account_type: Literal["STANDARD", "STANDARD_CENT"] = "STANDARD"
    profit_lock_floor_usd: float = 0.0
    total_withdrawn_usd: float = 0.0

    def __post_init__(self) -> None:
        if self.peak_equity <= 0:
            self.peak_equity = self.equity
        if self.daily_start_equity <= 0:
            self.daily_start_equity = self.equity
        if self.weekly_start_equity <= 0:
            self.weekly_start_equity = self.equity


@dataclass(frozen=True)
class ScalingPlanStage:
    """Etapa del plan de escalamiento de capital."""

    tier: AccountTier
    min_equity: float
    max_equity: float
    recommended_account: Literal["STANDARD_CENT", "STANDARD"]
    recommended_risk_pct: float
    compounding_ratio: float
    withdrawal_ratio: float
    indices_allowed: bool


SCALING_STAGES: tuple[ScalingPlanStage, ...] = (
    ScalingPlanStage("MICRO_CENT", 0.0, 125.0, "STANDARD_CENT", 0.01, 1.00, 0.00, False),
    ScalingPlanStage("SMALL_FOREX", 125.0, 220.0, "STANDARD", 0.01, 0.90, 0.10, False),
    ScalingPlanStage("GROWTH", 220.0, 500.0, "STANDARD", 0.01, 0.75, 0.25, True),
    ScalingPlanStage("SCALE", 500.0, 1000.0, "STANDARD", 0.01, 0.65, 0.35, True),
    ScalingPlanStage("PRO", 1000.0, float("inf"), "STANDARD", 0.0075, 0.50, 0.50, True),
)


@dataclass(frozen=True)
class SizingDecision:
    """Resultado completo de validación y dimensionamiento de una operación."""

    allowed: bool
    lots: float
    risk_pct: float
    risk_usd: float
    actual_risk_at_lots_usd: float
    actual_risk_pct: float
    recovery_mode: RecoveryMode
    tier: AccountTier
    reason: str = ""


class AdaptiveCapitalManager:
    """Motor integrado de protección de capital, sizing dinámico, recuperación y escalamiento."""

    def __init__(self, config: AdaptiveCapitalConfig | None = None) -> None:
        self.config = config or AdaptiveCapitalConfig()

    def update_equity(self, state: CapitalState, new_equity: float, trade_pnl: float | None = None) -> CapitalState:
        """Actualiza equidad, picos, rachas y piso de Profit Lock."""
        state.equity = max(0.0, float(new_equity))
        if state.equity > state.peak_equity:
            state.peak_equity = state.equity

        daily_pnl = state.equity - state.daily_start_equity
        if daily_pnl > state.daily_peak_pnl_usd:
            state.daily_peak_pnl_usd = daily_pnl

        arm_usd = state.daily_start_equity * self.config.profit_lock_arm_pct
        if state.daily_peak_pnl_usd >= arm_usd > 0:
            state.profit_lock_floor_usd = max(
                state.profit_lock_floor_usd,
                state.daily_peak_pnl_usd * self.config.profit_lock_retain_ratio,
            )

        if trade_pnl is not None:
            if trade_pnl > 0:
                state.consecutive_wins += 1
                state.consecutive_losses = 0
            elif trade_pnl < 0:
                state.consecutive_losses += 1
                state.consecutive_wins = 0
        return state

    def roll_day(self, state: CapitalState) -> CapitalState:
        """Reinicia contadores diarios al cambio de sesión/día."""
        state.daily_start_equity = state.equity
        state.daily_peak_pnl_usd = 0.0
        state.profit_lock_floor_usd = 0.0
        return state

    def roll_week(self, state: CapitalState) -> CapitalState:
        """Reinicia contadores semanales al inicio de semana."""
        state.weekly_start_equity = state.equity
        return state

    def drawdown_pct(self, state: CapitalState) -> float:
        if state.peak_equity <= 0:
            return 0.0
        return max(0.0, (state.peak_equity - state.equity) / state.peak_equity)

    def get_recovery_mode(self, state: CapitalState) -> tuple[RecoveryMode, float]:
        """Retorna (modo_recuperación, multiplicador_de_riesgo) estrictamente anti-martingala."""
        dd = self.drawdown_pct(state)
        if dd >= self.config.halt_dd_pct:
            return "HALT", 0.0

        if dd >= self.config.preservation_dd_pct:
            dd_mode, dd_mult = "PRESERVATION", 0.25
        elif dd >= self.config.recovery_dd_pct:
            dd_mode, dd_mult = "RECOVERY", 0.45
        elif dd >= self.config.caution_dd_pct:
            dd_mode, dd_mult = "CAUTION", 0.70
        else:
            dd_mode, dd_mult = "NORMAL", 1.0

        # Penalización adicional por racha de pérdidas consecutivas (anti-martingala monotónica)
        streak_mult = 1.0
        if state.consecutive_losses >= 4:
            streak_mult = 0.50
            if dd_mode == "NORMAL":
                dd_mode = "CAUTION"
        elif state.consecutive_losses >= 2:
            streak_mult = 0.75

        return dd_mode, min(dd_mult, streak_mult)

    def evaluate_scaling_stage(self, equity: float) -> ScalingPlanStage:
        """Determina la etapa de escalamiento según equidad actual."""
        for stage in SCALING_STAGES:
            if stage.min_equity <= equity < stage.max_equity:
                return stage
        return SCALING_STAGES[-1]

    def check_capital_protection(self, state: CapitalState) -> tuple[bool, str]:
        """Verifica circuit breakers diarios, semanales, drawdown máximo y Profit Lock."""
        if state.equity <= 0:
            return False, "equidad agotada"

        dd = self.drawdown_pct(state)
        if dd >= self.config.halt_dd_pct:
            return False, f"halt por drawdown máximo ({dd:.1%} >= {self.config.halt_dd_pct:.1%})"

        if state.daily_start_equity > 0:
            daily_pnl = state.equity - state.daily_start_equity
            daily_loss_pct = max(0.0, -daily_pnl / state.daily_start_equity)
            if daily_loss_pct >= self.config.daily_loss_limit_pct:
                return False, f"límite de pérdida diaria alcanzado ({daily_loss_pct:.1%})"

            if state.profit_lock_floor_usd > 0 and daily_pnl <= state.profit_lock_floor_usd:
                return (
                    False,
                    f"profit lock activado (PnL diario ${daily_pnl:.2f} <= piso ${state.profit_lock_floor_usd:.2f})",
                )

        if state.weekly_start_equity > 0:
            weekly_loss_pct = max(0.0, (state.weekly_start_equity - state.equity) / state.weekly_start_equity)
            if weekly_loss_pct >= self.config.weekly_loss_limit_pct:
                return False, f"límite de pérdida semanal alcanzado ({weekly_loss_pct:.1%})"

        return True, ""

    def required_setup_score(
        self,
        mode: RecoveryMode,
        *,
        strategy: str = "",
        regime: str = "",
    ) -> float:
        """Umbral mínimo de setup_score por modo de recuperación, estrategia y régimen."""
        if mode == "HALT":
            return float("inf")
        if mode == "PRESERVATION":
            return self.config.preservation_min_score
        if mode == "RECOVERY":
            if strategy == "intraday_zbr" and regime != "NO_TRADE_TOXIC":
                return self.config.recovery_min_score_zbr
            return self.config.recovery_min_score_default
        return 0.0

    def compute_position_size(
        self,
        state: CapitalState,
        spec: SymbolSpec,
        entry_price: float,
        stop_loss_price: float,
        *,
        setup_score: float = 80.0,
        volatility_ratio: float = 1.0,
        free_margin_usd: float | None = None,
        strategy: str = "",
        regime: str = "",
    ) -> SizingDecision:
        """Calcula lotaje dinámico respetando volume_min, riesgo máximo y protección de cuenta pequeña."""
        stage = self.evaluate_scaling_stage(state.equity)
        mode, dd_mult = self.get_recovery_mode(state)

        ok, block_reason = self.check_capital_protection(state)
        if not ok:
            return SizingDecision(
                allowed=False,
                lots=0.0,
                risk_pct=0.0,
                risk_usd=0.0,
                actual_risk_at_lots_usd=0.0,
                actual_risk_pct=0.0,
                recovery_mode=mode,
                tier=stage.tier,
                reason=block_reason,
            )

        min_score = self.required_setup_score(mode, strategy=strategy, regime=regime)
        if mode in {"RECOVERY", "PRESERVATION"} and setup_score < min_score:
            return SizingDecision(
                allowed=False,
                lots=0.0,
                risk_pct=0.0,
                risk_usd=0.0,
                actual_risk_at_lots_usd=0.0,
                actual_risk_pct=0.0,
                recovery_mode=mode,
                tier=stage.tier,
                reason=f"modo {mode} exige setup_score >= {min_score:.0f} (actual {setup_score:.1f})",
            )

        # Calidad de setup (sin martingala: nunca excede 1.2x en setups A+)
        if setup_score >= 90.0:
            score_mult = 1.20
        elif setup_score >= 82.0:
            score_mult = 1.00
        elif setup_score >= 75.0:
            score_mult = 0.80
        else:
            score_mult = 0.60

        # Ajuste inverso por volatilidad extrema
        vol_mult = 1.0 if volatility_ratio <= 1.2 else max(0.50, 1.2 / volatility_ratio)

        # Reducción protectora si ya se superó la meta diaria
        daily_pnl_pct = (
            (state.equity - state.daily_start_equity) / state.daily_start_equity
            if state.daily_start_equity > 0
            else 0.0
        )
        profit_throttle = 0.50 if daily_pnl_pct >= self.config.daily_profit_cap_pct else 1.0

        base_r = min(self.config.base_risk_pct, stage.recommended_risk_pct)
        raw_risk_pct = base_r * dd_mult * score_mult * vol_mult * profit_throttle
        effective_risk_pct = max(self.config.min_risk_pct, min(self.config.max_risk_pct, raw_risk_pct))
        target_risk_usd = state.equity * effective_risk_pct

        loss_per_1_lot = calculate_potential_loss(
            entry_price=entry_price,
            stop_loss_price=stop_loss_price,
            contract_size=spec.contract_size,
            quantity=1.0,
            symbol=spec.symbol,
            tick_value=spec.tick_value,
            tick_size=spec.tick_size,
            jpy_usd_rate=spec.jpy_usd_rate,
        )
        if loss_per_1_lot <= 0:
            return SizingDecision(
                allowed=False,
                lots=0.0,
                risk_pct=effective_risk_pct,
                risk_usd=target_risk_usd,
                actual_risk_at_lots_usd=0.0,
                actual_risk_pct=0.0,
                recovery_mode=mode,
                tier=stage.tier,
                reason="distancia de stop loss inválida (0)",
            )

        # En cuenta STANDARD_CENT, 1 cent-lot equivale a 0.01 standard lot en riesgo USD
        cent_scale = 0.01 if state.account_type == "STANDARD_CENT" else 1.0
        loss_per_account_lot = loss_per_1_lot * cent_scale

        raw_lots = target_risk_usd / loss_per_account_lot
        step = max(spec.volume_step, 1e-6)
        floored_lots = math.floor(raw_lots / step) * step
        floored_lots = round(floored_lots, 6)

        if floored_lots < spec.volume_min:
            risk_at_vmin = spec.volume_min * loss_per_account_lot
            risk_pct_at_vmin = risk_at_vmin / state.equity
            if risk_pct_at_vmin > self.config.hard_vmin_risk_cap_pct:
                return SizingDecision(
                    allowed=False,
                    lots=0.0,
                    risk_pct=effective_risk_pct,
                    risk_usd=target_risk_usd,
                    actual_risk_at_lots_usd=risk_at_vmin,
                    actual_risk_pct=risk_pct_at_vmin,
                    recovery_mode=mode,
                    tier=stage.tier,
                    reason=(
                        f"{spec.symbol} volume_min={spec.volume_min} exige riesgo "
                        f"{risk_pct_at_vmin:.1%} > límite {self.config.hard_vmin_risk_cap_pct:.1%}"
                    ),
                )
            final_lots = spec.volume_min
        else:
            final_lots = min(floored_lots, spec.volume_max)

        # Restricción de margen libre si se provee
        if free_margin_usd is not None and spec.margin_per_lot_usd > 0:
            max_margin_lots = (free_margin_usd * self.config.margin_safety_fraction) / (
                spec.margin_per_lot_usd * cent_scale
            )
            max_margin_lots = round(math.floor(max_margin_lots / step) * step, 6)
            if max_margin_lots < spec.volume_min:
                return SizingDecision(
                    allowed=False,
                    lots=0.0,
                    risk_pct=effective_risk_pct,
                    risk_usd=target_risk_usd,
                    actual_risk_at_lots_usd=0.0,
                    actual_risk_pct=0.0,
                    recovery_mode=mode,
                    tier=stage.tier,
                    reason="margen libre insuficiente para volume_min respetando colchón de seguridad",
                )
            final_lots = min(final_lots, max_margin_lots)

        step_str = f"{step:.8f}".rstrip("0")
        step_decimals = len(step_str.split(".")[1]) if "." in step_str else 0
        final_lots = round(final_lots, max(2, step_decimals))
        if final_lots <= 0.0 or final_lots < spec.volume_min:
            return SizingDecision(
                allowed=False,
                lots=0.0,
                risk_pct=effective_risk_pct,
                risk_usd=target_risk_usd,
                actual_risk_at_lots_usd=0.0,
                actual_risk_pct=0.0,
                recovery_mode=mode,
                tier=stage.tier,
                reason=f"lote final {final_lots} inferior a volume_min={spec.volume_min}",
            )
        actual_risk_usd = final_lots * loss_per_account_lot
        actual_risk_pct = actual_risk_usd / state.equity
        if (
            self.config.enforce_recovery_risk_cap
            and mode in {"RECOVERY", "PRESERVATION"}
            and actual_risk_pct > raw_risk_pct + 1e-9
        ):
            return SizingDecision(
                allowed=False,
                lots=0.0,
                risk_pct=effective_risk_pct,
                risk_usd=target_risk_usd,
                actual_risk_at_lots_usd=actual_risk_usd,
                actual_risk_pct=actual_risk_pct,
                recovery_mode=mode,
                tier=stage.tier,
                reason=(
                    f"modo {mode} bloquea lote mínimo {final_lots:.2f}: "
                    f"riesgo real {actual_risk_pct:.2%} > raw_risk_pct {raw_risk_pct:.2%}"
                ),
            )
        if actual_risk_pct > self.config.hard_vmin_risk_cap_pct:
            return SizingDecision(
                allowed=False,
                lots=0.0,
                risk_pct=effective_risk_pct,
                risk_usd=target_risk_usd,
                actual_risk_at_lots_usd=actual_risk_usd,
                actual_risk_pct=actual_risk_pct,
                recovery_mode=mode,
                tier=stage.tier,
                reason=f"lote final {final_lots:.2f} excede techo de riesgo {self.config.hard_vmin_risk_cap_pct:.1%}",
            )

        return SizingDecision(
            allowed=True,
            lots=final_lots,
            risk_pct=effective_risk_pct,
            risk_usd=target_risk_usd,
            actual_risk_at_lots_usd=actual_risk_usd,
            actual_risk_pct=actual_risk_pct,
            recovery_mode=mode,
            tier=stage.tier,
            reason="ok",
        )

    def compute_weekly_withdrawal(self, state: CapitalState, weekly_net_profit_usd: float) -> tuple[float, float]:
        """Calcula (monto_retiro_usd, monto_reinversión_usd) según etapa de escalamiento y DD."""
        if weekly_net_profit_usd <= 0 or self.drawdown_pct(state) > 0.02:
            return 0.0, max(0.0, weekly_net_profit_usd)
        stage = self.evaluate_scaling_stage(state.equity)
        withdraw = round(weekly_net_profit_usd * stage.withdrawal_ratio, 2)
        compound = round(weekly_net_profit_usd - withdraw, 2)
        return withdraw, compound
