"""Notifier Provider and factory abstraction."""

from __future__ import annotations

import logging
from backend.application.ports import NotifierPort
from backend.config.config import AppConfig


class NotifierProvider:
    """Factory for notification dispatchers (Telegram, Console, Silent)."""

    @staticmethod
    def create_notifier(config: AppConfig, logger: logging.Logger | None = None) -> NotifierPort:
        from backend.services.notifier import TelegramNotifier

        _logger = logger or logging.getLogger("NotifierProvider")
        return TelegramNotifier(config, _logger)
