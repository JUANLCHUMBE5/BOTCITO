from __future__ import annotations

from contextlib import AbstractContextManager, nullcontext
from datetime import datetime, timedelta, timezone
import json
import logging
import math
import time
from typing import Any, Callable
import pandas as pd

from backend.config.config import AccountConfig, AppConfig
from backend.config.config import uses_mt5_orders
from backend.execution.exchange_client import ExchangeClient, UnconfirmedOrderError
from backend.config.formatters import display_currency_value
from backend.services.notifier import TelegramNotifier
from backend.storage.models import Position
from backend.risk.risk import AccountState, calculate_potential_loss
from backend.risk.adaptive_risk_reward import AdaptiveRiskRewardEngine, RiskRewardRequest
from backend.risk.adaptive_position_scaling import AdaptivePositionScalingEngine, PositionScalingRequest
from backend.v3.prospective_trace import ProspectiveTraceStore, TraceMode
from backend.storage.storage import Storage
from backend.risk.strategy import MomentumStrategy
from backend.intelligence.automatic_llm import entry_plans_match
from backend.markets.base.market_types import MarketCategory
from backend.markets.forex.risk_profile import ForexRiskProfile
from backend.markets.registry import detect_market_category


class OrderCloseMixin:
    def preview_fixed_lot_capacity(
        self,
        direction: str,
        entry_price: float,
        state: AccountState,
    ) -> tuple[bool, str, dict[str, float]]:
        """Comprueba el lote PAPER experimental antes de reservar la señal global."""
        configured_lot = self.app_config.strategy.value_for_symbol(
            self.symbol,
            "trade_volume_lots",
            self.app_config.mt5.trade_volume_lots,
        )
        quantity = self.client.normalize_amount(self.symbol, configured_lot)
        spec = self.client.get_symbol_spec(self.symbol)
        configured_min_lot = float(
            self.app_config.strategy.value_for_symbol(self.symbol, "min_trade_volume_lots", 0.0)
        )
        minimum = max(float(spec.get("volume_min", 0.0)), configured_min_lot)
        free_balance = max(0.0, state.paper_balance_usdt)
        if quantity < minimum or abs(quantity - configured_lot) > 1e-9:
            details = {"quantity": quantity, "required": 0.0, "free": free_balance}
            return False, f"lote fijo {configured_lot:.4f} no admitido (mínimo {minimum:.4f})", details

        contract_size = self.client.get_contract_size(self.symbol)
        margin = self.client.calculate_margin(
            self.symbol,
            direction,
            quantity,
            entry_price,
        )
        fee_rate = self.app_config.strategy.value_for_symbol(
            self.symbol,
            "open_fee_rate",
            self.app_config.strategy.open_fee_rate,
        )
        fee = quantity * contract_size * entry_price * fee_rate
        required = margin + fee
        details = {
            "quantity": quantity,
            "margin": margin,
            "fee": fee,
            "required": required,
            "free": free_balance,
        }
        if required > free_balance * 0.95:
            return (
                False,
                f"margen insuficiente para lote fijo {configured_lot:.2f}: requiere {required:.2f} USD, libre {free_balance:.2f} USD",
                details,
            )
        return True, "capacidad disponible", details

    def close_position_quantity(
        self,
        position: Position,
        price: float,
        quantity: float,
        reason: str,
        state: AccountState,
        *,
        broker_close: dict[str, Any] | None = None,
        account_lock: AbstractContextManager[Any] | None = None,
        partial_breakeven_price: float | None = None,
    ) -> float:
        quantity = min(quantity, position.quantity)
        mt5_mode = uses_mt5_orders(self.app_config.trading_mode)
        partial_tp = reason.startswith(("partial_tp_ladder", "short_partial_tp_ladder"))
        if mt5_mode and broker_close is None:
            spec = self.client.get_symbol_spec(self.symbol)
            vol_min = float(spec.get("volume_min", 0.01) or 0.01)
            norm_qty = self.client.normalize_amount(self.symbol, quantity)
            remainder = position.quantity - norm_qty
            if partial_tp and (norm_qty < vol_min - 1e-9 or remainder < vol_min - 1e-9):
                self.logger.info(
                    "Parcial omitido en %s: cierre %.4f, remanente %.4f, mínimo %.4f.",
                    self.symbol, norm_qty, remainder, vol_min,
                )
                return 0.0
            if norm_qty < vol_min or (0 < remainder < vol_min - 1e-9):
                quantity = position.quantity
            else:
                quantity = norm_qty
        contract_size = self.client.get_contract_size(self.symbol)
        order_id = None
        order = None

        if mt5_mode and broker_close is None:
            ticket = str(position.entry_order_id or "")
            if (
                reason in {"exchange_desync_closed", "mt5_stop_loss", "mt5_take_profit", "mt5_stop_out"}
                or ticket in self.unconfirmed_close_tickets
            ):
                return 0.0
            params = {"reduceOnly": True, "position": position.entry_order_id}
            if partial_tp:
                params["partial_tp"] = True
            try:
                if position.side == "SHORT":
                    order = self.client.create_market_buy(self.symbol, quantity, params=params)
                else:
                    order = self.client.create_market_sell(self.symbol, quantity, params=params)
                order_id = str(order.get("id", ""))
                filled_quantity = float(order.get("volume") or 0.0)
                if filled_quantity > 0:
                    quantity = min(quantity, filled_quantity)
                    price = float(order.get("price") or price)
                else:
                    self.logger.info("Posición %s ya no existe en MT5 (posiblemente cerrada en terminal). Sincronizando estado local.", self.symbol)
            except Exception as exc:
                if isinstance(exc, UnconfirmedOrderError):
                    self.unconfirmed_close_tickets.add(ticket)
                self.logger.warning("No se pudo cerrar la posición en MT5 %s: %s. Se conserva el estado local abierto.", self.symbol, exc)
                return 0.0
            if order is None or float(order.get("volume") or 0.0) <= 0.0:
                self.logger.warning("MT5 no confirmó volumen cerrado para %s; se conserva el estado local abierto.", self.symbol)
                return 0.0
            # The symbol trader owns this position. Wait for deal history
            # before acquiring the shared account lock for settlement.
            if order.get("pnl") is None:
                time.sleep(0.5)
        elif broker_close is not None:
            self.unconfirmed_close_tickets.discard(str(position.entry_order_id or ""))
            order_id = str(broker_close["id"])
            price = float(broker_close["price"])
        else:
            order_id = f"paper_close_{self.symbol}_{int(time.time() * 1000)}"

        broker_pnl: float | None = float(broker_close["pnl"]) if broker_close is not None else None
        broker_pnl_is_lifecycle_total = broker_close is not None
        if uses_mt5_orders(self.app_config.trading_mode) and order is not None and order.get("pnl") is not None:
            broker_pnl = float(order["pnl"])
        if uses_mt5_orders(self.app_config.trading_mode) and broker_pnl is None:
            realized_lookup = getattr(self.client, "get_position_realized_pnl", None)
            if callable(realized_lookup):
                try:
                    realized_value = realized_lookup(position.entry_order_id)
                    if realized_value is not None:
                        broker_pnl = float(realized_value)
                        broker_pnl_is_lifecycle_total = True
                except Exception as exc:
                    self.logger.warning(
                        "No se pudo consultar PnL realizado de %s: %s",
                        self.symbol,
                        exc,
                    )

        # Reconciliation supplies broker_close under the caller's existing lock.
        with account_lock if account_lock is not None else nullcontext():
            return self._apply_position_close(
                position, price, quantity, reason, state,
                order_id=order_id, contract_size=contract_size,
                broker_pnl=broker_pnl, broker_pnl_is_lifecycle_total=broker_pnl_is_lifecycle_total,
                partial_breakeven_price=partial_breakeven_price,
            )

    def _apply_position_close(
        self,
        position: Position,
        price: float,
        quantity: float,
        reason: str,
        state: AccountState,
        *,
        order_id: str,
        contract_size: float,
        broker_pnl: float | None,
        broker_pnl_is_lifecycle_total: bool,
        partial_breakeven_price: float | None,
    ) -> float:
        mt5_mode = uses_mt5_orders(self.app_config.trading_mode)
        partial_tp = reason.startswith(("partial_tp_ladder", "short_partial_tp_ladder"))
        release_ratio = quantity / max(position.quantity, 1e-9)
        cost_released = position.cost_usdt * release_ratio
        margin_released = position.margin_used_usdt * release_ratio
        gross_proceeds = price * quantity * contract_size
        fee_rate = self.app_config.strategy.value_for_symbol(
            self.symbol,
            "open_fee_rate",
            self.app_config.strategy.open_fee_rate,
        )
        sell_fee = gross_proceeds * fee_rate
        pnl = (
            gross_proceeds - sell_fee - cost_released
            if position.side == "LONG"
            else cost_released - gross_proceeds - sell_fee
        )
        if "JPY" in self.symbol.upper() and price > 0:
            pnl /= price
        if broker_pnl is not None:
            pnl = (
                broker_pnl - position.realized_pnl
                if broker_pnl_is_lifecycle_total
                else broker_pnl
            )

        if not uses_mt5_orders(self.app_config.trading_mode):
            if position.side == "LONG":
                state.paper_xrp_balance = max(0.0, state.paper_xrp_balance - quantity)
            else:
                state.paper_xrp_balance = min(0.0, state.paper_xrp_balance + quantity)
            state.paper_balance_usdt += max(0.0, margin_released + pnl)
            state.wallet_total_usdt = max(0.0, state.wallet_total_usdt + pnl)
        state.daily_realized_pnl += pnl
        pnl_pct = (pnl / margin_released * 100) if margin_released > 0 else 0.0

        position.cost_usdt = max(0.0, position.cost_usdt - cost_released)
        position.margin_used_usdt = max(0.0, position.margin_used_usdt - margin_released)
        pre_close_qty = position.quantity
        position.quantity = max(0.0, position.quantity - quantity)
        position.realized_pnl += pnl
        # Tras un cierre parcial el pico favorable (denominado en USD sobre el
        # volumen total) debe reescalarse a la fracción remanente; si no, el
        # profit lock compararía un pico inflado contra un PnL ya reducido.
        if 0.0 < position.quantity < pre_close_qty - 1e-12 and getattr(position, "favorable_peak_pnl_usd", 0.0) > 0:
            position.favorable_peak_pnl_usd *= position.quantity / pre_close_qty
        if reason.startswith("ladder_take_profit_"):
            position.ladder_step += 1

        experiment_setup = ""
        if str(position.entry_order_id or "").startswith("paper-experiment:"):
            parts = str(position.entry_order_id).split(":")
            experiment_setup = parts[1] if len(parts) > 1 else ""

        self.storage.save_trade(
            account_name=self.account_name,
            symbol=self.symbol,
            side="CLOSE_SHORT" if position.side == "SHORT" else "CLOSE_LONG",
            quantity=quantity,
            price=price,
            reason=reason,
            mode=self.app_config.trading_mode,
            order_id=order_id,
            position_id=position.entry_order_id,
            parent_ticket=position.entry_order_id,
            deal_id=order_id,
            context_json=json.dumps({
                "reason": reason,
                "pnl": round(pnl, 4),
                "experiment_setup": experiment_setup,
                "position_id": position.entry_order_id,
            }),
            pnl=pnl,
        )

        if position.quantity <= 1e-12:
            self.storage.close_position(
                self.account_name, self.symbol, entry_order_id=position.entry_order_id, mode=position.mode,
            )
            total_pnl = position.realized_pnl
            cooldown_key = (
                "loss_reentry_cooldown_minutes"
                if total_pnl < 0
                else "reentry_cooldown_minutes"
            )
            default_cd = (
                getattr(self.app_config.strategy, "loss_reentry_cooldown_minutes", 5.0)
                if total_pnl < 0
                else getattr(self.app_config.strategy, "reentry_cooldown_minutes", 2.0)
            )
            reentry_minutes = self.app_config.strategy.value_for_symbol(
                self.symbol,
                cooldown_key,
                default_cd or 5.0,
            )
            if reentry_minutes > 0:
                state.symbol_block_until[self.symbol] = datetime.now(timezone.utc) + timedelta(
                    minutes=reentry_minutes
                )
            total_margin = position.margin_used_usdt + margin_released
            total_pnl_pct = total_pnl / max(total_margin, 1e-9) * 100
            if total_pnl > 0 and (
                total_pnl >= self.app_config.post_profit_min_pnl_usdt
                or total_pnl_pct >= self.app_config.post_profit_min_pnl_pct
            ):
                state.post_profit_cooldown_until = datetime.now(timezone.utc) + timedelta(
                    minutes=self.app_config.post_profit_cooldown_minutes
                )
            elif total_pnl < 0:
                state.post_loss_cooldown_until = datetime.now(timezone.utc) + timedelta(
                    minutes=self.app_config.post_loss_cooldown_minutes
                )
            if self.trade_outcome_callback is not None:
                try:
                    callback_reason = reason
                    if reason == "exchange_desync_closed" and broker_pnl is not None:
                        callback_reason = "exchange_desync_closed_verified"
                    self.trade_outcome_callback(position, total_pnl, callback_reason)
                except Exception as exc:
                    self.logger.warning(
                        "No se pudo registrar el desenlace adaptativo de %s: %s",
                        self.symbol,
                        exc,
                    )
        else:
            if partial_tp and partial_breakeven_price is not None:
                position.ladder_step += 1
                try:
                    if mt5_mode:
                        updated = self.client.modify_position_stops(
                            position.entry_order_id, position.symbol,
                            partial_breakeven_price, position.take_profit_price,
                        )
                        if updated is False:
                            raise RuntimeError("MT5 aplazó la actualización de SL/TP")
                    position.stop_loss_price = partial_breakeven_price
                    position.breakeven_armed = True
                except Exception as exc:
                    self.logger.warning("Breakeven pendiente en %s tras el cierre parcial: %s", self.symbol, exc)
            self.storage.upsert_position(position)

        if self.app_config.telegram.notify_sells and self.notifier is not None:
            pnl_emoji = "✅ GANANCIA" if pnl >= 0 else "❌ PÉRDIDA"
            dec = 2 if price > 100 else 5
            reason_map = {
                "exchange_desync_closed": "SL / Trailing en MT5",
                "mt5_stop_loss": "Stop Loss (MT5)",
                "mt5_take_profit": "Take Profit (MT5)",
                "mt5_stop_out": "Stop Out (MT5)",
                "partial_tp_ladder_1": "Cierre parcial 50% (TP1)",
                "profit_lock_giveback": "Candado de ganancia",
                "trailing_stop": "Trailing Stop",
                "short_trailing_stop": "Trailing Stop",
                "breakeven_stop": "Break-Even",
                "short_breakeven_stop": "Break-Even",
                "stop_loss_initial": "Stop Loss",
                "short_stop_loss_initial": "Stop Loss",
            }
            motivo_es = reason_map.get(reason, "Cambio de estructura" if "structural" in reason else reason)
            sign_str = "+" if pnl >= 0 else ""
            soles = pnl * self.app_config.quote_to_display_rate
            soles_sign = "+" if soles >= 0 else ""
            self.notifier.send_lines(
                f"{pnl_emoji} {self.symbol} ({position.side} · {quantity:g} lotes)",
                f"Resultado: {sign_str}${pnl:.2f} USD ({soles_sign}{self.app_config.display_currency} {soles:.2f})",
                f"Salida: {price:.{dec}f} | Motivo: {motivo_es}",
            )
        return pnl

__all__ = ["OrderCloseMixin"]
