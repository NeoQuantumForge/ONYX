"""FastAPI dependency helpers for enforcing operator permissions on routes."""

from __future__ import annotations

from typing import cast

from fastapi import Request

from app.core.security import TokenManager


def require_operator(request: Request) -> str:
    """FastAPI dependency enforcing authenticated operator access on mutating endpoints."""
    manager = cast(TokenManager, request.app.state.token_manager)
    return manager.require_mutation_auth(request)
