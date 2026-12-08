"""Protocol Laboratory REST endpoints: transports, Tor option allow-list, bridge & torrc audits."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.schemas import (
    AuditTorrcRequest,
    BridgeLineValidationReport,
    TorOptionAllowlistResponse,
    TorOptionsValidationReport,
    TorrcAuditReport,
    TransportCatalogueResponse,
    ValidateBridgeLineRequest,
    ValidateTorOptionsRequest,
)
from app.core.permissions import require_operator
from app.infrastructure.capabilities import inspect_capabilities
from app.infrastructure.tor.torrc import audit_torrc
from app.protocols.transports import OBFUSCATION_HONESTY_NOTICE, build_transport_catalogue
from app.protocols.validation import (
    TOR_OPTION_ALLOWLIST,
    validate_bridge_line,
    validate_tor_options,
)

router = APIRouter(prefix="/protocols", tags=["protocols"])


@router.get("/transports", response_model=TransportCatalogueResponse)
async def list_transports(request: Request) -> TransportCatalogueResponse:
    caps = inspect_capabilities(request.app.state.settings)
    seq = await request.app.state.bus.latest_seq()
    return TransportCatalogueResponse(
        transports=build_transport_catalogue(caps),
        honesty_notice=OBFUSCATION_HONESTY_NOTICE,
        as_of_seq=seq,
    )


@router.get("/options", response_model=TorOptionAllowlistResponse)
async def list_tor_options(request: Request) -> TorOptionAllowlistResponse:
    seq = await request.app.state.bus.latest_seq()
    return TorOptionAllowlistResponse(
        options=TOR_OPTION_ALLOWLIST,
        count=len(TOR_OPTION_ALLOWLIST),
        as_of_seq=seq,
    )


@router.post("/validate-options", response_model=TorOptionsValidationReport)
async def validate_options_endpoint(
    body: ValidateTorOptionsRequest,
    actor: str = Depends(require_operator),
) -> TorOptionsValidationReport:
    _ = actor
    return validate_tor_options(body.options)


@router.post("/validate-bridge-line", response_model=BridgeLineValidationReport)
async def validate_bridge_line_endpoint(
    body: ValidateBridgeLineRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> BridgeLineValidationReport:
    _ = actor
    settings = request.app.state.settings
    caps = inspect_capabilities(settings)
    return validate_bridge_line(
        body.bridge_line,
        capabilities=caps,
        lab_cidr=body.lab_cidr or settings.lab_cidr,
    )


@router.post("/audit-torrc", response_model=TorrcAuditReport)
async def audit_torrc_endpoint(
    body: AuditTorrcRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> TorrcAuditReport:
    _ = actor
    settings = request.app.state.settings
    return audit_torrc(
        body.torrc,
        lab_cidr=body.lab_cidr or settings.lab_cidr,
        isolation_level="process_only",
    )
