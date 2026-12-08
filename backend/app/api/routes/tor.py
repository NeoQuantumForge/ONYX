"""Tor Infrastructure, Circuit Explorer, and Tunnel Observatory REST endpoints."""

from __future__ import annotations

import importlib.util

from fastapi import APIRouter, Depends, Query, Request

from app.api.schemas import (
    CircuitDetailResponse,
    CircuitListResponse,
    ConsensusResponse,
    DirectedCircuitCreateRequest,
    RawCircuitStatusResponse,
    SocksProbeRequest,
    SocksProbeResponse,
    StreamItemResponse,
    StreamListResponse,
    TopologyResponse,
    TorInstallationResponse,
    TorNewnymResponse,
    TorNodeStatusResponse,
    TorNodeTorrcResponse,
    TunnelObservatoryResponse,
)
from app.core.permissions import require_operator
from app.database.repositories.deployments import DeploymentRepository
from app.infrastructure.capabilities import inspect_capabilities
from app.infrastructure.chutney.adapter import detect_chutney_installation
from app.infrastructure.tor.manager import TorDeploymentManager
from app.infrastructure.tor.presets import PresetId, build_loopback_preset_payload
from app.network.service import TopologyService
from app.network.topology import build_export_document
from app.protocols.transports import OBFUSCATION_HONESTY_NOTICE

router = APIRouter(prefix="/tor", tags=["tor"])


def _get_manager(request: Request) -> TorDeploymentManager:
    mgr: TorDeploymentManager = request.app.state.tor_manager
    return mgr


def _stem_info() -> tuple[bool, str | None]:
    if importlib.util.find_spec("stem") is None:
        return False, None
    try:
        import stem

        return True, str(getattr(stem, "__version__", "installed"))
    except Exception:
        return True, None


@router.get("/installation", response_model=TorInstallationResponse)
async def get_tor_installation(request: Request) -> TorInstallationResponse:
    settings = request.app.state.settings
    caps = inspect_capabilities(settings)
    chutney = detect_chutney_installation(settings)
    stem_ok, stem_ver = _stem_info()
    seq = await request.app.state.bus.latest_seq()
    return TorInstallationResponse(
        tor=caps.tools["tor"],
        tor_gencert=caps.tools["tor_gencert"],
        obfs4proxy=caps.tools["obfs4proxy"],
        lyrebird=caps.tools["lyrebird"],
        webtunnel=caps.tools["webtunnel"],
        snowflake_client=caps.tools["snowflake_client"],
        chutney=chutney,
        control_client="onyx-async-control-v1 (AF_UNIX SAFECOOKIE/COOKIE)",
        stem_installed=stem_ok,
        stem_version=stem_ver,
        runtime_posix_ok=caps.runtime_posix_ok,
        as_of_seq=seq,
    )


@router.post("/presets/{preset_id}", response_model=TopologyResponse, status_code=201)
async def create_loopback_preset(
    preset_id: PresetId,
    request: Request,
    actor: str = Depends(require_operator),
) -> TopologyResponse:
    payload = build_loopback_preset_payload(preset_id)
    svc = TopologyService(
        db=request.app.state.db,
        bus=request.app.state.bus,
        settings=request.app.state.settings,
        sampler=request.app.state.sampler,
    )
    topo, seq = await svc.create_topology(
        name=payload["name"],
        description=payload["description"],
        tor_backend=payload["tor_backend"],
        lab_cidr=payload["lab_cidr"],
        initial_nodes=payload["nodes"],
        initial_links=payload["links"],
        actor=actor,
    )
    export_doc = build_export_document(topo)
    assert export_doc.document_sha256 is not None
    return TopologyResponse(
        topology=topo,
        revisions=[],
        document_sha256=export_doc.document_sha256,
        as_of_seq=seq,
    )


@router.get("/nodes/{node_id}/status", response_model=TorNodeStatusResponse)
async def get_tor_node_status(
    node_id: str,
    request: Request,
    deployment_id: str | None = Query(default=None),
) -> TorNodeStatusResponse:
    mgr = _get_manager(request)
    data = await mgr.get_node_status(node_id, deployment_id=deployment_id)
    seq = await request.app.state.bus.latest_seq()
    return TorNodeStatusResponse(**data, as_of_seq=seq)


@router.get("/nodes/{node_id}/torrc", response_model=TorNodeTorrcResponse)
async def get_tor_node_torrc(
    node_id: str,
    request: Request,
    deployment_id: str | None = Query(default=None),
) -> TorNodeTorrcResponse:
    mgr = _get_manager(request)
    data = mgr.get_node_torrc(node_id, deployment_id=deployment_id)
    seq = await request.app.state.bus.latest_seq()
    return TorNodeTorrcResponse(**data, as_of_seq=seq)


@router.get("/nodes/{node_id}/raw-circuit-status", response_model=RawCircuitStatusResponse)
async def get_raw_circuit_status(
    node_id: str,
    request: Request,
    deployment_id: str | None = Query(default=None),
) -> RawCircuitStatusResponse:
    mgr = _get_manager(request)
    data = await mgr.get_raw_circuit_status(node_id, deployment_id=deployment_id)
    seq = await request.app.state.bus.latest_seq()
    return RawCircuitStatusResponse(**data, as_of_seq=seq)


@router.post("/nodes/{node_id}/newnym", response_model=TorNewnymResponse)
async def send_tor_newnym(
    node_id: str,
    request: Request,
    deployment_id: str | None = Query(default=None),
    actor: str = Depends(require_operator),
) -> TorNewnymResponse:
    mgr = _get_manager(request)
    res = await mgr.send_newnym(node_id, deployment_id=deployment_id, actor=actor)
    return TorNewnymResponse.model_validate(res)


@router.get("/circuits", response_model=CircuitListResponse)
async def list_tor_circuits(
    request: Request,
    deployment_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    controller_node_id: str | None = Query(default=None),
    purpose: str | None = Query(default=None),
    relay_node_id: str | None = Query(default=None),
    path_selection: str | None = Query(default=None),
) -> CircuitListResponse:
    mgr = _get_manager(request)
    data = await mgr.list_circuits(
        deployment_id=deployment_id,
        status=status,
        controller_node_id=controller_node_id,
        purpose=purpose,
        relay_node_id=relay_node_id,
        path_selection=path_selection,
    )
    return CircuitListResponse.model_validate(data)


@router.get("/circuits/{circuit_id}", response_model=CircuitDetailResponse)
async def get_tor_circuit(circuit_id: str, request: Request) -> CircuitDetailResponse:
    mgr = _get_manager(request)
    data = await mgr.get_circuit_detail(circuit_id)
    return CircuitDetailResponse.model_validate(data)


@router.post("/circuits", response_model=CircuitDetailResponse, status_code=201)
async def create_directed_circuit(
    body: DirectedCircuitCreateRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> CircuitDetailResponse:
    mgr = _get_manager(request)
    data = await mgr.create_directed_circuit(
        controller_node_id=body.controller_node_id,
        hop_node_ids=body.hop_node_ids,
        deployment_id=body.deployment_id,
        purpose=body.purpose,
        actor=actor,
    )
    return CircuitDetailResponse.model_validate(data)


@router.get("/streams", response_model=StreamListResponse)
async def list_tor_streams(
    request: Request,
    deployment_id: str | None = Query(default=None),
    circuit_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> StreamListResponse:
    mgr = _get_manager(request)
    seq = await request.app.state.bus.latest_seq()
    state = mgr.get_active(deployment_id)
    if state is not None:
        items = list(state.registry.streams.values())
        if circuit_id:
            items = [s for s in items if s.circuit_id == circuit_id]
        if status:
            items = [s for s in items if s.status.upper() == status.upper()]
        items.sort(key=lambda s: s.created_at, reverse=True)
        out = [
            StreamItemResponse(
                id=s.id,
                deployment_id=s.deployment_id,
                controller_node_id=s.controller_node_id,
                controller_node_name=s.controller_node_name,
                circuit_id=s.circuit_id,
                tor_circ_id=s.tor_circ_id,
                tor_stream_id=s.tor_stream_id,
                target=s.target,
                purpose=s.purpose,
                status=s.status,
                reason=s.reason,
                created_at=s.created_at,
                updated_at=s.updated_at,
                closed_at=s.closed_at,
            )
            for s in items
        ]
        return StreamListResponse(
            deployment_id=state.deployment_id,
            streams=out,
            count=len(out),
            as_of_seq=seq,
        )

    async with request.app.state.db.read_session() as session:
        rows = await DeploymentRepository.list_streams(
            session,
            deployment_id=deployment_id,
            circuit_id=circuit_id,
            status=status.upper() if status else None,
        )
    out = [
        StreamItemResponse(
            id=r.id,
            deployment_id=r.deployment_id,
            controller_node_id=r.controller_node_id,
            controller_node_name=r.controller_node_id,
            circuit_id=r.circuit_id,
            tor_circ_id=r.tor_circ_id,
            tor_stream_id=r.tor_stream_id,
            target=r.target,
            purpose=r.purpose,
            status=r.status,
            reason=r.reason,
            created_at=r.created_at,
            updated_at=r.updated_at,
            closed_at=r.closed_at,
        )
        for r in rows
    ]
    return StreamListResponse(
        deployment_id=deployment_id,
        streams=out,
        count=len(out),
        as_of_seq=seq,
    )


@router.get("/consensus", response_model=ConsensusResponse)
async def get_tor_consensus(
    request: Request,
    deployment_id: str | None = Query(default=None),
) -> ConsensusResponse:
    mgr = _get_manager(request)
    data = await mgr.get_consensus(deployment_id=deployment_id)
    return ConsensusResponse.model_validate(data)


@router.post("/probes/socks", response_model=SocksProbeResponse)
async def run_socks_probe(
    body: SocksProbeRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> SocksProbeResponse:
    _ = actor
    mgr = _get_manager(request)
    res = await mgr.probe_socks(
        client_node_id=body.client_node_id,
        target_kind=body.target_kind,
        deployment_id=body.deployment_id,
        target_node_id=body.target_node_id,
        path=body.path,
    )
    seq = await request.app.state.bus.latest_seq()
    return SocksProbeResponse(**res, as_of_seq=seq)


@router.get("/tunnels", response_model=TunnelObservatoryResponse)
async def get_tunnel_observatory(
    request: Request,
    deployment_id: str | None = Query(default=None),
) -> TunnelObservatoryResponse:
    mgr = _get_manager(request)
    data = await mgr.get_tunnel_observatory(deployment_id=deployment_id)
    return TunnelObservatoryResponse(**data, honesty_notice=OBFUSCATION_HONESTY_NOTICE)
