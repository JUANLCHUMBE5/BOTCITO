"""Authentication middleware and dependency functions for FastAPI."""

from __future__ import annotations

import hmac
from typing import Callable
from fastapi import Header, HTTPException, status


def create_token_auth_dependency(expected_token: str | None) -> Callable[[str | None], None]:
    """Factory returning a dependency that enforces constant-time Bearer token check."""

    def require_token(authorization: str | None = Header(None)) -> None:
        if not expected_token:
            return
        token = (authorization or "").removeprefix("Bearer ").strip()
        if not hmac.compare_digest(token, expected_token):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="No autorizado: Token de acceso inválido o ausente",
            )

    return require_token
