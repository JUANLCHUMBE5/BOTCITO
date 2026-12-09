from __future__ import annotations

import logging
import math
import threading
import time
from typing import Any

try:
    import MetaTrader5 as mt5
except ImportError:
    mt5 = None

from backend.config.config import AccountConfig, AppConfig, uses_mt5_orders


MAX_EXECUTABLE_TICK_AGE_SECONDS = 15.0
IPC_ERROR_CODES = frozenset({-6, *range(-10005, -9999)})
_MT5_LOCK = threading.RLock()


class UnconfirmedOrderError(RuntimeError):
    """MT5 may have accepted the request without confirming a fill."""


class ExchangeClient:
    def __init__(self, app_config: AppConfig, account: AccountConfig) -> None:
        self.app_config = app_config
        self.account = account
        self.logger = logging.getLogger("ExchangeClient")
        self._lock = _MT5_LOCK
        self.is_ready = False
        self._reconnect_needed = False
        with self._lock:
            self._connect()

    def _connect(self) -> None:
        self.is_ready = False

        if mt5 is None:
            self.logger.warning(
                "MetaTrader5 no está instalado en este entorno Python. "
                "Para operar en vivo con Exness/MT5 ejecuta: pip install MetaTrader5"
            )
            return

        login_id = int(self.app_config.mt5.login)
        server = str(self.app_config.mt5.server).strip()
        terminal_path = str(self.app_config.mt5.terminal_path or "").strip()

        # Adjuntar a una sola instancia: si el usuario configuró una ruta, no
        # probar otras instalaciones ni pasar credenciales sobre una sesión ya
        # autenticada en MT5. La identidad se valida después por login/servidor.
        if terminal_path:
            try:
                initialized = bool(mt5.initialize(terminal_path, timeout=15000))
            except Exception as exc:
                self.logger.error("No se pudo inicializar el terminal MT5 configurado (%s): %s", terminal_path, exc)
                return
        else:
            try:
                initialized = bool(mt5.initialize(timeout=15000))
            except Exception as exc:
                self.logger.error("No se pudo inicializar el terminal MT5 detectado automáticamente: %s", exc)
                return

        if not initialized:
            error_code, error_desc = mt5.last_error()
            self.logger.error(
                "No se pudo enlazar con el único terminal MT5 configurado (%s): %d - %s. "
                "No se intentarán otras instalaciones ni se cambiará la sesión.",
                terminal_path or "detección automática",
                error_code,
                error_desc,
            )
            return

        account_info = mt5.account_info()
        if account_info is None:
            error_code, error_desc = mt5.last_error()
            self.logger.error(
                "El terminal MT5 respondió, pero no expone una cuenta activa (%d - %s).",
                error_code,
                error_desc,
            )
            return

        identity_ok, identity_reason = self.verify_mt5_account(account_info)
        if not identity_ok:
            self.logger.error("MT5 permanece sin habilitar: %s", identity_reason)
            return

        self.logger.info(
            "Terminal MT5 enlazado (%s); sesión verificada para %d en %s.",
            terminal_path or "detección automática",
            login_id,
            server,
        )
        self.is_ready = True

    def verify_mt5_account(self, account_info: Any | None = None) -> tuple[bool, str]:
        """Comprueba que el terminal activo corresponde a la cuenta configurada."""
        if mt5 is None:
            return False, "MetaTrader5 no está instalado."
        account_info = account_info or mt5.account_info()
        if account_info is None:
            return False, "No se pudo obtener información de la cuenta en MT5."

        expected_login = int(self.app_config.mt5.login)
        expected_server = str(self.app_config.mt5.server).strip()
        active_login = int(getattr(account_info, "login", 0))
        active_server = str(getattr(account_info, "server", "")).strip()
        if expected_login > 0 and active_login != expected_login:
            return False, f"Login MT5 incorrecto: activo {active_login}, configurado {expected_login}."
        if expected_server and active_server != expected_server:
            return False, (
                f"Servidor MT5 incorrecto: activo '{active_server}', "
                f"configurado '{expected_server}'."
            )
        if uses_mt5_orders(self.app_config.trading_mode) and not bool(
            getattr(account_info, "trade_allowed", False)
        ):
            return False, "Trading no permitido para la cuenta activa de MT5."
        if self.app_config.trading_mode == "demo":
            expected_demo_mode = getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", 0)
            active_mode = getattr(account_info, "trade_mode", None)
            if active_mode is None or int(active_mode) != int(expected_demo_mode):
                return False, "El modo DEMO exige que la cuenta MT5 activa sea de demostración."
        return True, f"Cuenta MT5 verificada: {active_login} en {active_server}."

    def ensure_ready(self) -> None:
        if mt5 is None:
            raise RuntimeError(
                "MetaTrader5 no está instalado en el intérprete que ejecuta el bot."
            )
        with self._lock:
            if not self.is_ready:
                if getattr(self, "_reconnect_needed", False):
                    mt5.shutdown()
                    self._reconnect_needed = False
                self._connect()
            if not self.is_ready:
                raise RuntimeError("MT5 no está conectado a la cuenta configurada.")

    def load_markets(self) -> None:
        self.ensure_ready()
        with self._lock:
            for symbol in self.app_config.symbols:
                if not mt5.symbol_select(symbol, True):
                    self.logger.warning("No se pudo seleccionar/mostrar el símbolo %s en MT5", symbol)

    def configure_derivatives(self, symbol: str) -> None:
        pass

    def validate_symbol_market(self, symbol: str) -> tuple[bool, str]:
        """Valida disponibilidad de trading y cotización antes de una entrada."""
        self.ensure_ready()
        if mt5 is None:
            return False, "MetaTrader5 no está instalado."
        with self._lock:
            if not mt5.symbol_select(symbol, True):
                return False, f"No se pudo seleccionar el símbolo {symbol}."
            info = mt5.symbol_info(symbol)
            tick = mt5.symbol_info_tick(symbol)
        if info is None:
            return False, f"Símbolo {symbol} no encontrado en MT5."
        if int(info.trade_mode) != int(mt5.SYMBOL_TRADE_MODE_FULL):
            return False, f"Trading no habilitado para {symbol} (trade_mode={info.trade_mode})."
        if tick is None or float(tick.bid) <= 0 or float(tick.ask) <= 0:
            return False, f"Sin cotización bid/ask válida para {symbol}."
        if float(tick.ask) <= float(tick.bid):
            return False, f"Cotización inválida para {symbol}: ask <= bid."
        tick_time_ms = int(
            getattr(tick, "time_msc", 0)
            or (float(getattr(tick, "time", 0) or 0) * 1000)
        )
        tick_age = (time.time() * 1000 - tick_time_ms) / 1000 if tick_time_ms else float("inf")
        if tick_age > MAX_EXECUTABLE_TICK_AGE_SECONDS:
            return False, f"Cotización atrasada para {symbol} ({tick_age:.1f}s)."
        return True, "Mercado y cotización válidos."

    def get_global_open_position_count(self) -> int:
        """Cuenta todas las posiciones MT5, incluidas las abiertas manualmente."""
        self.ensure_ready()
        if mt5 is None:
            return 0
        with self._lock:
            positions = mt5.positions_get()
            if positions is None:
                self._raise_mt5_read_error("posiciones globales")
        return len(positions)

    def _map_timeframe(self, timeframe: str) -> int:
        if mt5 is None:
            return 5
        mapping = {
            "1m": mt5.TIMEFRAME_M1,
            "5m": mt5.TIMEFRAME_M5,
            "15m": mt5.TIMEFRAME_M15,
            "20m": mt5.TIMEFRAME_M20,
            "30m": mt5.TIMEFRAME_M30,
            "1h": mt5.TIMEFRAME_H1,
            "2h": mt5.TIMEFRAME_H2,
            "3h": mt5.TIMEFRAME_H3,
            "4h": mt5.TIMEFRAME_H4,
            "1d": mt5.TIMEFRAME_D1,
        }
        if timeframe not in mapping:
            raise ValueError(f"Timeframe '{timeframe}' no soportado en MT5.")
        return mapping[timeframe]

    def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: str,
        limit: int = 150,
        include_current: bool = False,
    ) -> list[list[float]]:
        self.ensure_ready()
        tf_mt5 = self._map_timeframe(timeframe)
        with self._lock:
            mt5.symbol_select(symbol, True)
            rates = mt5.copy_rates_from_pos(symbol, tf_mt5, 0 if include_current else 1, limit)
            if rates is None:
                self._raise_mt5_read_error(f"velas de {symbol}")
        if len(rates) == 0:
            return []

        ohlcv = []
        for r in rates:
            ohlcv.append([
                float(r[0]) * 1000.0,
                float(r[1]),
                float(r[2]),
                float(r[3]),
                float(r[4]),
                float(r[5]),
            ])
        return ohlcv

    def get_last_price(self, symbol: str) -> float:
        if mt5 is None:
            return 95000.0 if "BTC" in symbol else 2600.0 if "XAU" in symbol else 2.5
        with self._lock:
            tick = mt5.symbol_info_tick(symbol)
            info = mt5.symbol_info(symbol) if tick is None else None
        if tick is None:
            if info is not None:
                return float(info.last if info.last > 0 else (info.bid + info.ask) / 2)
            raise RuntimeError(f"No se pudo obtener el último precio de {symbol}")
        return float(tick.last if tick.last > 0 else (tick.bid + tick.ask) / 2)

    def fetch_ticker(self, symbol: str) -> dict[str, Any]:
        if mt5 is None:
            base_p = self.get_last_price(symbol)
            return {
                "bid": base_p * 0.9999,
                "ask": base_p * 1.0001,
                "last": base_p,
                "timestamp_ms": int(time.time() * 1000),
            }
        with self._lock:
            mt5.symbol_select(symbol, True)
            tick = mt5.symbol_info_tick(symbol)
            info = mt5.symbol_info(symbol) if tick is None else None
        if tick is None:
            if info is None:
                raise RuntimeError(f"Símbolo no encontrado: {symbol}")
            return {
                "bid": float(info.bid),
                "ask": float(info.ask),
                "last": float(info.last if info.last > 0 else (info.bid + info.ask) / 2),
                "timestamp_ms": 0,
            }
        bid = float(tick.bid)
        ask = float(tick.ask)
        tick_time_ms = int(
            getattr(tick, "time_msc", 0)
            or (float(getattr(tick, "time", 0) or 0) * 1000)
        )
        return {
            "bid": bid,
            "ask": ask,
            "last": float(tick.last if tick.last > 0 else (bid + ask) / 2),
            "timestamp_ms": tick_time_ms,
        }

    def fetch_order_book(self, symbol: str, limit: int = 20) -> dict[str, Any]:
        if mt5 is None:
            tick = self.fetch_ticker(symbol)
            return {"bids": [[tick["bid"], 10.0]], "asks": [[tick["ask"], 10.0]], "timestamp": int(time.time() * 1000)}
        with self._lock:
            subscribed = mt5.market_book_add(symbol)
            book = mt5.market_book_get(symbol) if subscribed else None
            if subscribed:
                mt5.market_book_release(symbol)

        bids = []
        asks = []
        if book is not None:
            for item in book:
                price = float(item.price)
                volume = float(item.volume)
                if item.type == mt5.BOOK_TYPE_BUY:
                    bids.append([price, volume])
                elif item.type == mt5.BOOK_TYPE_SELL:
                    asks.append([price, volume])
            bids.sort(key=lambda x: x[0], reverse=True)
            asks.sort(key=lambda x: x[0])
        else:
            tick = self.fetch_ticker(symbol)
            bids = [[tick["bid"], 10.0]]
            asks = [[tick["ask"], 10.0]]

        return {
            "bids": bids[:limit],
            "asks": asks[:limit],
            "timestamp": int(time.time() * 1000),
        }

    def fetch_balance(self) -> dict[str, Any]:
        if mt5 is None:
            bal = self.account.paper_balance_usdt
            return {"USD": {"free": bal, "used": 0.0, "total": bal}, "USDT": {"free": bal, "used": 0.0, "total": bal}}
        self.ensure_ready()
        with self._lock:
            info = mt5.account_info()
            if info is None:
                self._raise_mt5_read_error("balance de la cuenta")
            identity_ok, reason = self.verify_mt5_account(info)
            if not identity_ok:
                self.is_ready = False
                raise RuntimeError(reason)
        
        balance_usd = float(info.balance)
        free_usd = float(info.margin_free)
        used_usd = float(info.margin)
        equity_usd = float(getattr(info, "equity", balance_usd))

        return {
            "equity": equity_usd,
            "USD": {"free": free_usd, "used": used_usd, "total": balance_usd},
            "USDT": {"free": free_usd, "used": used_usd, "total": balance_usd},
            "free": {"USD": free_usd, "USDT": free_usd},
            "used": {"USD": used_usd, "USDT": used_usd},
            "total": {"USD": balance_usd, "USDT": balance_usd},
        }

    def get_account_leverage(self) -> float:
        if mt5 is None:
            return float(self.app_config.exchange_leverage)
        with self._lock:
            info = mt5.account_info()
        if info is None or float(info.leverage) <= 0:
            return float(self.app_config.exchange_leverage)
        return float(info.leverage)

    def get_symbol_spec(self, symbol: str) -> dict[str, float]:
        if mt5 is None:
            return {
                "contract_size": 1.0,
                "volume_min": 0.01,
                "volume_max": 100.0,
                "volume_step": 0.01,
                "point": 0.00001,
                "tick_value": 0.0,
                "tick_size": 0.0,
            }
        with self._lock:
            info = mt5.symbol_info(symbol)
        if info is None:
            raise RuntimeError(f"No se encontró la especificación MT5 de {symbol}")
        return {
            "contract_size": float(info.trade_contract_size),
            "volume_min": float(info.volume_min),
            "volume_max": float(info.volume_max),
            "volume_step": float(info.volume_step),
            "point": float(info.point),
            "tick_value": float(getattr(info, "trade_tick_value", 0.0) or 0.0),
            "tick_size": float(getattr(info, "trade_tick_size", 0.0) or getattr(info, "point", 0.0) or 0.0),
        }

    def calculate_margin(self, symbol: str, side: str, volume: float, price: float) -> float:
        if mt5 is not None:
            order_type = mt5.ORDER_TYPE_BUY if side == "LONG" else mt5.ORDER_TYPE_SELL
            with self._lock:
                margin = mt5.order_calc_margin(order_type, symbol, float(volume), float(price))
            if margin is not None:
                return float(margin)
        leverage = max(1.0, self.get_account_leverage())
        return volume * self.get_contract_size(symbol) * price / leverage

    def _raise_mt5_read_error(self, resource: str) -> None:
        code, description = mt5.last_error()
        if code in IPC_ERROR_CODES:
            self.is_ready = False
            self._reconnect_needed = True
        raise RuntimeError(f"No se pudieron consultar {resource} en MT5: {description} ({code})")

    def fetch_positions(self, symbols: list[str] | None = None) -> list[dict[str, Any]]:
        self.ensure_ready()
        with self._lock:
            raw_positions = mt5.positions_get()
            if raw_positions is None:
                self._raise_mt5_read_error("posiciones")

        formatted_positions = []
        for p in raw_positions:
            if symbols and p.symbol not in symbols:
                continue
            side = "LONG" if p.type == mt5.POSITION_TYPE_BUY else "SHORT"
            order_type = mt5.ORDER_TYPE_BUY if side == "LONG" else mt5.ORDER_TYPE_SELL
            with self._lock:
                estimated_margin = mt5.order_calc_margin(
                    order_type,
                    p.symbol,
                    float(p.volume),
                    float(p.price_open),
                )
            formatted_positions.append({
                "symbol": p.symbol,
                "id": str(p.ticket),
                "side": side,
                "contracts": float(p.volume),
                "entryPrice": float(p.price_open),
                "unrealizedPnl": float(p.profit),
                "initialMargin": float(estimated_margin or 0.0),
                "stopLoss": float(p.sl),
                "takeProfit": float(p.tp),
            })
        return formatted_positions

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

    def close(self) -> None:
        if mt5 is not None:
            with self._lock:
                mt5.shutdown()
            self.is_ready = False
