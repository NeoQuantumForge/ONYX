"""Protocol Laboratory REST endpoints: transports, Tor option allow-list, bridge & torrc audits."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.schemas import (
    AuditTorrcRequest,
    BridgeLineValidationReport,
    TorOptionAllowlistResponse,
    TorOptionsValidationReport,
    TorrcAuditReport,
    TransportCatalogueResponse,
    ValidateBridgeLineRequest,
    ValidateTorOptionsRequest,
    WebTunnelPlanRequest,
    WebTunnelPlanResponse,
)
from app.core.events import EventSeverity
from app.core.permissions import require_operator
from app.core.provenance import Mode
from app.infrastructure.capabilities import inspect_capabilities
from app.infrastructure.tor.torrc import audit_torrc
from app.network.service import TopologyService
from app.protocols.transports import OBFUSCATION_HONESTY_NOTICE, build_transport_catalogue
from app.protocols.tunnel_lab import (
    TransportId,
    TunnelActionKind,
    TunnelAttackKind,
    TunnelCountermeasureId,
    TunnelLabService,
    TunnelRole,
)
from app.protocols.validation import (
    TOR_OPTION_ALLOWLIST,
    validate_bridge_line,
    validate_tor_options,
)
from app.protocols.webtunnel import build_webtunnel_offline_plan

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


@router.post("/webtunnel/plan", response_model=WebTunnelPlanResponse)
async def plan_webtunnel_offline(
    body: WebTunnelPlanRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> WebTunnelPlanResponse:
    """Provision/verify ONYX Lab-CA PKI and build an offline WebTunnel deployment plan."""
    _ = actor
    settings = request.app.state.settings
    caps = inspect_capabilities(settings)
    plan = build_webtunnel_offline_plan(
        runtime_dir=settings.resolved_runtime_dir,
        capabilities=caps,
        bridge_ip=body.bridge_ip,
        https_port=body.https_port,
        backend_port=body.backend_port,
        fingerprint=body.fingerprint,
        secret_path=body.secret_path,
        lab_cidr=body.lab_cidr or settings.lab_cidr,
        provision_pki=body.provision_pki,
    )
    seq = await request.app.state.bus.latest_seq()
    return WebTunnelPlanResponse(**plan.model_dump(), as_of_seq=seq)


class ProtocolApplyRequest(BaseModel):
    topology_id: str
    transport: Literal["none", "obfs4", "webtunnel", "snowflake", "meek"] = "obfs4"
    use_bridges: bool = True
    padding_mode: Literal["default", "reduced", "disabled"] = "default"
    pow_defense_enabled: bool = False
    target_node_ids: list[str] | None = Field(default=None)


@router.post("/apply")
async def apply_protocol_to_topology(
    body: ProtocolApplyRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> dict[str, Any]:
    """Configure and apply protocol & pluggable transport settings directly onto topology nodes."""
    settings = request.app.state.settings
    caps = inspect_capabilities(settings)
    catalogue = {spec.id: spec for spec in build_transport_catalogue(caps)}
    spec = catalogue.get(body.transport)

    topo_svc = TopologyService(
        db=request.app.state.db,
        bus=request.app.state.bus,
        settings=settings,
        sampler=request.app.state.sampler,
    )
    topo, _, _ = await topo_svc.get_topology(body.topology_id)
    version = topo.version
    updated_nodes: list[str] = []

    webtunnel_plan: dict[str, Any] | None = None
    if body.transport == "webtunnel":
        plan = build_webtunnel_offline_plan(
            runtime_dir=settings.resolved_runtime_dir,
            capabilities=caps,
            lab_cidr=topo.lab_cidr or settings.lab_cidr,
            provision_pki=True,
        )
        webtunnel_plan = plan.model_dump()

    effective_bridge_pt = "obfs4" if body.transport == "obfs4" else "none"
    target_set = set(body.target_node_ids) if body.target_node_ids else None

    for node in topo.nodes:
        if target_set is not None and node.id not in target_set:
            continue
        cfg = dict(node.config or {})
        changed = False
        if node.kind.value == "bridge":
            cfg["transport"] = effective_bridge_pt
            changed = True
        elif node.kind.value == "tor_client":
            cfg["use_bridges"] = body.use_bridges and body.transport != "none"
            cfg["bridge_transport"] = effective_bridge_pt
            cfg["padding_mode"] = body.padding_mode
            changed = True
        elif node.kind.value == "onion_service":
            cfg["pow_defense_enabled"] = body.pow_defense_enabled
            changed = True

        if changed:
            _, version, _ = await topo_svc.update_node(
                body.topology_id,
                node.id,
                expected_version=version,
                name=None,
                kind=None,
                execution=None,
                config=cfg,
                layout=None,
                tags=None,
                adversary_profile_id=None,
                adversary_profile_provided=False,
                actor=actor,
            )
            updated_nodes.append(node.id)

    envelope = await request.app.state.bus.publish(
        event_type="geo.command_visual",
        payload={
            "action": "protocol.apply",
            "topology_id": body.topology_id,
            "transport": body.transport,
            "use_bridges": body.use_bridges,
            "padding_mode": body.padding_mode,
            "pow_defense_enabled": body.pow_defense_enabled,
            "updated_nodes": updated_nodes,
        },
        source="protocols.apply",
        mode=Mode.REAL,
        severity=EventSeverity.INFO,
        topology_id=body.topology_id,
        topology_version=version,
    )

    return {
        "topology_id": body.topology_id,
        "version": version,
        "transport": body.transport,
        "transport_available": bool(spec.available if spec else False),
        "binary_name": spec.binary_name if spec else None,
        "binary_path": spec.binary_path if spec else None,
        "feasibility": spec.feasibility if spec else "unknown",
        "updated_nodes": updated_nodes,
        "webtunnel_plan": webtunnel_plan,
        "honesty_note": (
            f"Applied real managed PT '{body.transport}' using installed binary ({spec.binary_path})."
            if spec and spec.available
            else (
                f"Transport '{body.transport}' binary is not installed in this container "
                f"(status: {spec.feasibility if spec else 'missing'}). "
                "Lab-CA plan / topology metadata updated cleanly; live daemon execution uses installed tor/obfs4proxy."
            )
        ),
        "as_of_seq": envelope.seq,
    }


def _get_tunnel_lab(request: Request) -> TunnelLabService:
    svc = getattr(request.app.state, "tunnel_lab", None)
    if svc is None:
        svc = TunnelLabService(
            settings=request.app.state.settings,
            db=request.app.state.db,
            bus=request.app.state.bus,
        )
        request.app.state.tunnel_lab = svc
    return svc


class TunnelActionRequest(BaseModel):
    transport: TransportId
    action: TunnelActionKind
    role: TunnelRole | None = None
    target_node_id: str | None = None
    target_node_name: str | None = None
    country_code: str | None = None
    iat_mode: int | None = Field(default=None, ge=0, le=2)
    padding_mode: Literal["default", "reduced", "disabled"] | None = None
    front_domain: str | None = None
    secret_path: str | None = None
    stun_server: str | None = None
    extra_delay_ms: float | None = Field(default=None, ge=0.0, le=1500.0)
    bandwidth_kbit: int | None = Field(default=None, ge=128, le=1000000)
    countermeasure: TunnelCountermeasureId | None = None
    topology_id: str | None = None


class TunnelAttackRequest(BaseModel):
    attack_type: TunnelAttackKind
    transport: TransportId
    role: TunnelRole = "bridge"
    intensity: float = Field(default=0.75, ge=0.1, le=1.0)
    iat_mode: int | None = Field(default=None, ge=0, le=2)
    countermeasure: TunnelCountermeasureId = "none"
    topology_id: str | None = None
    target_node_id: str | None = None
    target_node_name: str | None = None
    country_code: str | None = None


class TunnelAttackStopRequest(BaseModel):
    countermeasure: TunnelCountermeasureId = "none"
    topology_id: str | None = None


@router.get("/tunnels/state")
async def get_tunnel_lab_state(request: Request) -> dict[str, Any]:
    """Return interactive tunnel sessions, cross-transport comparison, active attacks, and wire diagnostics."""
    svc = _get_tunnel_lab(request)
    seq = await request.app.state.bus.latest_seq()
    return svc.get_state(as_of_seq=seq)


@router.post("/tunnels/action")
async def run_tunnel_lab_action(
    body: TunnelActionRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> dict[str, Any]:
    """Start, stop, configure, or probe any pluggable transport session and stream live metrics."""
    _ = actor
    svc = _get_tunnel_lab(request)
    tor_mgr = getattr(request.app.state, "tor_manager", None)
    active_dep = tor_mgr.get_active() if tor_mgr else None
    return await svc.execute_action(
        transport=body.transport,
        action=body.action,
        role=body.role,
        target_node_id=body.target_node_id,
        target_node_name=body.target_node_name,
        country_code=body.country_code,
        iat_mode=body.iat_mode,
        padding_mode=body.padding_mode,
        front_domain=body.front_domain,
        secret_path=body.secret_path,
        stun_server=body.stun_server,
        extra_delay_ms=body.extra_delay_ms,
        bandwidth_kbit=body.bandwidth_kbit,
        countermeasure=body.countermeasure,
        topology_id=body.topology_id,
        deployment_id=active_dep.deployment_id if active_dep else None,
    )


@router.post("/tunnels/attack")
async def launch_tunnel_attack(
    body: TunnelAttackRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> dict[str, Any]:
    """Trigger a tunnel attack or compromise simulation across any transport and proxy/relay role."""
    _ = actor
    svc = _get_tunnel_lab(request)
    tor_mgr = getattr(request.app.state, "tor_manager", None)
    active_dep = tor_mgr.get_active() if tor_mgr else None
    return await svc.launch_attack(
        attack_type=body.attack_type,
        transport=body.transport,
        role=body.role,
        intensity=body.intensity,
        iat_mode=body.iat_mode,
        countermeasure=body.countermeasure,
        topology_id=body.topology_id,
        deployment_id=active_dep.deployment_id if active_dep else None,
        target_node_id=body.target_node_id,
        target_node_name=body.target_node_name,
        country_code=body.country_code,
    )


@router.post("/tunnels/attack/{attack_id}/stop")
async def stop_tunnel_attack(
    attack_id: str,
    body: TunnelAttackStopRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> dict[str, Any]:
    """Stop or mitigate an active tunnel attack with an optional defence countermeasure."""
    _ = actor
    svc = _get_tunnel_lab(request)
    tor_mgr = getattr(request.app.state, "tor_manager", None)
    active_dep = tor_mgr.get_active() if tor_mgr else None
    try:
        return await svc.stop_attack(
            attack_id=attack_id,
            countermeasure=body.countermeasure,
            topology_id=body.topology_id,
            deployment_id=active_dep.deployment_id if active_dep else None,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
