from __future__ import annotations

from backend.modules.base.market_types import MarketCategory, MarketRiskParameters


class EnergyRiskProfile:
    """Perfil de riesgo y gestión monetaria para Petróleo y Commodities de Energía (USOIL)."""

    MIN_STOP_DISTANCE_USD: float = 0.35  # Mínimo $0.35 para absorber spread y ruido volátil de USOIL

    @staticmethod
    def get_parameters(symbol: str = "USOILm", trade_volume_lots: float = 0.02) -> MarketRiskParameters:
        return MarketRiskParameters(
            symbol=symbol,
            category=MarketCategory.ENERGY,
            min_stop_distance_points=35.0,      # Mínimo 35 puntos ($0.35 en USOIL con tick 0.01) para absorber spread de CFD
            fixed_stop_loss_pct=0.0050,         # 0.50% SL (~$0.38-$0.45 por barril), holgura suficiente
            trailing_activation_pct=0.0035,     # Trailing tras +0.35%
            trailing_distance_pct=0.0022,
            breakeven_trigger_pct=0.0025,
            max_unprotected_hold_minutes=15,    # Mayor holgura para desarrollo del ciclo
            loss_cooldown_minutes=10.0,         # Cooldown de 10 min para erradicar re-entradas durante whipsaws
            profit_lock_activation_usd=0.80,
            profit_lock_floor_usd=0.40,
            trade_volume_lots=trade_volume_lots,
            max_spread_pct=0.0008,
            leverage=20.0,
        )
