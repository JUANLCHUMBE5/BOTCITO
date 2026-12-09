"""Middleware package export."""

from backend.middleware.auth import create_token_auth_dependency
from backend.middleware.error_handler import register_error_handlers

__all__ = ["create_token_auth_dependency", "register_error_handlers"]
