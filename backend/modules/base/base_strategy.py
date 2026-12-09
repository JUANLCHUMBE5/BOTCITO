from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from numbers import Real
from typing import Any
import pandas as pd

from backend.modules.base.market_types import (
    MarketCategory,
    MarketAnalysisResult,
    MarketRiskParameters,
    MarketSessionInfo,
)
from backend.modules.base.market_session import MarketSessionManager


class BaseMarketStrategy(ABC):
    """Clase base abstracta para todas las estrategias de mercados modulares."""

    def __init__(self, symbol: str, category: MarketCategory, config: Any | None = None) -> None:
        self.symbol = symbol
        self.category = category
        self.config = config

    def _configured_utc_hours(self, key: str, method_name: str) -> list[int]:
        strategy = getattr(self.config, "strategy", None)
        if strategy is None:
            return []
        getter = getattr(strategy, method_name, None)
        if callable(getter):
            return list(getter(self.symbol))
        overrides = getattr(strategy, "symbol_overrides", {})
        if isinstance(overrides, dict):
            raw = overrides.get(self.symbol, {}).get(key)
            if isinstance(raw, (list, tuple, set)):
                return [
                    int(item)
                    for item in raw
                    if not isinstance(item, bool) and isinstance(item, int)
                ]
        return []

    def get_session_info(self, dt: datetime | None = None) -> MarketSessionInfo:
        """Determina la sesión de mercado, Killzone y si es apto para operar."""
        return MarketSessionManager.evaluate_session(
            self.symbol,
            self.category,
            dt,
            blocked_utc_hours=self._configured_utc_hours(
                "blocked_utc_hours", "blocked_utc_hours_for_symbol"
            ),
            allowed_utc_hours=self._configured_utc_hours(
                "allowed_utc_hours", "allowed_utc_hours_for_symbol"
            ),
        )

    @staticmethod
    def candle_time(candle: pd.Series) -> datetime:
        timestamp = candle.get("timestamp")
        if timestamp is None or pd.isna(timestamp):
            return datetime.now(timezone.utc)
        if isinstance(timestamp, Real):
            unit = "ms" if abs(timestamp) >= 1e11 else "s"
            return pd.to_datetime(timestamp, unit=unit, utc=True).to_pydatetime()
        return pd.to_datetime(timestamp, utc=True).to_pydatetime()

    def configured_trade_volume(self, default: float = 0.02) -> float:
        strategy = getattr(self.config, "strategy", None)
        overrides = getattr(strategy, "symbol_overrides", {})
        return float(overrides.get(self.symbol, {}).get("trade_volume_lots", default))

    def configured_fixed_stop_loss_pct(self, default: float) -> float:
        strategy = getattr(self.config, "strategy", None)
        overrides = getattr(strategy, "symbol_overrides", {})
        return float(overrides.get(self.symbol, {}).get("fixed_stop_loss_pct", default))

    @abstractmethod
    def get_risk_parameters(self) -> MarketRiskParameters:
        """Retorna los parámetros de riesgo y gestión monetaria calibrados para este mercado."""
        raise NotImplementedError

    @abstractmethod
    def analyze_market(
        self,
        live_candle: pd.Series,
        closed_df: pd.DataFrame,
        market_context: dict[str, Any],
        account_state: Any | None = None,
    ) -> MarketAnalysisResult:
        """Analiza la estructura técnica y genera la decisión de entrada adaptada a este activo."""
        raise NotImplementedError

    @abstractmethod
    def evaluate_exit(
        self,
        position: Any,
        current_price: float,
        current_candle: pd.Series,
        market_context: dict[str, Any],
    ) -> tuple[bool, str, float]:
        """Evalúa las condiciones de salida específicas para este mercado."""
        raise NotImplementedError
