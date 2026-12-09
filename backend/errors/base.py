"""Domain and infrastructure exceptions for Nexus Trading Bot."""

from __future__ import annotations


class AppBaseException(Exception):
    """Base exception for all application-specific errors."""

    def __init__(self, message: str, code: str = "INTERNAL_ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class BrokerError(AppBaseException):
    """Errors originating from broker connectivity or protocol."""

    def __init__(self, message: str, code: str = "BROKER_ERROR") -> None:
        super().__init__(message, code=code)


class BrokerConnectionError(BrokerError):
    def __init__(self, message: str = "No se pudo conectar al broker") -> None:
        super().__init__(message, code="BROKER_CONNECTION_ERROR")


class InsufficientMarginError(BrokerError):
    def __init__(self, message: str = "Margen insuficiente para abrir posición") -> None:
        super().__init__(message, code="INSUFFICIENT_MARGIN")


class RiskLimitExceededError(AppBaseException):
    """Errors raised when a trade or state violates risk guardrails."""

    def __init__(self, message: str = "Límite de riesgo excedido", code: str = "RISK_LIMIT_EXCEEDED") -> None:
        super().__init__(message, code=code)


class CircuitBreakerTriggeredError(RiskLimitExceededError):
    def __init__(self, setup: str) -> None:
        super().__init__(
            f"Circuit breaker activado para el setup '{setup}'. Nuevas entradas suspendidas.",
            code="CIRCUIT_BREAKER_TRIGGERED",
        )


class ValidationError(AppBaseException):
    """Errors raised when input payload or configuration is invalid."""

    def __init__(self, message: str, code: str = "VALIDATION_ERROR") -> None:
        super().__init__(message, code=code)


class EntityNotFoundError(AppBaseException):
    """Errors raised when a requested resource is not found."""

    def __init__(self, entity_name: str, identifier: str) -> None:
        super().__init__(
            f"{entity_name} con identificador '{identifier}' no encontrado.",
            code="ENTITY_NOT_FOUND",
        )
