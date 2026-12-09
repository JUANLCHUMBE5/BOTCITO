"""Operational error policy for the trading process.

Unexpected failures are never silently ignored: this helper records the
exception with stable context and can pause entries when the failure touches a
risk-critical path.
"""

from __future__ import annotations

import logging
from typing import Protocol


class PausableController(Protocol):
    def pause(self) -> None: ...


def report_operational_failure(
    logger: logging.Logger,
    operation: str,
    exc: Exception,
    *,
    controller: PausableController | None = None,
    risk_critical: bool = False,
) -> None:
    logger.error(
        "operation=%s risk_critical=%s failed: %s",
        operation,
        risk_critical,
        exc,
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    if risk_critical and controller is not None:
        controller.pause()
        logger.error("New entries paused after risk-critical failure in %s", operation)
