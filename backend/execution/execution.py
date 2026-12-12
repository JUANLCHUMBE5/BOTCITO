"""OrderExecutor facade: __init__ + mixins de entrada y cierre.

- execution_entry: EntryExecutionMixin (execute_entry + calculate_entry_risk_budget)
- execution_closes: OrderCloseMixin (preview_fixed_lot_capacity, close_position_quantity)
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from backend.config.config import AccountConfig, AppConfig
from backend.execution.exchange_client import ExchangeClient
from backend.execution.execution_closes import OrderCloseMixin
from backend.execution.execution_dispatch import EntryDispatchMixin
from backend.execution.execution_entry import EntryExecutionMixin
from backend.execution.execution_risk_budget import calculate_entry_risk_budget
from backend.services.notifier import TelegramNotifier
from backend.storage.models import Position
from backend.storage.storage import Storage
from backend.risk.strategy import MomentumStrategy

# Re-export de compatibilidad
__all__ = ["OrderExecutor", "calculate_entry_risk_budget"]


class OrderExecutor(EntryExecutionMixin, EntryDispatchMixin, OrderCloseMixin):
    def __init__(
        self,
        app_config: AppConfig,
        account: AccountConfig,
        symbol: str,
        account_name: str,
        client: ExchangeClient,
        strategy: MomentumStrategy,
        storage: Storage,
        notifier: TelegramNotifier,
        logger: logging.Logger,
        trade_outcome_callback: Callable[[Position, float, str], None] | None = None,
        market_strategy: Any = None,
    ) -> None:
        self.app_config = app_config
        self.account = account
        self.symbol = symbol
        self.account_name = account_name
        self.client = client
        self.strategy = strategy
        self.storage = storage
        self.notifier = notifier
        self.logger = logger
        self.trade_outcome_callback = trade_outcome_callback
        self.market_strategy = market_strategy
        self.execution_retry_after = 0.0
        self.last_execution_error = ""
        self.unconfirmed_close_tickets: set[str] = set()
        self.execution_retry_reason = ""
