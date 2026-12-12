from __future__ import annotations

from backend.markets.base.market_types import MarketCategory, MarketRiskParameters


class GoldRiskProfile:
    """Perfil de riesgo y parámetros monetarios dedicados para Oro (XAUUSD)."""

    @staticmethod
    def get_parameters(symbol: str = "XAUUSDm", trade_volume_lots: float = 0.02) -> MarketRiskParameters:
        is_silver = "XAG" in symbol.upper() or "SILVER" in symbol.upper()
        return MarketRiskParameters(
            symbol=symbol,
            category=MarketCategory.GOLD,
            min_stop_distance_points=0.10 if is_silver else 2.00,      # Mínima distancia estructural en Oro (~$2.00 con 0.01 lotes)
            fixed_stop_loss_pct=0.0006,         # 0.06% SL base para absorber ruido M1/M5
            trailing_activation_pct=0.0015,     # Activar trailing tras +0.15%
            trailing_distance_pct=0.0008,       # Distancia de trailing 0.08%
            breakeven_trigger_pct=0.0010,       # Mover a Breakeven al +0.10% (~1R)
            max_unprotected_hold_minutes=0,     # Sin corte prematuro por tiempo
            loss_cooldown_minutes=10.0,         # Cooldown de 10 min tras pérdida para evitar ráfagas
            profit_lock_activation_usd=1.80,    # Asegurar ganancia desde $1.80 USD
            profit_lock_floor_usd=0.80,         # Piso garantizado $0.80 USD
            trade_volume_lots=trade_volume_lots,
            max_spread_pct=0.0006,              # Límite de spread estricto (0.06%)
            leverage=20.0,
        )
