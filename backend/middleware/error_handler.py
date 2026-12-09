"""Global exception handling and error middleware for FastAPI."""

from __future__ import annotations

import logging
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from backend.errors.base import AppBaseException, EntityNotFoundError, RiskLimitExceededError, ValidationError

logger = logging.getLogger("APIErrorHandler")


def register_error_handlers(app: FastAPI) -> None:
    """Registers standard domain exception translators into the FastAPI application."""

    @app.exception_handler(ValidationError)
    async def validation_exception_handler(_: Request, exc: ValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"error": exc.code, "detail": exc.message},
        )

    @app.exception_handler(EntityNotFoundError)
    async def not_found_exception_handler(_: Request, exc: EntityNotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error": exc.code, "detail": exc.message},
        )

    @app.exception_handler(RiskLimitExceededError)
    async def risk_limit_exception_handler(_: Request, exc: RiskLimitExceededError) -> JSONResponse:
        logger.warning("Operación rechazada por límites de riesgo: %s", exc.message)
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={"error": exc.code, "detail": exc.message},
        )

    @app.exception_handler(AppBaseException)
    async def app_base_exception_handler(_: Request, exc: AppBaseException) -> JSONResponse:
        logger.error("Error de aplicación no capturado: %s", exc.message)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"error": exc.code, "detail": exc.message},
        )
