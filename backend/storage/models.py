from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Position:
    account_name: str
    symbol: str
    quantity: float
    initial_quantity: float
    entry_price: float
    cost_usdt: float
    stop_loss_price: float
    take_profit_price: float
    mode: str
    side: str = "LONG"
    leverage: float = 1.0
    margin_used_usdt: float = 0.0
    liquidation_price: float = 0.0
    highest_price: float = 0.0
    trailing_stop_price: float = 0.0
    breakeven_armed: bool = False
    favorable_peak_pnl_usd: float = 0.0
    favorable_peak_at: str | None = None
    profit_lock_armed: bool = False
    ladder_step: int = 0
    realized_pnl: float = 0.0
    opened_at: str | None = None
    last_funding_at: str | None = None
    status: str = "OPEN"
    entry_order_id: str | None = None
    macro_aligned: bool = False
    setup_name: str | None = None
    entry_reason: str | None = None
    institutional_setup_id: str | None = None
    invalidation_price: float | None = None
    initial_stop_loss_price: float = 0.0
    mae_usd: float | None = None
