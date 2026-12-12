from __future__ import annotations

from typing import Any

from backend.markets.base.market_types import MarketCategory, MarketRiskParameters
from backend.markets.indices.strategy import IndicesMarketStrategy
from backend.markets.equities.risk_profile import EquitiesRiskProfile


_EQUITY_LABELS = {
    "NVDA": "NVDA (NVIDIA)",
    "TSLA": "TSLA (Tesla)",
    "AAPL": "AAPL (Apple)",
    "AMD": "AMD",
    "MSFT": "MSFT (Microsoft)",
    "AMZN": "AMZN (Amazon)",
    "GOOGL": "GOOGL (Alphabet)",
    "META": "META (Meta)",
}


class EquitiesMarketStrategy(IndicesMarketStrategy):
    """Estrategia ORB / impulso institucional adaptada a acciones CFD (NVDAm, TSLAm, AAPLm, AMDm).

    Reutiliza la lógica de IndicesMarketStrategy (misma ventana de contado US y
    misma mecánica de setups) pero con categoría EQUITIES y su propio perfil de riesgo.
    """

    def __init__(self, symbol: str = "NVDAm", config: Any | None = None) -> None:
        super().__init__(symbol=symbol, config=config)
        self.category = MarketCategory.EQUITIES

    def get_risk_parameters(self) -> MarketRiskParameters:
        trade_volume = self.configured_trade_volume()
        return EquitiesRiskProfile.get_parameters(self.symbol, trade_volume)

    def _symbol_label_and_prefix(self) -> tuple[str, str]:
        sym_upper = self.symbol.upper()
        for ticker, label in _EQUITY_LABELS.items():
            if ticker in sym_upper:
                return label, ticker.lower()
        # Fallback genérico: usa el símbolo limpio como prefijo de setup
        base = "".join(ch for ch in sym_upper if ch.isalpha())
        return f"{self.symbol} (Stock CFD)", base.lower()
