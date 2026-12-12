from __future__ import annotations

from backend.markets.base.market_types import MarketCategory, MarketRiskParameters


class ForexRiskProfile:
    """Perfil de riesgo y control de StopLevel para pares de Forex (EURUSD, USDJPY, etc.)."""

    MIN_SL_PIPS: float = 15.0  # Mínimo absoluto de 15 pips para jamás quedar dentro del spread MT5 ni sufrir barridos

    @staticmethod
    def get_pip_unit(symbol: str) -> float:
        """Retorna el tamaño en precio de 1 pip según la convención del par Forex.

        - Pares JPY (USDJPY, EURJPY, GBPJPY): 0.01 por pip (2º/3er decimal).
        - Pares estándar (EURUSD, GBPUSD, AUDUSD, etc.): 0.0001 por pip (4º/5º decimal).
        """
        return 0.01 if "JPY" in symbol.upper() else 0.0001

    @classmethod
    def get_min_stop_distance(cls, symbol: str, min_pips: float = 15.0) -> float:
        """Retorna la distancia mínima en precio equivalente a min_pips.

        - USDJPY: 15 * 0.01 = 0.150
        - EURUSD: 15 * 0.0001 = 0.00150
        """
        effective_pips = max(min_pips, cls.MIN_SL_PIPS)
        return effective_pips * cls.get_pip_unit(symbol)

    @classmethod
    def calculate_stop_loss(
        cls,
        symbol: str,
        entry_price: float,
        direction: str,
        atr: float,
        fixed_sl_pct: float | None = None,
    ) -> float:
        """Calcula el Stop Loss asegurando un mínimo estricto de 15 pips (0.150 JPY / 0.0015 EUR).

        Nunca permite que el SL quede dentro del spread del broker MT5 ni en zona de ruido.
        """
        is_jpy = "JPY" in symbol.upper()
        decimals = 3 if is_jpy else 5
        min_distance = cls.get_min_stop_distance(symbol, cls.MIN_SL_PIPS)
        pct_distance = entry_price * (fixed_sl_pct if fixed_sl_pct is not None else 0.0008)
        atr_distance = atr * 1.6

        # La distancia elegida debe ser al menos el mínimo de 15 pips
        effective_distance = max(atr_distance, pct_distance, min_distance)

        if direction.upper() == "LONG":
            sl_price = entry_price - effective_distance
        else:
            sl_price = entry_price + effective_distance

        return round(sl_price, decimals)

    @classmethod
    def calculate_take_profit(
        cls,
        symbol: str,
        entry_price: float,
        direction: str,
        sl_price: float,
        risk_reward_ratio: float = 2.0,
    ) -> float:
        """Calcula el Take Profit proporcional al riesgo (default 2:1) respetando decimales."""
        is_jpy = "JPY" in symbol.upper()
        decimals = 3 if is_jpy else 5
        sl_distance = abs(entry_price - sl_price)
        min_distance = cls.get_min_stop_distance(symbol, cls.MIN_SL_PIPS)
        effective_distance = max(sl_distance, min_distance)

        if direction.upper() == "LONG":
            tp_price = entry_price + (effective_distance * risk_reward_ratio)
        else:
            tp_price = entry_price - (effective_distance * risk_reward_ratio)

        return round(tp_price, decimals)

    @staticmethod
    def get_parameters(symbol: str = "EURUSDm", trade_volume_lots: float = 0.02) -> MarketRiskParameters:
        # En Forex los porcentajes son menores, pero el StopLoss debe respetar la distancia mínima del broker y el spread
        # 150 puntos en brokers de 3 y 5 dígitos = 15 pips exactos (evita retcode 10016 y spread hit)
        min_stop_points = 150.0

        return MarketRiskParameters(
            symbol=symbol,
            category=MarketCategory.FOREX,
            min_stop_distance_points=min_stop_points,
            fixed_stop_loss_pct=0.0008,         # SL base 0.08% (siempre acotado por mínimo 15 pips)
            trailing_activation_pct=0.0012,     # Activar trailing a los 12 pips
            trailing_distance_pct=0.0008,       # Distancia 8 pips
            breakeven_trigger_pct=0.0010,       # Breakeven a los 10 pips
            max_unprotected_hold_minutes=15,    # Tiempo suficiente para desarrollo de vela M5/M15
            loss_cooldown_minutes=6.0,          # 6 min cooldown tras pérdida
            profit_lock_activation_usd=0.80,    # Asegurar ganancia en $0.80 USD
            profit_lock_floor_usd=0.40,
            trade_volume_lots=trade_volume_lots,
            max_spread_pct=0.00030,             # 0.030% (~3.0 pips max spread permitido)
            leverage=20.0,
        )
