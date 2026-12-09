"""Concrete repository implementations backed by the project's Storage adapter."""

from __future__ import annotations

from typing import Any
from backend.storage.repositories import PositionStorageRepository, TradeStorageRepository
from backend.storage.storage import Storage
from backend.repositories.interfaces import IAuditRepository, IPositionRepository, ITradeRepository


class SqlitePositionRepository(PositionStorageRepository, IPositionRepository):
    """Position repository backed by the configured Storage adapter."""


class SqliteTradeRepository(TradeStorageRepository, ITradeRepository):
    """Trade repository backed by the configured Storage adapter."""


class SqliteAuditRepository(IAuditRepository):
    def __init__(self, storage: Storage) -> None:
        self._storage = storage

    def save_audit_event(self, **kwargs: Any) -> None:
        self._storage.save_audit_event(**kwargs)

    def get_recent_audit_events(self, limit: int = 200) -> list[dict[str, Any]]:
        return self._storage.get_recent_audit_events(limit=limit)
