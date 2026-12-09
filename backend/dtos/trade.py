"""Data Transfer Objects for Positions and Trades."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel


class PositionDTO(BaseModel):
    account_name: str
    symbol: str
    side: Literal["LONG", "SHORT"]
    volume_lots: float
    entry_price: float
    current_price: float = 0.0
    stop_loss_price: float = 0.0
    take_profit_price: float = 0.0
    unrealized_pnl: float = 0.0
    unrealized_pnl_pct: float = 0.0
    entry_order_id: str | None = None
    created_at: str | None = None


class TradeRecordDTO(BaseModel):
    id: str | int | None = None
    account_name: str
    symbol: str
    side: Literal["BUY", "SELL", "LONG", "SHORT"]
    volume: float
    entry_price: float
    exit_price: float
    pnl: float
    pnl_pct: float = 0.0
    closed_at: str | None = None
    exit_reason: str | None = None
