from __future__ import annotations

import json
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
    # Recuperar el setup original desde el historial de entradas: sin él una
    # posición swing restaurada perdería su gestión por múltiplos de R.
    recovered_setup = ""
    entry_qty = 0.0
    entry_opened_at = None
    initial_sl = 0.0
    partial_already_done = False
    try:
        entry_trade = storage.get_entry_trade_for_order(
            account_name, symbol, str(exchange_position.get("id", "")), mode=trading_mode,
        )
        if entry_trade:
            ctx_raw = entry_trade.get("context_json") or "{}"
            try:
                ctx = json.loads(str(ctx_raw))
            except (TypeError, ValueError, json.JSONDecodeError) as exc:
                logger.warning("Contexto de entrada ilegible para %s %s: %s", account_name, symbol, exc)
                ctx = {}
            try:
                entry_qty = float(entry_trade.get("quantity") or 0.0)
            except (TypeError, ValueError) as exc:
                logger.warning("Cantidad de entrada inválida para %s %s: %s", account_name, symbol, exc)
                entry_qty = 0.0
            entry_opened_at = entry_trade.get("created_at") or None
            try:
                initial_sl = float(ctx.get("initial_stop_loss") or 0.0)
            except (TypeError, ValueError) as exc:
                logger.warning("SL inicial inválido para %s %s: %s", account_name, symbol, exc)
                initial_sl = 0.0
            # Prioridad: experiment_setup estructurado; luego reason/confidence.
            cand = str(ctx.get("experiment_setup") or "")
            reason = str(entry_trade.get("reason") or "")
            for token in (cand, reason, str(ctx.get("confidence") or "")):
                if "swing" in token:
                    recovered_setup = token.split(":")[-1].strip() or token
                    break
            if "swing" in recovered_setup:
                has_partial_lookup = getattr(storage, "has_close_trade_reason", None)
                if callable(has_partial_lookup):
                    try:
                        partial_already_done = bool(has_partial_lookup(
                            account_name, symbol, str(exchange_position.get("id", "")),
                            "partial_tp_ladder_swing%", mode=trading_mode,
                        ))
                    except Exception as exc:
                        logger.warning("No se pudo verificar parcial swing en %s %s: %s", account_name, symbol, exc)
    except Exception as exc:
        logger.warning("No se pudo recuperar setup de entrada para %s %s: %s", account_name, symbol, exc)
        recovered_setup = ""
    if entry_opened_at:
        pos.opened_at = str(entry_opened_at)
    if initial_sl > 0:
        pos.initial_stop_loss_price = initial_sl
    if entry_qty > 0:
        pos.initial_quantity = entry_qty
    if recovered_setup:
        pos.setup_name = recovered_setup
        pos.entry_reason = f"restored_external:{recovered_setup}"
        if "swing" in recovered_setup:
            if partial_already_done:
                pos.ladder_step = 1
            elif entry_qty > 0:
                pos.ladder_step = 1 if qty < entry_qty * 0.9 else 0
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
    if remote_qty < position.quantity - 1e-9:
        # MT5 reports cumulative PnL. Require enough confirmed exit volume
        # before booking the delta, including any earlier partial fills.
        initial_qty = max(position.initial_quantity or 0.0, position.quantity)
        close = executor.client.get_position_close_summary(
            position.entry_order_id, initial_qty - remote_qty,
        )
        if close is None:
            logger.warning("Cierre parcial pendiente de historial MT5: %s", position.entry_order_id)
            return position
        executor.close_position_quantity(
            position, close_price, position.quantity - remote_qty,
            "external_partial_close", state, broker_close=close,
        )
        if position.quantity <= 1e-12:
            return None
    return position
