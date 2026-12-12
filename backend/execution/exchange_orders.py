"""ExchangeClient order-execution mixin: market orders, stops, closes, PnL."""

from __future__ import annotations

import math
import time
from typing import Any

from backend.config.config import uses_mt5_orders
from backend.execution.exchange_client_common import (
    MAX_EXECUTABLE_TICK_AGE_SECONDS,
    UnconfirmedOrderError,
    mt5,
)


class OrderExecutionMixin:
    def _execute_order(
        self,
        symbol: str,
        volume: float,
        order_type: int,
        params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if not uses_mt5_orders(self.app_config.trading_mode):
            raise RuntimeError("En modo PAPER se simulan órdenes; no se permite enviar a MT5.")
        if mt5 is None:
            raise RuntimeError("No se puede enviar la orden: biblioteca MetaTrader5 no disponible.")
        account_ok, account_reason = self.verify_mt5_account()
        if not account_ok:
            raise RuntimeError(f"No se envía orden a MT5: {account_reason}")
        params = params or {}
        tick = mt5.symbol_info_tick(symbol)
        if tick is None:
            raise RuntimeError(f"No se pudo obtener el tick para {symbol}")

        price = tick.ask if order_type == mt5.ORDER_TYPE_BUY else tick.bid
        is_close = bool(params.get("reduceOnly"))
        if not is_close:
            tick_time_ms = int(
                getattr(tick, "time_msc", 0)
                or (float(getattr(tick, "time", 0) or 0) * 1000)
            )
            age_seconds = (time.time() * 1000 - tick_time_ms) / 1000 if tick_time_ms else float("inf")
            if age_seconds > MAX_EXECUTABLE_TICK_AGE_SECONDS:
                raise RuntimeError(
                    f"No se envía entrada para {symbol}: tick atrasado ({age_seconds:.1f}s)."
                )

        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": float(volume),
            "type": order_type,
            "price": float(price),
            "deviation": 20,
            "magic": int(params.get("magic", self.app_config.mt5.magic_number)),
            "comment": str(
                params.get(
                    "comment",
                    f"{self.app_config.mt5.managed_comment}:{params.get('reason', 'bot_trade')}",
                )
            )[:31],
            "type_time": mt5.ORDER_TIME_GTC,
        }

        if is_close:
            ticket = int(params.get("position") or 0)
            if ticket <= 0:
                raise ValueError("El cierre MT5 requiere un ticket de posición válido.")
            positions = mt5.positions_get(ticket=ticket)
            if positions is None:
                self._raise_mt5_read_error(f"posición {ticket}")
            expected_type = mt5.POSITION_TYPE_SELL if order_type == mt5.ORDER_TYPE_BUY else mt5.POSITION_TYPE_BUY
            position = next(
                (p for p in positions if p.ticket == ticket and p.symbol == symbol and p.type == expected_type),
                None,
            )
            if position is None:
                raise RuntimeError(f"El ticket {ticket} no corresponde a una posición cerrable en {symbol}.")
            request["position"] = ticket
            request["volume"] = min(float(volume), float(position.volume))

        sym_info = mt5.symbol_info(symbol)
        if is_close and params.get("partial_tp"):
            volume_min = float(getattr(sym_info, "volume_min", 0.01) or 0.01)
            if float(volume) < volume_min - 1e-9 or float(position.volume) - float(volume) < volume_min - 1e-9:
                raise ValueError(f"El volumen actual del ticket {ticket} no admite el cierre parcial.")
        digits = getattr(sym_info, "digits", 2)
        point = getattr(sym_info, "point", 0.01)
        stops_level = getattr(sym_info, "trade_stops_level", getattr(sym_info, "stops_level", 0))
        min_distance = max(float(stops_level or 0) * point, point * 10)
        request["price"] = round(float(price), digits)

        if not is_close:
            stop = round(float(params.get("sl") or 0), digits)
            target = round(float(params.get("tp") or 0), digits)
            reference = float(tick.bid if order_type == mt5.ORDER_TYPE_BUY else tick.ask)
            sign = 1 if order_type == mt5.ORDER_TYPE_BUY else -1
            if not math.isfinite(stop) or stop <= 0 or sign * (reference - stop) < min_distance - 1e-9:
                raise ValueError(f"SL ausente o demasiado cercano para {symbol}; entrada cancelada.")
            if not math.isfinite(target) or target < 0 or (target and sign * (target - reference) < min_distance - 1e-9):
                raise ValueError(f"TP inválido o demasiado cercano para {symbol}; entrada cancelada.")
            request["sl"] = stop
            request["tp"] = target

        filling_types = []
        if sym_info is not None:
            # Exness filling_mode: bit 1 = FOK (0), bit 2 = IOC (1)
            if getattr(sym_info, "filling_mode", 0) & 2:
                filling_types.append(mt5.ORDER_FILLING_IOC)
            if getattr(sym_info, "filling_mode", 0) & 1:
                filling_types.append(mt5.ORDER_FILLING_FOK)
        if not filling_types:
            filling_types = [
                mt5.ORDER_FILLING_IOC,
                mt5.ORDER_FILLING_FOK,
                mt5.ORDER_FILLING_RETURN,
            ]

        done = {mt5.TRADE_RETCODE_DONE, getattr(mt5, "TRADE_RETCODE_DONE_PARTIAL", 10010)}
        invalid_filling = getattr(mt5, "TRADE_RETCODE_INVALID_FILL", 10030)
        transient_retcodes = {
            getattr(mt5, "TRADE_RETCODE_REQUOTE", 10004),
            getattr(mt5, "TRADE_RETCODE_PRICE_CHANGED", 10020),
            getattr(mt5, "TRADE_RETCODE_PRICE_OFF", 10021),
        }
        placed = getattr(mt5, "TRADE_RETCODE_PLACED", 10008)
        result = None
        for attempt in range(3):
            for fill in filling_types:
                request["type_filling"] = fill
                result = mt5.order_send(request)
                if result is None or result.retcode != invalid_filling:
                    break
            if result is None or result.retcode not in transient_retcodes or attempt == 2:
                break
            time.sleep(0.15)
            fresh_tick = mt5.symbol_info_tick(symbol)
            if fresh_tick is not None:
                request["price"] = float(fresh_tick.ask if order_type == mt5.ORDER_TYPE_BUY else fresh_tick.bid)

        uncertain = {placed, getattr(mt5, "TRADE_RETCODE_TIMEOUT", 10012), getattr(mt5, "TRADE_RETCODE_CONNECTION", 10031)}
        if result is None or result.retcode in uncertain:
            raise UnconfirmedOrderError("Resultado MT5 indeterminado; verificar la orden en el terminal.")
        if result.retcode not in done:
            retcode = result.retcode if result is not None else -1
            comment = result.comment if result is not None else "Unknown error"
            if retcode == 10027:
                self.logger.warning("⚠️ MetaTrader 5 tiene 'Algo Trading' desactivado. Presiona Ctrl + E en MT5 para habilitar las órdenes.")
            elif retcode == 10018:
                self.logger.info("⏳ El mercado de %s está en receso diario de rollover (Market closed). Reanudará en breve.", symbol)
            else:
                self.logger.error("Error al enviar orden a MT5: Código %d - %s", retcode, comment)
            raise RuntimeError(f"Error al enviar orden a MT5 (retcode={retcode}): {comment}")

        if not math.isfinite(float(result.volume)) or float(result.volume) <= 0:
            raise UnconfirmedOrderError("MT5 reportó una orden sin volumen confirmado.")
        self.logger.info("Orden MT5 completada con éxito. Ticket: %d", result.order)
        realized_pnl = None
        position_ticket = request.get("position", result.order)
        if getattr(result, "deal", 0):
            deals = mt5.history_deals_get(ticket=int(result.deal))
            if deals:
                if not is_close:
                    position_ticket = getattr(deals[0], "position_id", 0) or position_ticket
                else:
                    realized_pnl = sum(
                        float(getattr(deal, field, 0.0))
                        for deal in deals for field in ("profit", "commission", "swap", "fee")
                    )
        return {
            "id": str(result.order),
            "position_id": str(position_ticket),
            "deal_id": str(getattr(result, "deal", "")),
            "price": float(result.price),
            "volume": float(result.volume),
            "fee": float(result.fee) if hasattr(result, "fee") else 0.0,
            "pnl": realized_pnl,
        }

    def create_market_buy(
        self,
        symbol: str,
        amount: float,
        params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if mt5 is None:
            if uses_mt5_orders(self.app_config.trading_mode):
                raise RuntimeError("MetaTrader5 no está disponible para enviar la compra.")
            return {"id": "paper_mock_buy", "price": self.get_last_price(symbol), "volume": amount, "fee": 0.0}
        with self._lock:
            return self._execute_order(symbol, amount, mt5.ORDER_TYPE_BUY, params)

    def create_market_sell(
        self,
        symbol: str,
        amount: float,
        params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if mt5 is None:
            if uses_mt5_orders(self.app_config.trading_mode):
                raise RuntimeError("MetaTrader5 no está disponible para enviar la venta.")
            return {"id": "paper_mock_sell", "price": self.get_last_price(symbol), "volume": amount, "fee": 0.0}
        with self._lock:
            return self._execute_order(symbol, amount, mt5.ORDER_TYPE_SELL, params)

    def normalize_amount(self, symbol: str, amount: float) -> float:
        if mt5 is None:
            return round(amount, 2)
        with self._lock:
            info = mt5.symbol_info(symbol)
        if info is None:
            return round(amount, 2)
        step = info.volume_step
        if step <= 0.0:
            step = 0.01
        precision = 0
        if step < 1.0:
            precision = len(str(step).split(".")[1])
        normalized = math.floor((amount + 1e-12) / step) * step
        normalized = max(0.0, min(float(info.volume_max), normalized))
        return round(normalized, precision)

    def get_contract_size(self, symbol: str) -> float:
        if mt5 is None:
            return 1.0
        with self._lock:
            info = mt5.symbol_info(symbol)
        if info is None:
            return 1.0
        return float(info.trade_contract_size)

    def modify_position_stops(
        self,
        position_id: str | None,
        symbol: str,
        stop_loss: float,
        take_profit: float,
    ) -> bool:
        if not uses_mt5_orders(self.app_config.trading_mode) or mt5 is None:
            return not uses_mt5_orders(self.app_config.trading_mode)
        ticket = int(position_id or 0)
        if ticket <= 0:
            raise ValueError(f"Se requiere el ticket MT5 de {symbol} para actualizar SL/TP.")

        with self._lock:
            info = mt5.symbol_info(symbol)
            tick = mt5.symbol_info_tick(symbol)
        digits = getattr(info, "digits", 2) if info is not None else 2
        point = float(getattr(info, "point", 0.0) or 0.0) if info is not None else 0.0
        stops_level = int(getattr(info, "trade_stops_level", 0) or 0) if info is not None else 0
        freeze_level = int(getattr(info, "trade_freeze_level", 0) or 0) if info is not None else 0
        min_broker_dist = max(stops_level, freeze_level) * point
        sl_val = round(float(stop_loss), digits) if stop_loss > 0 else 0.0
        tp_val = round(float(take_profit), digits) if take_profit > 0 else 0.0

        if tick is not None and min_broker_dist > 0:
            bid = float(getattr(tick, "bid", 0.0) or 0.0)
            ask = float(getattr(tick, "ask", 0.0) or 0.0)
            if sl_val > 0 and bid > 0 and ask > 0:
                if min(abs(bid - sl_val), abs(ask - sl_val)) < min_broker_dist:
                    self.logger.debug(
                        "Omitiendo actualización SL/TP para %s (ticket %d): SL=%.*f dentro de stops/freeze level (%.5f)",
                        symbol, ticket, digits, sl_val, min_broker_dist,
                    )
                    return False

        request = {
            "action": mt5.TRADE_ACTION_SLTP,
            "position": ticket,
            "symbol": symbol,
            "sl": sl_val,
            "tp": tp_val,
        }
        with self._lock:
            result = mt5.order_send(request)
        if result is not None and result.retcode in (mt5.TRADE_RETCODE_DONE, getattr(mt5, "TRADE_RETCODE_NO_CHANGES", 10025)):
            if result.retcode == mt5.TRADE_RETCODE_DONE:
                self.logger.info("🛡️ Trailing Stop actualizado en MT5 para %s: SL=%.*f (Ticket %d)", symbol, digits, sl_val, ticket)
            return True
        retcode = result.retcode if result is not None else -1
        comment = result.comment if result is not None else "sin respuesta"
        raise RuntimeError(f"SL/TP rechazado para {symbol} ticket={ticket} (retcode={retcode}): {comment}")

    def get_position_close_summary(self, position_id: str, initial_quantity: float) -> dict[str, Any] | None:
        self.ensure_ready()
        ticket = int(position_id or 0)
        if ticket <= 0:
            return None
        with self._lock:
            deals = mt5.history_deals_get(position=ticket)
            if deals is None:
                self._raise_mt5_read_error(f"historial de {ticket}")
        exit_types = {getattr(mt5, "DEAL_ENTRY_OUT", 1), getattr(mt5, "DEAL_ENTRY_OUT_BY", 3)}
        exits = [deal for deal in deals if deal.entry in exit_types]
        if not exits or sum(float(deal.volume) for deal in exits) + 1e-9 < initial_quantity:
            return None
        last_exit = max(exits, key=lambda deal: (deal.time_msc, deal.ticket))
        deal_reason_code = int(getattr(last_exit, "reason", -1))
        if deal_reason_code == int(getattr(mt5, "DEAL_REASON_SL", 4)):
            close_reason = "mt5_stop_loss"
        elif deal_reason_code == int(getattr(mt5, "DEAL_REASON_TP", 5)):
            close_reason = "mt5_take_profit"
        elif deal_reason_code == int(getattr(mt5, "DEAL_REASON_SO", 6)):
            close_reason = "mt5_stop_out"
        elif deal_reason_code == int(getattr(mt5, "DEAL_REASON_CLIENT", 0)):
            close_reason = "mt5_manual_client_close"
        elif deal_reason_code == int(getattr(mt5, "DEAL_REASON_MOBILE", 1)):
            close_reason = "mt5_manual_mobile_close"
        elif deal_reason_code == int(getattr(mt5, "DEAL_REASON_WEB", 2)):
            close_reason = "mt5_manual_web_close"
        elif deal_reason_code == int(getattr(mt5, "DEAL_REASON_EXPERT", 3)):
            close_reason = "mt5_expert_close"
        elif deal_reason_code == int(getattr(mt5, "DEAL_REASON_ROLLOVER", 7)):
            close_reason = "mt5_rollover_close"
        else:
            close_reason = "exchange_desync_closed"
        return {
            "id": str(last_exit.ticket),
            "deal_id": str(last_exit.ticket),
            "position_id": str(ticket),
            "price": float(last_exit.price),
            "close_reason": close_reason,
            "deal_reason": deal_reason_code,
            "pnl": sum(
                float(getattr(deal, field, 0.0))
                for deal in deals for field in ("profit", "commission", "swap", "fee")
            ),
        }

    def get_position_realized_pnl(self, position_id: str | None) -> float | None:
        if mt5 is None or not position_id:
            return None
        try:
            ticket = int(position_id)
        except (TypeError, ValueError):
            return None
        with self._lock:
            deals = mt5.history_deals_get(position=ticket)
        if not deals:
            return None
        return sum(
            float(getattr(deal, "profit", 0.0))
            + float(getattr(deal, "commission", 0.0))
            + float(getattr(deal, "swap", 0.0))
            + float(getattr(deal, "fee", 0.0))
            for deal in deals
        )
