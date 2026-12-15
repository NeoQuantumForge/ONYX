"""Authentication routes for exchanging the local 0600 bootstrap token for a SameSite=Strict cookie."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from app.api.schemas import LogoutResponse, TokenExchangeResponse, TokenRotateResponse
from app.core.config import Settings
from app.core.errors import AuthenticationError
from app.core.permissions import require_operator
from app.core.security import SESSION_COOKIE_NAME, SESSION_TTL_SECONDS, TokenManager
from app.database.engine import DatabaseManager
from app.database.repositories.system import AuditRepository

router = APIRouter(prefix="/auth", tags=["authentication"])


class TokenExchangeRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)


class AuthStatusResponse(BaseModel):
    authenticated: bool
    actor: str | None = None
    csrf_token: str | None = None
    token_file_hint: str


@router.get("/status", response_model=AuthStatusResponse)
async def get_auth_status(request: Request) -> AuthStatusResponse:
    """Inspect current caller authentication status without ever exposing the bootstrap token."""
    manager: TokenManager = request.app.state.token_manager
    settings: Settings = request.app.state.settings
    claims = manager.inspect_request_session(request)
    return AuthStatusResponse(
        authenticated=claims is not None,
        actor=claims.actor if claims is not None else None,
        csrf_token=claims.csrf_token if claims is not None and claims.csrf_token else None,
        token_file_hint=str(settings.resolved_api_token_file),
    )


@router.post("/exchange", response_model=TokenExchangeResponse)
async def exchange_bootstrap_token(
    body: TokenExchangeRequest,
    request: Request,
    response: Response,
) -> TokenExchangeResponse:
    """Exchange the local bootstrap token for an HttpOnly, SameSite=Strict cookie and CSRF token."""
    manager: TokenManager = request.app.state.token_manager
    db: DatabaseManager = request.app.state.db

    origin = request.headers.get("origin")
    if origin is not None and origin.rstrip("/") not in manager.cors_origins:
        raise AuthenticationError(
            "Origin not permitted for session exchange.", code="ORIGIN_FORBIDDEN", status=403
        )

    if not manager.verify_bootstrap_token(body.token):
        async with db.write_session() as session:
            await AuditRepository.record(
                session,
                actor="unauthenticated",
                action="auth.exchange",
                target="session",
                outcome="denied",
                details={"reason": "invalid_bootstrap_token"},
            )
        raise AuthenticationError("Invalid local bootstrap token.", code="INVALID_TOKEN", status=401)

    cookie_val, claims = manager.create_session_cookie()
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=cookie_val,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
        path="/",
    )
    async with db.write_session() as session:
        await AuditRepository.record(
            session,
            actor=claims.actor,
            action="auth.exchange",
            target="session",
            outcome="ok",
        )
    return TokenExchangeResponse(
        authenticated=True,
        actor=claims.actor,
        csrf_token=claims.csrf_token,
    )


@router.post("/rotate", response_model=TokenRotateResponse)
async def rotate_bootstrap_token(
    request: Request,
    response: Response,
    actor: str = Depends(require_operator),
) -> TokenRotateResponse:
    """Rotate the 0600 local bootstrap token, invalidating all prior sessions and issuing a fresh one."""
    manager: TokenManager = request.app.state.token_manager
    settings: Settings = request.app.state.settings
    db: DatabaseManager = request.app.state.db

    manager.rotate_token()
    cookie_val, claims = manager.create_session_cookie()
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=cookie_val,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
        path="/",
    )
    async with db.write_session() as session:
        await AuditRepository.record(
            session,
            actor=actor,
            action="auth.rotate_token",
            target="bootstrap_token",
            outcome="ok",
            details={"token_file": str(settings.resolved_api_token_file)},
        )
    return TokenRotateResponse(
        rotated=True,
        authenticated=True,
        actor=claims.actor,
        csrf_token=claims.csrf_token,
        token_file_hint=str(settings.resolved_api_token_file),
    )


@router.post("/logout", response_model=LogoutResponse)
async def logout_session(
    request: Request,
    response: Response,
    actor: str = Depends(require_operator),
) -> LogoutResponse:
    db: DatabaseManager = request.app.state.db
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    async with db.write_session() as session:
        await AuditRepository.record(
            session,
            actor=actor,
            action="auth.logout",
            target="session",
            outcome="ok",
        )
    return LogoutResponse(authenticated=False)
