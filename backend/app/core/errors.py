"""Domain error hierarchy and RFC 9457 Problem Details translation."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class OnyxError(Exception):
    """Base structured error with stable machine-readable code and HTTP status."""

    def __init__(
        self,
        code: str,
        detail: str,
        *,
        http_status: int = 400,
        title: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.http_status = http_status
        self.title = title or code.replace("_", " ").title()
        self.extra: dict[str, Any] = extra or {}

    def to_problem_details(self, instance: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "type": f"urn:onyx:error:{self.code.lower()}",
            "title": self.title,
            "status": self.http_status,
            "detail": self.detail,
            "code": self.code,
        }
        if instance is not None:
            payload["instance"] = instance
        payload.update(self.extra)
        return payload


class CapabilityUnavailableError(OnyxError):
    """Raised when an operation requires a host tool or daemon that is unavailable."""

    def __init__(self, capability: str, reason: str, remedy: str) -> None:
        super().__init__(
            "CAPABILITY_UNAVAILABLE",
            f"Capability '{capability}' is unavailable: {reason}",
            http_status=503,
            title="Capability Unavailable",
            extra={"capability": capability, "reason": reason, "remedy": remedy},
        )


class RuntimeDirectoryError(OnyxError):
    """Raised when ONYX_RUNTIME_DIR fails POSIX filesystem, permission, or socket checks."""

    def __init__(self, detail: str, *, path: str, fstype: str | None = None) -> None:
        extra: dict[str, Any] = {"path": path}
        if fstype is not None:
            extra["fstype"] = fstype
        super().__init__(
            "INVALID_RUNTIME_DIRECTORY",
            detail,
            http_status=500,
            title="Invalid Runtime Directory",
            extra=extra,
        )


class ProvenanceViolationError(OnyxError):
    """Raised when a simulation or analysis module attempts to write 'real' provenance data."""

    def __init__(self, detail: str) -> None:
        super().__init__(
            "PROVENANCE_VIOLATION",
            detail,
            http_status=400,
            title="Provenance Policy Violation",
        )


class AdversaryVisibilityViolationError(OnyxError):
    """Raised when an adversary-scoped query or job requests data outside its observation points."""

    def __init__(
        self,
        detail: str,
        *,
        profile_id: str,
        requested_source: str,
        requested_node: str | None = None,
        requested_vantage: str | None = None,
    ) -> None:
        super().__init__(
            "ADVERSARY_VISIBILITY_VIOLATION",
            detail,
            http_status=403,
            title="Adversary Visibility Violation",
            extra={
                "profile_id": profile_id,
                "requested_source": requested_source,
                "requested_node": requested_node,
                "requested_vantage": requested_vantage,
            },
        )


class SafetyValidationError(OnyxError):
    """Raised when an attack fails pre-execution safety validation (emits experiment.refused)."""

    def __init__(self, detail: str, *, checks: list[dict[str, Any]]) -> None:
        super().__init__(
            "SAFETY_VALIDATION_FAILED",
            detail,
            http_status=422,
            title="Attack Safety Validation Failed",
            extra={"checks": checks},
        )


class AuthenticationError(OnyxError):
    """Raised when authentication or CSRF verification fails."""

    def __init__(self, detail: str, *, code: str = "AUTHENTICATION_REQUIRED", status: int = 401) -> None:
        super().__init__(code, detail, http_status=status, title="Authentication Error")


class NotFoundError(OnyxError):
    """Raised when a requested resource does not exist."""

    def __init__(self, resource: str, identifier: str) -> None:
        super().__init__(
            "RESOURCE_NOT_FOUND",
            f"{resource} '{identifier}' was not found.",
            http_status=404,
            title="Resource Not Found",
            extra={"resource": resource, "id": identifier},
        )


class PreconditionRequiredError(OnyxError):
    """Raised when a versioned mutation omits the required If-Match header."""

    def __init__(self, resource: str, identifier: str) -> None:
        super().__init__(
            "PRECONDITION_REQUIRED",
            f"Mutating {resource} '{identifier}' requires an If-Match header with the current version.",
            http_status=428,
            title="Precondition Required",
            extra={"resource": resource, "id": identifier},
        )


class TopologyVersionConflictError(OnyxError):
    """Raised when an If-Match version does not match the persisted topology version."""

    def __init__(self, topology_id: str, expected_version: int, current_version: int) -> None:
        super().__init__(
            "TOPOLOGY_VERSION_CONFLICT",
            (
                f"Topology '{topology_id}' is at version {current_version}, "
                f"but If-Match specified version {expected_version}. Refetch the latest snapshot and retry."
            ),
            http_status=409,
            title="Topology Version Conflict",
            extra={
                "topology_id": topology_id,
                "expected_version": expected_version,
                "current_version": current_version,
            },
        )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach RFC 9457 problem+json exception handlers to a FastAPI application."""

    @app.exception_handler(OnyxError)
    async def handle_onyx_error(request: Request, exc: OnyxError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.http_status,
            content=exc.to_problem_details(instance=str(request.url.path)),
            media_type="application/problem+json",
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "type": "urn:onyx:error:validation_error",
                "title": "Request Validation Failed",
                "status": 422,
                "detail": "One or more request parameters failed schema validation.",
                "code": "VALIDATION_ERROR",
                "instance": str(request.url.path),
                "errors": exc.errors(),
            },
            media_type="application/problem+json",
        )
