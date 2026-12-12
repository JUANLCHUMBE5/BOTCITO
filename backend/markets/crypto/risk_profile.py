from __future__ import annotations

from backend.markets.base.market_types import MarketCategory, MarketRiskParameters


class CryptoRiskProfile:
    """Perfil de riesgo y parámetros monetarios calibrados para Criptomonedas (XRP, BTC, ETH, SOL)."""

    @staticmethod
    def get_parameters(symbol: str = "BTCUSDTm", trade_volume_lots: float = 0.02) -> MarketRiskParameters:
        sym_upper = symbol.upper()
        if "XRP" in sym_upper:
            lots = trade_volume_lots
            sl_pct = 0.0080          # 0.80% SL para tolerar oscilaciones naturales en XRP sin salir en falso
            min_stop_dist = 0.0150   # Mínimo $0.0150 de distancia para holgura total sobre el spread
            trailing_act = 0.0060    # Trailing dinámico a partir de +0.60%
            trailing_dist = 0.0035   # Distancia de trailing 0.35%
            breakeven = 0.0035       # Breakeven al +0.35%
            max_spread = 0.0015      # Tolerancia de spread 0.15% en CFD cripto
            cooldown = 5.0
        elif "ETH" in sym_upper:
            lots = trade_volume_lots
            sl_pct = 0.0040
            min_stop_dist = 6.0      # Mínimo $6.00 de distancia en Ethereum
            trailing_act = 0.0028
            trailing_dist = 0.0018
            breakeven = 0.0020
            max_spread = 0.0010
            cooldown = 4.0
        elif "SOL" in sym_upper:
            lots = trade_volume_lots
            sl_pct = 0.0050
            min_stop_dist = 0.80     # Mínimo $0.80 de distancia en Solana
            trailing_act = 0.0035
            trailing_dist = 0.0022
            breakeven = 0.0025
            max_spread = 0.0012
            cooldown = 5.0
        elif "BTC" in sym_upper:
            lots = trade_volume_lots
            sl_pct = 0.0018          # 0.18% SL en Bitcoin (~$140 distance, ~$1.40 USD riesgo para 0.01 lotes)
            min_stop_dist = 40.0     # Mínimo $40.0 de distancia para absorber spread
            trailing_act = 0.0018
            trailing_dist = 0.0010
            breakeven = 0.0010       # Breakeven rápido al +0.10% (~$0.78 USD)
            max_spread = 0.0008
            cooldown = 4.0
        else:  # Cripto general / Altcoins
            lots = trade_volume_lots
            sl_pct = 0.0060
            min_stop_dist = 5.0
            trailing_act = 0.0040
            trailing_dist = 0.0025
            breakeven = 0.0030
            max_spread = 0.0015
            cooldown = 5.0

        return MarketRiskParameters(
            symbol=symbol,
            category=MarketCategory.CRYPTO,
            min_stop_distance_points=min_stop_dist,
            fixed_stop_loss_pct=sl_pct,
            trailing_activation_pct=trailing_act,
            trailing_distance_pct=trailing_dist,
            breakeven_trigger_pct=breakeven,
            max_unprotected_hold_minutes=6,
            loss_cooldown_minutes=cooldown,
            profit_lock_activation_usd=0.50,
            profit_lock_floor_usd=0.25,
            trade_volume_lots=lots,
            max_spread_pct=max_spread,
            leverage=20.0,
        )
