"""Authentication routes with seamless local-lab auto-session default and opt-in token mode."""

from __future__ import annotations

from typing import Literal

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
    token: str = Field(default="", max_length=256)


class AuthStatusResponse(BaseModel):
    authenticated: bool
    actor: str | None = None
    csrf_token: str | None = None
    auth_mode: Literal["local", "token"] = "local"
    token_file_hint: str


@router.get("/status", response_model=AuthStatusResponse)
async def get_auth_status(request: Request, response: Response) -> AuthStatusResponse:
    """Inspect current caller authentication status without ever exposing the bootstrap token.

    In default `local` mode, auto-issues a local loopback operator cookie session so UI and
    local scripts work seamlessly with zero manual token entry.
    """
    manager: TokenManager = request.app.state.token_manager
    settings: Settings = request.app.state.settings
    claims = manager.inspect_request_session(request)

    if manager.auth_mode == "local" and claims is None:
        if manager.is_origin_allowed(request.headers.get("origin")):
            cookie_val, claims = manager.create_session_cookie(actor="local-operator")
            response.set_cookie(
                key=SESSION_COOKIE_NAME,
                value=cookie_val,
                max_age=SESSION_TTL_SECONDS,
                httponly=True,
                samesite="strict",
                secure=request.url.scheme == "https",
                path="/",
            )
            return AuthStatusResponse(
                authenticated=True,
                actor=claims.actor,
                csrf_token=claims.csrf_token,
                auth_mode="local",
                token_file_hint=str(settings.resolved_api_token_file),
            )
        return AuthStatusResponse(
            authenticated=False,
            actor=None,
            csrf_token=None,
            auth_mode="local",
            token_file_hint=str(settings.resolved_api_token_file),
        )

    return AuthStatusResponse(
        authenticated=claims is not None,
        actor=claims.actor if claims is not None else None,
        csrf_token=claims.csrf_token if claims is not None and claims.csrf_token else None,
        auth_mode="token" if manager.auth_mode == "token" else "local",
        token_file_hint=str(settings.resolved_api_token_file),
    )


@router.post("/exchange", response_model=TokenExchangeResponse)
async def exchange_bootstrap_token(
    request: Request,
    response: Response,
    body: TokenExchangeRequest | None = None,
) -> TokenExchangeResponse:
    """Issue an HttpOnly, SameSite=Strict operator session cookie and CSRF token.

    In `local` mode, accepts local loopback exchange without rejecting stale/missing tokens.
    In opt-in `token` mode, strictly validates the 0600 local bootstrap token.
    """
    manager: TokenManager = request.app.state.token_manager
    db: DatabaseManager = request.app.state.db
    supplied_token = body.token.strip() if body is not None else ""

    if not manager.is_origin_allowed(request.headers.get("origin")):
        raise AuthenticationError(
            "Origin not permitted for session exchange.", code="ORIGIN_FORBIDDEN", status=403
        )

    if manager.auth_mode == "token":
        if len(supplied_token) < 16 or not manager.verify_bootstrap_token(supplied_token):
            async with db.write_session() as session:
                await AuditRepository.record(
                    session,
                    actor="unauthenticated",
                    action="auth.exchange",
                    target="session",
                    outcome="denied",
                    details={"reason": "invalid_bootstrap_token"},
                )
            raise AuthenticationError(
                "Invalid local bootstrap token.", code="INVALID_TOKEN", status=401
            )
        actor_name = "cookie-session"
    else:
        actor_name = (
            "cookie-session"
            if supplied_token and manager.verify_bootstrap_token(supplied_token)
            else "local-operator"
        )

    cookie_val, claims = manager.create_session_cookie(actor=actor_name)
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
    cookie_actor = "local-operator" if manager.auth_mode == "local" else "cookie-session"
    cookie_val, claims = manager.create_session_cookie(actor=cookie_actor)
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
