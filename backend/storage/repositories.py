"""Focused repository views over the legacy ``Storage`` adapter.

The views provide a migration path: callers can depend on a narrow repository
instead of the database bootstrap/connection implementation.
"""

from __future__ import annotations

from typing import Any

from backend.storage.models import Position
from backend.storage.storage import Storage


class PositionStorageRepository:
    def __init__(self, storage: Storage) -> None:
        self._storage = storage

    def upsert_position(self, position: Position) -> None:
        self._storage.upsert_position(position)

    def get_open_position(self, account_name: str, symbol: str, entry_order_id: str | None = None) -> Position | None:
        return self._storage.get_open_position(account_name, symbol, entry_order_id)

    def get_open_positions_for_symbol(self, account_name: str, symbol: str) -> list[Position]:
        return self._storage.get_open_positions_for_symbol(account_name, symbol)

    def get_open_positions(self, account_name: str) -> list[Position]:
        return self._storage.get_open_positions(account_name)

    def close_position(self, account_name: str, symbol: str, entry_order_id: str | None = None) -> None:
        self._storage.close_position(account_name, symbol, entry_order_id)


class TradeStorageRepository:
    def __init__(self, storage: Storage) -> None:
        self._storage = storage

    def save_trade(self, **kwargs: Any) -> None:
        self._storage.save_trade(**kwargs)

    def get_recent_trades(self, limit: int = 100) -> list[dict[str, Any]]:
        return self._storage.get_recent_trades(limit)

    def get_trades_today(self, account_name: str) -> list[dict[str, Any]]:
        return self._storage.get_trades_today(account_name)

    def save_audit_event(self, **kwargs: Any) -> None:
        self._storage.save_audit_event(**kwargs)
