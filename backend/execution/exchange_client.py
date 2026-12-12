"""ExchangeClient facade: conexión MT5 + mixins de datos de mercado y órdenes.

- exchange_client_common: constantes, handle mt5, UnconfirmedOrderError
- exchange_market_data: MarketDataMixin
- exchange_orders: OrderExecutionMixin
"""

from __future__ import annotations

import logging
import threading

from backend.config.config import AccountConfig, AppConfig
from backend.execution.exchange_client_common import (
    IPC_ERROR_CODES,
    MAX_EXECUTABLE_TICK_AGE_SECONDS,
    UnconfirmedOrderError,
    _MT5_LOCK,
    mt5,
)
from backend.execution.exchange_market_data import MarketDataMixin
from backend.execution.exchange_orders import OrderExecutionMixin

# Re-exports de compatibilidad
__all__ = [
    "ExchangeClient",
    "UnconfirmedOrderError",
    "IPC_ERROR_CODES",
    "MAX_EXECUTABLE_TICK_AGE_SECONDS",
]


class ExchangeClient(MarketDataMixin, OrderExecutionMixin):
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

    def close(self) -> None:
        if mt5 is not None:
            with self._lock:
                mt5.shutdown()
            self.is_ready = False
