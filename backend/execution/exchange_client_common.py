"""Shared constants, MT5 handle and order error for the exchange client."""

from __future__ import annotations

import threading

try:
    import MetaTrader5 as mt5
except ImportError:
    mt5 = None


MAX_EXECUTABLE_TICK_AGE_SECONDS = 15.0
IPC_ERROR_CODES = frozenset({-6, *range(-10005, -9999)})
_MT5_LOCK = threading.RLock()


class UnconfirmedOrderError(RuntimeError):
    """MT5 may have accepted the request without confirming a fill."""
