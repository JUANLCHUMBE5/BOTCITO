"""Reusable lifecycle supervision for long-running trading workers."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

from backend.application.ports import PausablePort
from backend.observability import report_operational_failure


class TradingWorkerSupervisor:
    """Run a trading cycle with explicit initialization, backoff and fail-safe.

    The class contains no MT5, signal or storage logic.  It exists so those
    concerns do not also own thread lifecycle and consecutive-failure policy.
    """

    def __init__(
        self,
        *,
        logger: logging.Logger,
        controller: PausablePort,
        stop_requested: Callable[[], bool],
        poll_interval_seconds: float,
        max_consecutive_failures: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._logger = logger
        self._controller = controller
        self._stop_requested = stop_requested
        self._poll_interval_seconds = max(0.0, poll_interval_seconds)
        self._max_consecutive_failures = max(1, max_consecutive_failures)
        self._sleep = sleep

    def run(
        self,
        *,
        initialize: Callable[[], None],
        cycle: Callable[[], None],
        worker_name: str,
    ) -> None:
        initialized = False
        consecutive_failures = 0

        while not self._stop_requested():
            try:
                if not initialized:
                    initialize()
                    initialized = True
                cycle()
            except Exception as exc:
                initialized = False
                consecutive_failures += 1
                risk_critical = consecutive_failures >= self._max_consecutive_failures
                report_operational_failure(
                    self._logger,
                    f"trading_cycle:{worker_name}",
                    exc,
                    controller=self._controller,
                    risk_critical=risk_critical,
                )
                if risk_critical:
                    self._logger.error(
                        "%d ciclos fallidos consecutivos en %s; nuevas entradas pausadas hasta revisión manual.",
                        consecutive_failures,
                        worker_name,
                    )
                self._sleep(max(self._poll_interval_seconds, 10.0))
            else:
                consecutive_failures = 0
                self._sleep(self._poll_interval_seconds)
