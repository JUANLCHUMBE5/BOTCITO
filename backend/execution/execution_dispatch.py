"""OrderExecutor dispatch mixin: envío de la orden de entrada (MT5 o PAPER)."""

from __future__ import annotations

import math
import time
from typing import Any

from backend.config.config import uses_mt5_orders
from backend.execution.exchange_client import UnconfirmedOrderError
from backend.risk.risk import AccountState
from backend.v3.prospective_trace import ProspectiveTraceStore


class EntryDispatchMixin:
    def _dispatch_entry_order(
        self,
        *,
        direction: str,
        quantity: float,
        entry_price: float,
        sl_price: float,
        tp_price: float,
        contract_size: float,
        leverage: float,
        fee_rate: float,
        margin_to_use: float,
        open_fee: float,
        trade_cost: float,
        effective_leverage: float,
        state: AccountState,
        preview_only: bool,
        _trace_decision_id: Any,
    ) -> tuple[str, float, float, float, float, float, float] | None:
        """Envía la orden (MT5 real o PAPER) y devuelve los valores efectivos.

        Devuelve None si la orden fue rechazada (los errores ya quedan
        registrados en self.last_execution_error / execution_retry_*).
        """
        order_id = None
        if uses_mt5_orders(self.app_config.trading_mode):
            market_ok, market_reason = self.client.validate_symbol_market(self.symbol)
            if not market_ok:
                self.last_execution_error = market_reason
                self.logger.warning("Entrada bloqueada en %s: %s", self.symbol, market_reason)
                return None
            self.logger.info(
                "FixedLot | symbol=%s lot=%.2f",
                self.symbol,
                quantity,
            )
            params = {"sl": sl_price, "tp": tp_price, "reason": f"bot_{direction.lower()}"}
            try:
                if direction == "SHORT":
                    order = self.client.create_market_sell(self.symbol, quantity, params=params)
                else:
                    order = self.client.create_market_buy(self.symbol, quantity, params=params)
            except Exception as exc:
                self.last_execution_error = str(exc)
                if isinstance(exc, UnconfirmedOrderError):
                    self.execution_retry_after = math.inf
                    self.execution_retry_reason = str(exc)
                    self.logger.error("Orden de %s pendiente de conciliación: %s", self.symbol, exc)
                elif "10027" in str(exc) or "AutoTrading disabled" in str(exc):
                    self.logger.warning("Esperando activación de Algo Trading en MetaTrader 5 para abrir %s...", self.symbol)
                elif "10019" in str(exc) or "no money" in str(exc).lower():
                    self.execution_retry_after = time.monotonic() + 300.0
                    self.execution_retry_reason = "MT5 rechazó la orden por margen insuficiente; reintento en 5 minutos"
                    self.logger.error("%s en %s; símbolo en pausa durante 5 minutos", self.execution_retry_reason, self.symbol)
                else:
                    self.logger.error("No se pudo ejecutar orden real en %s: %s", self.symbol, exc)
                return None
            self.logger.info(
                "FixedLot | symbol=%s lot=%.2f",
                self.symbol,
                quantity,
            )
            order_id = str(order.get("position_id") or order.get("id") or "")
            if not order_id or order_id == "0":
                self.execution_retry_after = math.inf
                self.execution_retry_reason = "MT5 reportó una orden sin ticket de posición."
                self.last_execution_error = self.execution_retry_reason
                return None
            self.logger.info(
                "FixedLot | symbol=%s lot=%.2f",
                self.symbol,
                quantity,
            )
            entry_price = float(order.get("price") or entry_price)
            quantity = float(order.get("volume") or quantity)
            trade_cost = quantity * contract_size * entry_price
            margin_to_use = self.client.calculate_margin(
                self.symbol,
                direction,
                quantity,
                entry_price,
            )
            open_fee = trade_cost * fee_rate
            effective_leverage = trade_cost / margin_to_use if margin_to_use > 0 else leverage
            if not preview_only and _trace_decision_id:
                _link_store = None
                try:
                    _link_ord_id = str(order.get("id") or order_id)
                    _link_deal_id = str(order.get("deal_id") or _link_ord_id)
                    _link_store = ProspectiveTraceStore(db_path="data/prospective_trace.db")
                    _link_store.link_order(
                        _trace_decision_id,
                        _link_ord_id,
                        order_sent=True,
                        volume_lots=float(quantity),
                    )
                    _link_store.link_deal(
                        order_id=_link_ord_id,
                        deal_id=_link_deal_id,
                        entry_type="IN",
                        volume=float(quantity),
                        price=float(entry_price),
                        position_id=str(order_id),
                    )
                except Exception as exc:
                    self.logger.warning("ProspectiveTraceStore link_deal error (%s): %s", self.symbol, exc)
                finally:
                    if _link_store is not None:
                        try:
                            _link_store.close()
                        except Exception:
                            pass
        else:
            total_debit = margin_to_use + open_fee
            state.paper_balance_usdt -= total_debit
            state.wallet_total_usdt = max(0.0, state.wallet_total_usdt - open_fee)
            state.paper_xrp_balance += quantity if direction == "LONG" else -quantity
            state.daily_realized_pnl -= open_fee
            order_id = f"paper_{self.symbol}_{direction}_{int(time.time() * 1000)}"
        return (
            order_id,
            entry_price,
            quantity,
            trade_cost,
            margin_to_use,
            open_fee,
            effective_leverage,
        )

__all__ = ["EntryDispatchMixin"]
