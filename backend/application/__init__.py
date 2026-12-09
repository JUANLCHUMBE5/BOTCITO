"""Application-layer contracts and use cases.

This package intentionally depends on domain models only.  Infrastructure
implementations (MT5, SQLite/Postgres and Telegram) satisfy these contracts at
the composition root in ``main.py``.
"""

from backend.application.ports import BrokerPort, NotifierPort, PausablePort, PositionRepository, TradeRepository
from backend.application.worker_supervisor import TradingWorkerSupervisor

__all__ = ["BrokerPort", "NotifierPort", "PausablePort", "PositionRepository", "TradeRepository", "TradingWorkerSupervisor"]
