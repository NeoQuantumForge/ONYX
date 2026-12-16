"""Local laboratory authentication, session cookies, CSRF protection, and WebSocket origin checks."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from dataclasses import dataclass
from pathlib import Path

from fastapi import Request, WebSocket

from app.core.errors import AuthenticationError

SESSION_COOKIE_NAME = "onyx_session"
CSRF_HEADER_NAME = "X-ONYX-CSRF"
SESSION_TTL_SECONDS = 12 * 3600


@dataclass(frozen=True)
class SessionClaims:
    """Verified local operator session claims."""

    actor: str
    csrf_token: str
    issued_at: int


class TokenManager:
    """Manages local laboratory authentication with seamless loopback default and opt-in token mode."""

    def __init__(
        self,
        token_file: Path,
        *,
        cors_origins: list[str],
        ws_require_auth: bool = False,
        auth_mode: str = "local",
    ) -> None:
        self.token_file = token_file
        self.cors_origins = frozenset(origin.rstrip("/") for origin in cors_origins)
        self.ws_require_auth = ws_require_auth
        self.auth_mode = "token" if auth_mode == "token" else "local"
        self._bootstrap_token = self._load_or_create_token(token_file)
        self._signing_key = hashlib.sha256(
            b"onyx-session-v1:" + self._bootstrap_token.encode("utf-8")
        ).digest()

    @staticmethod
    def _load_or_create_token(token_file: Path) -> str:
        token_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if token_file.exists():
            os.chmod(token_file, 0o600)
            existing = token_file.read_text(encoding="utf-8").strip()
            if len(existing) >= 32:
                return existing

        new_token = secrets.token_urlsafe(32)
        fd = os.open(str(token_file), os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
        try:
            os.write(fd, (new_token + "\n").encode("utf-8"))
        finally:
            os.close(fd)
        return new_token

    def rotate_token(self) -> str:
        """Rotate bootstrap token on disk and invalidate all existing cookie sessions."""
        self.token_file.unlink(missing_ok=True)
        self._bootstrap_token = self._load_or_create_token(self.token_file)
        self._signing_key = hashlib.sha256(
            b"onyx-session-v1:" + self._bootstrap_token.encode("utf-8")
        ).digest()
        return self._bootstrap_token

    def verify_bootstrap_token(self, candidate: str) -> bool:
        return hmac.compare_digest(candidate.strip(), self._bootstrap_token)

    def create_session_cookie(
        self, *, now: int | None = None, actor: str = "cookie-session"
    ) -> tuple[str, SessionClaims]:
        issued = int(time.time()) if now is None else now
        nonce = secrets.token_urlsafe(18)
        csrf = secrets.token_urlsafe(24)
        payload = f"{issued}.{nonce}.{csrf}"
        sig = hmac.new(self._signing_key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        claims = SessionClaims(actor=actor, csrf_token=csrf, issued_at=issued)
        return f"{payload}.{sig}", claims

    def verify_session_cookie(self, cookie_value: str, *, now: int | None = None) -> SessionClaims | None:
        parts = cookie_value.split(".")
        if len(parts) != 4:
            return None
        issued_raw, nonce, csrf, sig = parts
        try:
            issued = int(issued_raw)
        except ValueError:
            return None
        current = int(time.time()) if now is None else now
        if current - issued > SESSION_TTL_SECONDS or issued > current + 60:
            return None
        payload = f"{issued}.{nonce}.{csrf}"
        expected = hmac.new(self._signing_key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        actor = "local-operator" if self.auth_mode == "local" else "cookie-session"
        return SessionClaims(actor=actor, csrf_token=csrf, issued_at=issued)

    def inspect_request_session(self, request: Request) -> SessionClaims | None:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            candidate = auth_header[7:].strip()
            if self.verify_bootstrap_token(candidate):
                return SessionClaims(actor="bearer-token", csrf_token="", issued_at=int(time.time()))
        raw_cookie = request.cookies.get(SESSION_COOKIE_NAME)
        if raw_cookie:
            return self.verify_session_cookie(raw_cookie)
        return None

    def is_origin_allowed(self, origin: str | None) -> bool:
        return origin is None or origin.rstrip("/") in self.cors_origins

    def require_mutation_auth(self, request: Request) -> str:
        """Enforce cross-origin checks always; require token/cookie+CSRF only in opt-in token mode."""
        origin = request.headers.get("origin")
        if not self.is_origin_allowed(origin):
            raise AuthenticationError(
                f"Origin '{origin}' is not permitted for state-changing requests.",
                code="ORIGIN_FORBIDDEN",
                status=403,
            )

        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            candidate = auth_header[7:].strip()
            if self.verify_bootstrap_token(candidate):
                return "bearer-token"
            if self.auth_mode == "token":
                raise AuthenticationError("Invalid Bearer token.", code="INVALID_TOKEN", status=401)

        if self.auth_mode == "local":
            raw_cookie = request.cookies.get(SESSION_COOKIE_NAME)
            if raw_cookie:
                claims = self.verify_session_cookie(raw_cookie)
                if claims is not None:
                    return claims.actor
            return "local-operator"

        raw_cookie = request.cookies.get(SESSION_COOKIE_NAME)
        if not raw_cookie:
            raise AuthenticationError(
                "Authentication required. Exchange the local bootstrap token via POST /api/v1/auth/exchange "
                "or pass Authorization: Bearer <token>.",
                code="AUTHENTICATION_REQUIRED",
                status=401,
            )

        claims = self.verify_session_cookie(raw_cookie)
        if claims is None:
            raise AuthenticationError(
                "Session cookie expired or invalid.", code="SESSION_INVALID", status=401
            )

        csrf_header = request.headers.get(CSRF_HEADER_NAME, "")
        if not csrf_header or not hmac.compare_digest(csrf_header, claims.csrf_token):
            raise AuthenticationError(
                f"Missing or invalid {CSRF_HEADER_NAME} header for cookie-authenticated mutation.",
                code="CSRF_VALIDATION_FAILED",
                status=403,
            )
        return claims.actor

    def verify_websocket(self, websocket: WebSocket) -> tuple[bool, str | None, str]:
        """Validate WebSocket Origin and optional session/subprotocol credentials.

        Returns (allowed, selected_subprotocol, actor).
        """
        origin = websocket.headers.get("origin")
        if origin is not None and origin.rstrip("/") not in self.cors_origins:
            return False, None, "rejected-origin"

        subprotocols_raw = websocket.headers.get("sec-websocket-protocol", "")
        subprotocols = [item.strip() for item in subprotocols_raw.split(",") if item.strip()]
        selected_subproto = "onyx.v1" if "onyx.v1" in subprotocols else None

        # Check cookie session first
        raw_cookie = websocket.cookies.get(SESSION_COOKIE_NAME)
        if raw_cookie:
            claims = self.verify_session_cookie(raw_cookie)
            if claims is not None:
                return True, selected_subproto, claims.actor

        # Check subprotocol token (`onyx.v1, <token>`)
        for proto in subprotocols:
            if proto != "onyx.v1" and self.verify_bootstrap_token(proto):
                return True, "onyx.v1", "ws-subprotocol-token"

        if self.ws_require_auth:
            return False, None, "unauthenticated"
        return True, selected_subproto, "local-observer"
