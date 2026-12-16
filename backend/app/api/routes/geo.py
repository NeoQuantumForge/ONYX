"""Phase 14 Geo-Infrastructure, Subsea Cables, Satellites, Censorship, Conflux & Command Dock REST API."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from app.core.permissions import require_operator
from app.geo.agency_tradecraft import (
    AgencyOperationAction,
    AgencyOperationId,
    AgencyProfileId,
    SatelliteAttackMode,
)
from app.geo.bgp import BgpTargetRole
from app.geo.cables import CableStatus, export_submarine_cables_geojson
from app.geo.circuit_padding import PaddingMachineProfile
from app.geo.countries import COUNTRIES_CATALOGUE
from app.geo.impact import compute_failure_impact_report
from app.geo.physics import TransportPreference
from app.geo.satellites import OrbitalShell, SatelliteStatus
from app.geo.service import (
    BypassMethod,
    CensorshipMode,
    GeoInfrastructureService,
    GlobeCommandId,
)

router = APIRouter(prefix="/geo", tags=["geo"])


class _StrictReq(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GeoBuildTopologyRequest(_StrictReq):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=1000)
    tor_backend: Literal["loopback", "namespaced"] = "namespaced"
    clients: int = Field(default=1, ge=1, le=24)
    bridges: int = Field(default=1, ge=0, le=16)
    guards: int = Field(default=2, ge=1, le=24)
    middles: int = Field(default=2, ge=1, le=24)
    exits: int = Field(default=2, ge=1, le=24)
    onion_services: int = Field(default=1, ge=0, le=12)
    authorities: int = Field(default=2, ge=1, le=5)
    country_codes: list[str] | None = Field(default=None, max_length=48)
    role_countries: dict[str, list[str]] | None = None
    apply_physics: bool = True


class GeoPinNodeCountryRequest(_StrictReq):
    country_code: str = Field(pattern=r"^[A-Za-z]{2}$")
    apply_physics: bool = True


class GeoCableToggleRequest(_StrictReq):
    status: CableStatus | None = None
    topology_id: str | None = None


class GeoSatelliteToggleRequest(_StrictReq):
    status: SatelliteStatus | None = None
    topology_id: str | None = None


class GeoNodeTransportRequest(_StrictReq):
    transport: TransportPreference
    topology_id: str | None = None


class GeoCensorshipRequest(_StrictReq):
    mode: CensorshipMode
    topology_id: str | None = None


class GeoCensorshipBypassRequest(_StrictReq):
    method: BypassMethod
    topology_id: str | None = None


class GeoConfluxEnableRequest(_StrictReq):
    topology_id: str | None = None
    client_node_id: str | None = None
    exit_node_id: str | None = None


class GeoCommandRequest(_StrictReq):
    command_id: GlobeCommandId
    topology_id: str | None = None
    target_node_id: str | None = None


class GeoCommandClearRequest(_StrictReq):
    command_id: GlobeCommandId | None = None


class GeoBgpHijackRequest(_StrictReq):
    rogue_country_code: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$")
    rogue_as: str | None = Field(default=None, pattern=r"^AS[0-9]{1,10}$")
    target_role: BgpTargetRole = "guard"
    target_node_id: str | None = None
    asymmetric_raptor: bool | None = None
    topology_id: str | None = None


class GeoAsymmetricRaptorRequest(_StrictReq):
    enabled: bool
    topology_id: str | None = None


class GeoBgpClearRequest(_StrictReq):
    topology_id: str | None = None


class GeoRpkiToggleRequest(_StrictReq):
    enabled: bool
    topology_id: str | None = None


class GeoOnionFloodRequest(_StrictReq):
    active: bool
    flood_rate_rps: int | None = Field(default=None, ge=50, le=10_000)
    legit_client_rate_rps: int | None = Field(default=None, ge=1, le=500)
    botnet_sources: int | None = Field(default=None, ge=1, le=10)
    target_onion_node_id: str | None = None
    topology_id: str | None = None


class GeoOnionPowDefenseRequest(_StrictReq):
    pow_enabled: bool | None = None
    pow_queue_rate: int | None = Field(default=None, ge=1, le=50_000)
    pow_queue_burst: int | None = Field(default=None, ge=1, le=250_000)
    intro_dos_enabled: bool | None = None
    intro_dos_rate_per_sec: int | None = Field(default=None, ge=1, le=10_000)
    intro_dos_burst_per_sec: int | None = Field(default=None, ge=1, le=50_000)
    target_onion_node_id: str | None = None
    topology_id: str | None = None


class GeoCircuitPaddingRequest(_StrictReq):
    enabled: bool
    profile: PaddingMachineProfile | None = None
    gap_threshold_ms: float | None = Field(default=None, ge=5.0, le=500.0)
    max_padding_overhead_pct: float | None = Field(default=None, ge=5.0, le=150.0)
    target_hs_obfuscation: bool | None = None
    topology_id: str | None = None


class GeoResearchBundleExportRequest(_StrictReq):
    topology_id: str | None = None


class GeoLiveWorldToggleRequest(_StrictReq):
    enabled: bool
    force_refresh: bool = False


class GeoAgencyProfileRequest(_StrictReq):
    profile_id: AgencyProfileId
    custom_countries: list[str] | None = Field(default=None, max_length=48)
    topology_id: str | None = None


class GeoAgencyOperationRequest(_StrictReq):
    operation_id: AgencyOperationId
    action: AgencyOperationAction
    cable_id: str | None = None
    satellite_id: str | None = None
    spoof_mode: SatelliteAttackMode | None = None
    topology_id: str | None = None


class GeoCountryItem(BaseModel):
    code: str
    iso3: str
    name: str
    region: str
    lat: float
    lon: float
    as_number: str
    as_org: str
    jurisdiction_bloc: Literal["five_eyes", "nine_eyes", "fourteen_eyes", "non_aligned"]
    hub_city: str


class GeoCountriesListResponse(BaseModel):
    countries: list[GeoCountryItem]
    count: int


class GeoStateResponse(BaseModel):
    topology_id: str | None
    deployment_id: str | None
    namespaced_active: bool
    countries: list[dict[str, Any]]
    cables: list[dict[str, Any]]
    satellites: list[dict[str, Any]]
    satellite_shells: dict[str, Any]
    censorship: dict[str, Any]
    nodes: dict[str, Any]
    link_physics: dict[str, Any]
    jurisdiction_risks: list[dict[str, Any]]
    conflux: dict[str, Any]
    active_commands: list[dict[str, Any]]
    recent_failovers: list[dict[str, Any]]
    bgp_hijack: dict[str, Any]
    rpki_defense: dict[str, Any]
    onion_pow: dict[str, Any]
    circuit_padding: dict[str, Any]
    circuit_xrays: list[dict[str, Any]]
    live_world: dict[str, Any]
    agency_tradecraft: dict[str, Any]
    as_of_seq: int


class GeoActionResponse(BaseModel):
    model_config = ConfigDict(extra="allow")
    as_of_seq: int


def _geo_service(request: Request) -> GeoInfrastructureService:
    svc: GeoInfrastructureService = request.app.state.geo_service
    return svc


@router.get("/state", response_model=GeoStateResponse)
async def get_geo_state(
    request: Request,
    topology_id: str | None = Query(default=None),
) -> GeoStateResponse:
    res = await _geo_service(request).get_state(topology_id=topology_id)
    return GeoStateResponse(**res)


@router.get("/countries", response_model=GeoCountriesListResponse)
async def list_geo_countries() -> GeoCountriesListResponse:
    items = [
        GeoCountryItem(
            code=c.code,
            iso3=c.iso3,
            name=c.name,
            region=c.region,
            lat=c.lat,
            lon=c.lon,
            as_number=c.as_number,
            as_org=c.as_org,
            jurisdiction_bloc=c.jurisdiction_bloc,
            hub_city=c.hub_city,
        )
        for c in COUNTRIES_CATALOGUE
    ]
    return GeoCountriesListResponse(countries=items, count=len(items))


@router.get("/cables/geojson")
async def get_submarine_cables_geojson() -> dict[str, Any]:
    return export_submarine_cables_geojson()


@router.post("/topologies/build", response_model=GeoActionResponse, status_code=201)
async def build_multi_country_topology(
    body: GeoBuildTopologyRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    res = await _geo_service(request).build_multi_country_topology(
        name=body.name,
        description=body.description,
        tor_backend=body.tor_backend,
        clients=body.clients,
        bridges=body.bridges,
        guards=body.guards,
        middles=body.middles,
        exits=body.exits,
        onion_services=body.onion_services,
        authorities=body.authorities,
        country_codes=body.country_codes,
        role_countries=body.role_countries,
        apply_physics=body.apply_physics,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.patch("/topologies/{topology_id}/nodes/{node_id}/country", response_model=GeoActionResponse)
async def pin_node_country(
    topology_id: str,
    node_id: str,
    body: GeoPinNodeCountryRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    res = await _geo_service(request).pin_node_country(
        topology_id=topology_id,
        node_id=node_id,
        country_code=body.country_code,
        apply_physics=body.apply_physics,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/topologies/{topology_id}/apply-physics", response_model=GeoActionResponse)
async def apply_topology_physics(
    topology_id: str,
    request: Request,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    res = await _geo_service(request).apply_distance_physics(
        topology_id=topology_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/cables/{cable_id}/toggle", response_model=GeoActionResponse)
async def toggle_submarine_cable(
    cable_id: str,
    request: Request,
    body: GeoCableToggleRequest | None = None,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    req = body or GeoCableToggleRequest()
    res = await _geo_service(request).toggle_cable(
        cable_id=cable_id,
        status=req.status,
        topology_id=req.topology_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/satellites/{satellite_id}/toggle", response_model=GeoActionResponse)
async def toggle_satellite(
    satellite_id: str,
    request: Request,
    body: GeoSatelliteToggleRequest | None = None,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    req = body or GeoSatelliteToggleRequest()
    res = await _geo_service(request).toggle_satellite(
        satellite_id=satellite_id,
        status=req.status,
        topology_id=req.topology_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/satellites/shell/{shell}/toggle", response_model=GeoActionResponse)
async def toggle_satellite_shell(
    shell: OrbitalShell,
    request: Request,
    body: GeoSatelliteToggleRequest | None = None,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    req = body or GeoSatelliteToggleRequest()
    res = await _geo_service(request).toggle_satellite_shell(
        shell=shell,
        status=req.status,
        topology_id=req.topology_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/nodes/{node_id}/transport", response_model=GeoActionResponse)
async def set_node_transport(
    node_id: str,
    body: GeoNodeTransportRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    res = await _geo_service(request).set_node_transport(
        node_id=node_id,
        transport=body.transport,
        topology_id=body.topology_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/censorship/{country_code}", response_model=GeoActionResponse)
async def set_country_censorship(
    country_code: str,
    body: GeoCensorshipRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    res = await _geo_service(request).set_country_censorship(
        country_code=country_code,
        mode=body.mode,
        topology_id=body.topology_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/censorship/{country_code}/bypass", response_model=GeoActionResponse)
async def set_country_censorship_bypass(
    country_code: str,
    body: GeoCensorshipBypassRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    res = await _geo_service(request).set_country_bypass(
        country_code=country_code,
        method=body.method,
        topology_id=body.topology_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/conflux/enable", response_model=GeoActionResponse)
async def enable_conflux(
    request: Request,
    body: GeoConfluxEnableRequest | None = None,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    req = body or GeoConfluxEnableRequest()
    res = await _geo_service(request).enable_conflux(
        topology_id=req.topology_id,
        client_node_id=req.client_node_id,
        exit_node_id=req.exit_node_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/conflux/disable", response_model=GeoActionResponse)
async def disable_conflux(
    request: Request,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    res = await _geo_service(request).disable_conflux(actor=actor)
    return GeoActionResponse(**res)


@router.post("/command", response_model=GeoActionResponse)
async def execute_globe_command(
    body: GeoCommandRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    res = await _geo_service(request).execute_globe_command(
        command_id=body.command_id,
        topology_id=body.topology_id,
        target_node_id=body.target_node_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/command/clear", response_model=GeoActionResponse)
async def clear_globe_command(
    request: Request,
    body: GeoCommandClearRequest | None = None,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    req = body or GeoCommandClearRequest()
    res = await _geo_service(request).clear_globe_command(
        command_id=req.command_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/bgp/hijack", response_model=GeoActionResponse)
async def trigger_bgp_hijack(
    request: Request,
    body: GeoBgpHijackRequest | None = None,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    req = body or GeoBgpHijackRequest()
    res = await _geo_service(request).trigger_bgp_hijack(
        rogue_country_code=req.rogue_country_code,
        rogue_as=req.rogue_as,
        target_role=req.target_role,
        target_node_id=req.target_node_id,
        asymmetric_raptor=req.asymmetric_raptor,
        topology_id=req.topology_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/bgp/raptor", response_model=GeoActionResponse)
async def toggle_asymmetric_raptor(
    body: GeoAsymmetricRaptorRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    res = await _geo_service(request).set_asymmetric_raptor(
        enabled=body.enabled,
        topology_id=body.topology_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/bgp/clear", response_model=GeoActionResponse)
async def clear_bgp_hijack(
    request: Request,
    body: GeoBgpClearRequest | None = None,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    req = body or GeoBgpClearRequest()
    res = await _geo_service(request).clear_bgp_hijack(
        topology_id=req.topology_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/rpki/toggle", response_model=GeoActionResponse)
async def toggle_rpki_counter_raptor(
    body: GeoRpkiToggleRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    res = await _geo_service(request).set_rpki_counter_raptor(
        enabled=body.enabled,
        topology_id=body.topology_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/onion-pow/flood", response_model=GeoActionResponse)
async def set_onion_intro_flood(
    body: GeoOnionFloodRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    res = await _geo_service(request).set_onion_intro_flood(
        active=body.active,
        flood_rate_rps=body.flood_rate_rps,
        legit_client_rate_rps=body.legit_client_rate_rps,
        botnet_sources=body.botnet_sources,
        target_onion_node_id=body.target_onion_node_id,
        topology_id=body.topology_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/onion-pow/defense", response_model=GeoActionResponse)
async def set_onion_pow_defense(
    body: GeoOnionPowDefenseRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    res = await _geo_service(request).set_onion_pow_defense(
        pow_enabled=body.pow_enabled,
        pow_queue_rate=body.pow_queue_rate,
        pow_queue_burst=body.pow_queue_burst,
        intro_dos_enabled=body.intro_dos_enabled,
        intro_dos_rate_per_sec=body.intro_dos_rate_per_sec,
        intro_dos_burst_per_sec=body.intro_dos_burst_per_sec,
        target_onion_node_id=body.target_onion_node_id,
        topology_id=body.topology_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/circuit-padding/toggle", response_model=GeoActionResponse)
async def toggle_circuit_padding(
    body: GeoCircuitPaddingRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    res = await _geo_service(request).set_circuit_padding(
        enabled=body.enabled,
        profile=body.profile,
        gap_threshold_ms=body.gap_threshold_ms,
        max_padding_overhead_pct=body.max_padding_overhead_pct,
        target_hs_obfuscation=body.target_hs_obfuscation,
        topology_id=body.topology_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.get("/circuits/xray", response_model=GeoActionResponse)
async def get_circuit_xrays(
    request: Request,
    topology_id: str | None = Query(default=None),
) -> GeoActionResponse:
    res = await _geo_service(request).get_circuit_xrays(topology_id=topology_id)
    return GeoActionResponse(**res)


@router.post("/research-bundle/export", response_model=GeoActionResponse)
async def export_research_bundle(
    request: Request,
    body: GeoResearchBundleExportRequest | None = None,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    req = body or GeoResearchBundleExportRequest()
    res = await _geo_service(request).export_research_bundle(
        topology_id=req.topology_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.get("/research-bundle/{bundle_id}/download")
async def download_research_bundle(
    bundle_id: str,
    request: Request,
) -> FileResponse:
    zip_path, filename = _geo_service(request).get_research_bundle_path(bundle_id)
    return FileResponse(
        path=zip_path,
        media_type="application/zip",
        filename=filename,
    )


@router.get("/live-world")
async def get_live_world_state(request: Request) -> dict[str, Any]:
    return _geo_service(request).get_live_world()


@router.post("/live-world/toggle", response_model=GeoActionResponse)
async def toggle_live_world_mode(
    body: GeoLiveWorldToggleRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    res = await _geo_service(request).set_live_world(
        enabled=body.enabled,
        force_refresh=body.force_refresh,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/agency/profile", response_model=GeoActionResponse)
async def set_agency_profile(
    body: GeoAgencyProfileRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    res = await _geo_service(request).set_agency_profile(
        profile_id=body.profile_id,
        custom_countries=body.custom_countries,
        topology_id=body.topology_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.post("/agency/operation", response_model=GeoActionResponse)
async def trigger_agency_operation(
    body: GeoAgencyOperationRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> GeoActionResponse:
    res = await _geo_service(request).trigger_agency_operation(
        operation_id=body.operation_id,
        action=body.action,
        cable_id=body.cable_id,
        satellite_id=body.satellite_id,
        spoof_mode=body.spoof_mode,
        topology_id=body.topology_id,
        actor=actor,
    )
    return GeoActionResponse(**res)


@router.get("/impact")
async def get_failure_impact(
    request: Request,
    topology_id: str | None = Query(default=None),
) -> dict[str, Any]:
    """Compute live failure impact metrics across submarine cables, satellites, links, nodes, and countries."""
    geo_svc = _geo_service(request)
    topo = await geo_svc._load_topology(topology_id)
    tor_mgr = request.app.state.tor_manager
    circuits: list[dict[str, Any]] = []
    node_statuses: dict[str, str] = {}
    active_dep = tor_mgr.get_active()
    if active_dep is not None:
        try:
            circ_res = await tor_mgr.list_circuits(deployment_id=active_dep.deployment_id)
            circuits = list(circ_res.get("circuits") or [])
            dep = await tor_mgr.get_deployment(active_dep.deployment_id)
            for n in dep.get("nodes") or []:
                node_statuses[str(n["node_id"])] = str(n.get("status") or "defined")
        except Exception:
            pass
    report = compute_failure_impact_report(
        geo_svc,
        topo,
        circuits=circuits,
        node_statuses=node_statuses,
    )
    seq = await request.app.state.bus.latest_seq()
    report["as_of_seq"] = seq
    return report


@router.post("/reset", response_model=GeoStateResponse)
async def reset_geo_infrastructure(
    request: Request,
    actor: str = Depends(require_operator),
) -> GeoStateResponse:
    res = await _geo_service(request).reset_all(actor=actor)
    return GeoStateResponse(**res)
