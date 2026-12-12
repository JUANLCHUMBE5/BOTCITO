"""Storage facade: delega en mixins por dominio.

- StorageConnectionMixin: init, pools SQLite/PostgreSQL, helpers de acceso
- PositionStorageMixin: posiciones
- TradeStorageMixin: trades, snapshots, auditoría, ledger
- HistoryStorageMixin: leaderboard, historial, circuit breaker
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from backend.config.config import DatabaseConfig
from backend.storage.storage_connection import StorageConnectionMixin
from backend.storage.storage_history import HistoryStorageMixin
from backend.storage.storage_positions import PositionStorageMixin
from backend.storage.storage_trades import TradeStorageMixin


class Storage(
    StorageConnectionMixin,
    PositionStorageMixin,
    TradeStorageMixin,
    HistoryStorageMixin,
):
    def __init__(self, db_path: Path, db_config: DatabaseConfig | None = None) -> None:
        self.db_path = db_path
        self.db_config = db_config
        self.is_postgres = False
        self._pg_pool: Any = None
        self.logger = logging.getLogger("Storage")
        self._initialize()
