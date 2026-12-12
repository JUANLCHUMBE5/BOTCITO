from __future__ import annotations

from backend.markets.base.market_types import MarketCategory, MarketRiskParameters


class EquitiesRiskProfile:
    """Perfil de riesgo y parámetros monetarios calibrados para acciones CFD (NVDAm, TSLAm, AAPLm, AMDm)."""

    @staticmethod
    def get_parameters(symbol: str = "NVDAm", trade_volume_lots: float = 0.02) -> MarketRiskParameters:
        sym_upper = symbol.upper()
        if "TSLA" in sym_upper:
            # Tesla: alta volatilidad idiosincrática
            min_stop = 0.80
            sl_pct = 0.0050
            trailing_act = 0.0035
            trailing_dist = 0.0020
            breakeven = 0.0020
            max_spread = 0.0012
            cooldown = 10.0
        elif "AMD" in sym_upper:
            # AMD: volatilidad media-alta en semiconductores
            min_stop = 0.60
            sl_pct = 0.0045
            trailing_act = 0.0030
            trailing_dist = 0.0018
            breakeven = 0.0018
            max_spread = 0.0010
            cooldown = 9.0
        elif "AAPL" in sym_upper:
            # Apple: menor volatilidad relativa dentro del universo
            min_stop = 0.50
            sl_pct = 0.0035
            trailing_act = 0.0025
            trailing_dist = 0.0015
            breakeven = 0.0015
            max_spread = 0.0008
            cooldown = 8.0
        else:
            # NVDA y acciones CFD genéricas
            min_stop = 0.60
            sl_pct = 0.0040
            trailing_act = 0.0030
            trailing_dist = 0.0018
            breakeven = 0.0018
            max_spread = 0.0010
            cooldown = 9.0

        return MarketRiskParameters(
            symbol=symbol,
            category=MarketCategory.EQUITIES,
            min_stop_distance_points=min_stop,
            fixed_stop_loss_pct=sl_pct,
            trailing_activation_pct=trailing_act,
            trailing_distance_pct=trailing_dist,
            breakeven_trigger_pct=breakeven,
            max_unprotected_hold_minutes=7,
            loss_cooldown_minutes=cooldown,
            profit_lock_activation_usd=0.80,
            profit_lock_floor_usd=0.40,
            trade_volume_lots=trade_volume_lots,
            max_spread_pct=max_spread,
            leverage=10.0,
        )
