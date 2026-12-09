from __future__ import annotations

from backend.modules.base.market_types import MarketCategory, MarketRiskParameters


class IndicesRiskProfile:
    """Perfil de riesgo y dimensionamiento calibrado para Índices bursátiles (US30, NAS100/USTEC, SPX500/US500)."""

    @staticmethod
    def get_parameters(symbol: str = "USTECm", trade_volume_lots: float = 0.02) -> MarketRiskParameters:
        sym_upper = symbol.upper()
        if any(k in sym_upper for k in ("US30", "DJ30", "DJ", "WALL", "WS30")):
            # Dow Jones Industrial Average (~40,000+ pts)
            lots = trade_volume_lots
            min_stop = 60.0          # Mínimo 60 puntos de distancia en US30 para holgura sobre el spread
            sl_pct = 0.0022          # 0.22% SL (~90 pts en 41,000)
            trailing_act = 0.0018
            trailing_dist = 0.0012
            breakeven = 0.0010
            max_spread = 0.0003      # 0.03% (~12 pts en Dow)
            cooldown = 8.0           # Cooldown de 8 min para evitar whipsaws de apertura
        elif any(k in sym_upper for k in ("500", "SPX", "SP500", "US500")):
            # S&P 500 (~5,500 pts)
            lots = trade_volume_lots
            min_stop = 12.0          # Mínimo 12 puntos de distancia en SPX500 (spread típico ~0.5 pts)
            sl_pct = 0.0018          # 0.18% SL (~10 pts en 5,600)
            trailing_act = 0.0014
            trailing_dist = 0.0009
            breakeven = 0.0007
            max_spread = 0.0003      # 0.03% (~1.6 pts en S&P)
            cooldown = 8.0
        else:
            # Nasdaq 100 / USTEC / NDX / General Índices (~20,000 pts)
            lots = trade_volume_lots
            min_stop = 35.0          # Mínimo 35 puntos de distancia en Nasdaq (spread típico ~1.5 - 2.5 pts)
            sl_pct = 0.0020          # 0.20% SL (~40 pts en 20,000)
            trailing_act = 0.0015    # Trailing tras +0.15%
            trailing_dist = 0.0010
            breakeven = 0.0008
            max_spread = 0.0004
            cooldown = 8.0

        return MarketRiskParameters(
            symbol=symbol,
            category=MarketCategory.INDICES,
            min_stop_distance_points=min_stop,
            fixed_stop_loss_pct=sl_pct,
            trailing_activation_pct=trailing_act,
            trailing_distance_pct=trailing_dist,
            breakeven_trigger_pct=breakeven,
            max_unprotected_hold_minutes=7,
            loss_cooldown_minutes=cooldown,
            profit_lock_activation_usd=0.80,
            profit_lock_floor_usd=0.40,
            trade_volume_lots=lots,
            max_spread_pct=max_spread,
            leverage=20.0,
        )
