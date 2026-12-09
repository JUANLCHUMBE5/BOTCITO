from __future__ import annotations

import logging
from typing import Any
import pandas as pd

from backend.execution.exchange_client import ExchangeClient
from backend.storage.models import Position
from backend.risk.risk import AccountState
from backend.storage.storage import Storage


def restore_untracked_exchange_position(
    symbol: str,
    account_name: str,
    trading_mode: str,
    exchange_position: dict[str, Any] | None,
    client: ExchangeClient,
    storage: Storage,
    row: pd.Series,
    logger: logging.Logger,
) -> Position | None:
    if trading_mode not in {"live", "real", "demo"} or not exchange_position:
        return None
    qty = abs(float(exchange_position.get("contracts", 0.0)))
    if qty <= 1e-9:
        return None

    entry_p = float(exchange_position.get("entryPrice") or exchange_position.get("entry_price") or row["close"])
    lev = client.get_account_leverage()
    cost = qty * client.get_contract_size(symbol) * entry_p
    margin_used = cost / lev if lev > 0 else cost

    side = str(exchange_position.get("side", "LONG")).upper()
    sl_p = float(exchange_position.get("stopLoss") or exchange_position.get("sl") or 0.0)
    tp_p = float(exchange_position.get("takeProfit") or exchange_position.get("tp") or 0.0)

    pos = Position(
        account_name=account_name,
        symbol=symbol,
        quantity=qty,
        initial_quantity=qty,
        entry_price=entry_p,
        cost_usdt=cost,
        stop_loss_price=sl_p if sl_p > 0 else entry_p * (1.01 if side == "SHORT" else 0.99),
        take_profit_price=tp_p,
        mode=trading_mode,
        side=side,
        leverage=lev,
        margin_used_usdt=margin_used,
        highest_price=float(row.get("close", entry_p)),
        trailing_stop_price=(
            sl_p
            if (sl_p > 0 and ((sl_p >= entry_p) if side == "LONG" else (sl_p <= entry_p)))
            else 0.0
        ),
        breakeven_armed=bool((sl_p >= entry_p) if side == "LONG" else (0 < sl_p <= entry_p)),
        ladder_step=0,
        realized_pnl=0.0,
        opened_at=pd.Timestamp.now("UTC").isoformat(),
        last_funding_at=None,
        status="OPEN",
        entry_order_id=str(exchange_position.get("id", "")),
        macro_aligned=False,
    )
    storage.upsert_position(pos)
    logger.info("Restaurada posición externa de MT5 para %s: %s %.4f @ %.4f", account_name, side, qty, entry_p)
    return pos


def reconcile_exchange_position(
    position: Position,
    exchange_position: dict[str, Any] | None,
    trading_mode: str,
    close_price: float,
    storage: Storage,
    state: AccountState,
    executor: Any,
    logger: logging.Logger,
) -> Position | None:
    if trading_mode not in {"live", "real", "demo"}:
        return position

    if not exchange_position:
        if not str(position.entry_order_id or "").isdigit():
            return position
        close = executor.client.get_position_close_summary(
            position.entry_order_id, position.initial_quantity or position.quantity,
        )
        if close is None:
            return position
        close_reason = str(close.get("close_reason") or "exchange_desync_closed")
        executor.close_position_quantity(
            position, close_price, position.quantity, close_reason, state, broker_close=close,
        )
        return None if position.quantity <= 1e-12 else position

    remote_qty = abs(float(exchange_position.get("contracts", 0.0)))
    if remote_qty < position.quantity * 0.99:
        diff = position.quantity - remote_qty
        logger.info("Ajustando cantidad por cierre externo parcial: -%.4f", diff)
        remaining_ratio = remote_qty / position.quantity
        position.cost_usdt *= remaining_ratio
        position.margin_used_usdt *= remaining_ratio
        position.quantity = remote_qty
        storage.upsert_position(position)
    return position
