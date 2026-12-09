"""Broker Provider and factory abstraction."""

from __future__ import annotations

import logging
from typing import Any
from backend.application.ports import BrokerPort
from backend.config.config import AppConfig


class BrokerProvider:
    """Factory and lifecycle manager for broker instances (MT5, Paper, Exness)."""

    @staticmethod
    def create_broker(config: AppConfig, account: Any, logger: logging.Logger | None = None) -> BrokerPort:
        from backend.execution.exchange_client import ExnessClient

        _logger = logger or logging.getLogger("BrokerProvider")
        return ExnessClient(config, account, _logger)
