"""ExchangeClient market-data mixin: account, symbols, OHLCV, ticker, book, balance."""

from __future__ import annotations

import time
from typing import Any

from backend.config.config import uses_mt5_orders
from backend.execution.exchange_client_common import (
    IPC_ERROR_CODES,
    MAX_EXECUTABLE_TICK_AGE_SECONDS,
    mt5,
)


class MarketDataMixin:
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
