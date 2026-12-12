from __future__ import annotations

from typing import Any

from backend.markets.base.base_strategy import BaseMarketStrategy
from backend.markets.base.market_types import MarketCategory
from backend.markets.metals.strategy import GoldMarketStrategy
from backend.markets.forex.strategy import ForexMarketStrategy
from backend.markets.crypto.strategy import CryptoMarketStrategy
from backend.markets.indices.strategy import IndicesMarketStrategy
from backend.markets.equities.strategy import EquitiesMarketStrategy
from backend.markets.energy.strategy import EnergyMarketStrategy


def detect_market_category(symbol: str) -> MarketCategory:
    """Clasifica un símbolo en su categoría de mercado correspondiente."""
    sym = symbol.upper()
    if "XAU" in sym or "GOLD" in sym or "XAG" in sym or "SILVER" in sym:
        return MarketCategory.GOLD
    elif any(k in sym for k in ("BTC", "ETH", "SOL", "XRP", "BNB", "ADA", "DOGE")):
        return MarketCategory.CRYPTO
    elif any(k in sym for k in ("EUR", "GBP", "JPY", "AUD", "CAD", "CHF", "NZD")) and not any(k in sym for k in ("BTC", "ETH", "SOL", "XRP")):
        return MarketCategory.FOREX
    elif any(k in sym for k in ("NVDA", "TSLA", "AAPL", "AMD", "MSFT", "AMZN", "GOOGL", "META")):
        return MarketCategory.EQUITIES
    elif any(k in sym for k in ("USTEC", "NAS", "US30", "US500", "SPX", "NDX", "DAX")):
        return MarketCategory.INDICES
    elif any(k in sym for k in ("OIL", "WTI", "BRENT", "NGAS")):
        return MarketCategory.ENERGY
    return MarketCategory.GENERAL


class MarketStrategyRegistry:
    """Registro y fábrica de estrategias especializadas por mercado."""

    _instances: dict[str, BaseMarketStrategy] = {}

    @classmethod
    def get_strategy(cls, symbol: str, config: Any | None = None) -> BaseMarketStrategy:
        existing = cls._instances.get(symbol)
        if existing is not None and existing.config is config:
            return existing

        category = detect_market_category(symbol)
        strategy: BaseMarketStrategy

        if category == MarketCategory.GOLD:
            strategy = GoldMarketStrategy(symbol=symbol, config=config)
        elif category == MarketCategory.FOREX:
            strategy = ForexMarketStrategy(symbol=symbol, config=config)
        elif category == MarketCategory.CRYPTO:
            strategy = CryptoMarketStrategy(symbol=symbol, config=config)
        elif category == MarketCategory.INDICES:
            strategy = IndicesMarketStrategy(symbol=symbol, config=config)
        elif category == MarketCategory.EQUITIES:
            strategy = EquitiesMarketStrategy(symbol=symbol, config=config)
        elif category == MarketCategory.ENERGY:
            strategy = EnergyMarketStrategy(symbol=symbol, config=config)
        else:
            # Fallback a Forex/General
            strategy = ForexMarketStrategy(symbol=symbol, config=config)

        cls._instances[symbol] = strategy
        return strategy

    @classmethod
    def clear(cls) -> None:
        cls._instances.clear()
