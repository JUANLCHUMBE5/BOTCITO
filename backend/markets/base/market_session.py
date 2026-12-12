from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from backend.markets.base.market_types import (
    MarketCategory,
    MarketSessionInfo,
    MarketSessionState,
)


class MarketSessionManager:
    """Gestiona los horarios, sesiones mundiales (Londres, NY, Tokio) y periodos de rollover por mercado."""

    @staticmethod
    def get_utc_time(dt: datetime | None = None) -> datetime:
        if dt is None:
            return datetime.now(timezone.utc)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)

    @staticmethod
    def get_est_time(dt: datetime | None = None) -> datetime:
        return MarketSessionManager.get_utc_time(dt).astimezone(ZoneInfo("America/New_York"))

    @classmethod
    def evaluate_session(
        cls,
        symbol: str,
        category: MarketCategory,
        dt: datetime | None = None,
        blocked_utc_hours: Iterable[int] | None = None,
        allowed_utc_hours: Iterable[int] | None = None,
    ) -> MarketSessionInfo:
        info = cls._evaluate_base_session(symbol, category, dt)
        if not info.is_tradable:
            return info

        utc_hour = cls.get_utc_time(dt).hour
        blocked_set = {int(hour) for hour in blocked_utc_hours} if blocked_utc_hours else set()
        if utc_hour in blocked_set:
            return MarketSessionInfo(
                category=info.category,
                symbol=info.symbol,
                state=info.state,
                is_tradable=False,
                current_session="BLOCKED_UTC_HOUR",
                reason=f"Hora UTC {utc_hour:02d}:00 bloqueada para {symbol} por configuración.",
                spread_multiplier_tolerance=info.spread_multiplier_tolerance,
            )

        allowed_set = {int(hour) for hour in allowed_utc_hours} if allowed_utc_hours else set()
        if allowed_set and utc_hour not in allowed_set:
            return MarketSessionInfo(
                category=info.category,
                symbol=info.symbol,
                state=info.state,
                is_tradable=False,
                current_session="OUTSIDE_ALLOWED_UTC_HOURS",
                reason=f"Hora UTC {utc_hour:02d}:00 fuera de horario permitido para {symbol}.",
                spread_multiplier_tolerance=info.spread_multiplier_tolerance,
            )

        return info

    @classmethod
    def _evaluate_base_session(
        cls,
        symbol: str,
        category: MarketCategory,
        dt: datetime | None = None,
    ) -> MarketSessionInfo:
        est = cls.get_est_time(dt)
        weekday = est.weekday()  # 0=Monday, 4=Friday, 5=Saturday, 6=Sunday
        hour = est.hour
        minute = est.minute
        time_float = hour + minute / 60.0

        # 1. Criptomonedas: 24/7 sin pausas de fin de semana ni rollover bancario
        if category == MarketCategory.CRYPTO:
            if 8 <= hour < 17:
                session = "NY_US_SESSION"
                state = MarketSessionState.OPEN_ACTIVE
            elif 20 <= hour <= 23 or 0 <= hour < 3:
                session = "ASIA_SESSION"
                state = MarketSessionState.OPEN_ACTIVE
            else:
                session = "OFF_PEAK_CRYPTO"
                state = MarketSessionState.OPEN_ACTIVE
            return MarketSessionInfo(
                category=category,
                symbol=symbol,
                state=state,
                is_tradable=True,
                current_session=session,
                reason="Crypto opera 24/7 con liquidez continua.",
            )

        # 2. Mercados Tradicionales: Cierre de Fin de Semana (Viernes 17:00 EST a Domingo 17:00 EST)
        if (weekday == 4 and time_float >= 17.0) or weekday == 5 or (weekday == 6 and time_float < 17.0):
            return MarketSessionInfo(
                category=category,
                symbol=symbol,
                state=MarketSessionState.CLOSED,
                is_tradable=False,
                current_session="WEEKEND_CLOSED",
                reason="Mercado tradicional cerrado por fin de semana.",
            )

        # 3. Rollover Bancario Diario / Receso (16:55 a 18:05 EST) para Forex, Índices, Energía
        if 16.95 <= time_float < 17.15 and category not in (MarketCategory.CRYPTO, MarketCategory.GOLD):
            return MarketSessionInfo(
                category=category,
                symbol=symbol,
                state=MarketSessionState.ROLLOVER_PAUSE,
                is_tradable=False,
                current_session="DAILY_ROLLOVER_SETTLEMENT",
                reason="Pausa de rollover diario interbancario: spreads muy elevados y receso de sesión.",
                spread_multiplier_tolerance=0.3,
            )

        # 4. Evaluación específica para ORO (XAUUSD)
        if category == MarketCategory.GOLD:
            # Londres: 03:00 - 11:30 EST | NY: 08:00 - 16:30 EST
            if (3.0 <= time_float < 11.5) or (8.0 <= time_float < 16.5):
                session = "LONDON_NY_GOLD_KILLZONE"
                state = MarketSessionState.OPEN_ACTIVE
                reason = "Alta liquidez y volumen institucional en metales preciosos."
            elif 18.5 <= time_float <= 23.9 or 0.0 <= time_float < 3.0:
                session = "ASIAN_GOLD_SESSION"
                state = MarketSessionState.OPEN_SLOW
                reason = "Sesión asiática: rango más estrecho y menor volumen en Oro."
            else:
                session = "GOLD_EXTENDED"
                state = MarketSessionState.OPEN_SLOW
                reason = "Horario de transición con volumen moderado."

            return MarketSessionInfo(
                category=category,
                symbol=symbol,
                state=state,
                is_tradable=True,
                current_session=session,
                reason=reason,
            )

        # 5. Evaluación para FOREX (EURUSD, USDJPY)
        if category == MarketCategory.FOREX:
            # Solapamiento Londres - Nueva York (Máxima liquidez): 08:00 - 12:00 EST
            if 8.0 <= time_float < 12.0:
                session = "LONDON_NY_OVERLAP"
                state = MarketSessionState.OPEN_ACTIVE
                reason = "Pico de volumen y mínimo spread interbancario."
            elif 3.0 <= time_float < 8.0:
                session = "LONDON_SESSION"
                state = MarketSessionState.OPEN_ACTIVE
                reason = "Sesión de Londres activa."
            elif 12.0 <= time_float < 16.5:
                session = "NY_AFTERNOON"
                state = MarketSessionState.OPEN_ACTIVE
                reason = "Sesión de Nueva York vespertina."
            elif 18.5 <= time_float <= 23.9 or 0.0 <= time_float < 3.0:
                session = "TOKYO_SYDNEY_SESSION"
                state = MarketSessionState.OPEN_SLOW
                reason = "Sesión asiática: baja volatilidad en pares mayores como EURUSD."
            else:
                session = "FOREX_TRANSITION"
                state = MarketSessionState.OPEN_SLOW
                reason = "Transición con volumen reducido."

            return MarketSessionInfo(
                category=category,
                symbol=symbol,
                state=state,
                is_tradable=True,
                current_session=session,
                reason=reason,
            )

        # 6. Evaluación para ÍNDICES (USTEC / Nasdaq) y ACCIONES CFD (NVDA, TSLA, etc.)
        if category in (MarketCategory.INDICES, MarketCategory.EQUITIES):
            # Bolsa Oficial Wall Street: 09:30 - 16:00 EST
            if 9.5 <= time_float < 16.0:
                session = "US_CASH_MARKET"
                state = MarketSessionState.OPEN_ACTIVE
                reason = "Mercado oficial de contado de Wall Street abierto (Máxima liquidez)."
            elif 4.0 <= time_float < 9.5:
                session = "PRE_MARKET_FUTURES"
                state = MarketSessionState.OPEN_ACTIVE
                reason = "Pre-market de futuros de índices."
            else:
                session = "AFTER_HOURS_FUTURES"
                state = MarketSessionState.OPEN_SLOW
                reason = "Futuros de índices en sesión extendida (Modo pruebas activo)."

            return MarketSessionInfo(
                category=category,
                symbol=symbol,
                state=state,
                is_tradable=True,  # Habilitado para pruebas
                current_session=session,
                reason=reason,
            )

        # 7. Evaluación para ENERGÍA (USOIL / Petróleo)
        if category == MarketCategory.ENERGY:
            if 8.0 <= time_float < 15.0:
                session = "US_ENERGY_PIT"
                state = MarketSessionState.OPEN_ACTIVE
                reason = "Sesión principal de negociación de commodities energéticos."
            elif 3.0 <= time_float < 8.0:
                session = "EUROPEAN_ENERGY"
                state = MarketSessionState.OPEN_SLOW
                reason = "Sesión europea de petróleo."
            else:
                session = "OFF_HOURS_ENERGY"
                state = MarketSessionState.OPEN_SLOW
                reason = "Sesión extendida de petróleo (Modo pruebas activo)."

            return MarketSessionInfo(
                category=category,
                symbol=symbol,
                state=state,
                is_tradable=True,  # Habilitado para pruebas
                current_session=session,
                reason=reason,
            )

        # General / Default
        return MarketSessionInfo(
            category=category,
            symbol=symbol,
            state=MarketSessionState.OPEN_ACTIVE,
            is_tradable=True,
            current_session="STANDARD_SESSION",
            reason="Horario de negociación estándar.",
        )
