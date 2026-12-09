"""Data Transfer Objects for Market data."""

from __future__ import annotations

from pydantic import BaseModel


class CandleDTO(BaseModel):
    time: int | str
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0


class TickerDTO(BaseModel):
    symbol: str
    bid: float
    ask: float
    last: float
    spread: float = 0.0
    time: int | str | None = None


class SymbolListDTO(BaseModel):
    symbols: list[str]
    exchange: str
