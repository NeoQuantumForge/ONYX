"""Deployment lifecycle REST endpoints (TECHNICAL_DESIGN.md §5)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.schemas import (
    DeploymentCreateRequest,
    DeploymentDetailResponse,
    DeploymentListResponse,
    DeploymentNodeRuntimeResponse,
    DeploymentNodesListResponse,
    DeploymentSummaryResponse,
    NodeRestartResponse,
    PreflightRequest,
    PreflightResponse,
)
from app.core.permissions import require_operator
from app.database.repositories.deployments import DeploymentRepository
from app.infrastructure.tor.manager import TorDeploymentManager

router = APIRouter(prefix="/deployments", tags=["deployments"])


def _get_manager(request: Request) -> TorDeploymentManager:
    mgr: TorDeploymentManager = request.app.state.tor_manager
    return mgr


@router.get("", response_model=DeploymentListResponse)
async def list_deployments(request: Request) -> DeploymentListResponse:
    mgr = _get_manager(request)
    seq = await request.app.state.bus.latest_seq()
    async with request.app.state.db.read_session() as session:
        rows = await DeploymentRepository.list_deployments(session, limit=50)
    summaries = []
    for row in rows:
        live = mgr.get_active(row.id)
        summaries.append(
            DeploymentSummaryResponse(
                id=row.id,
                topology_id=row.topology_id,
                topology_name=str((row.metadata_json or {}).get("topology_name", row.topology_id)),
                revision=row.revision,
                tor_backend=row.tor_backend,
                isolation_level=row.isolation_level,
                status=live.status if live else row.status,
                consensus_ready=live.consensus_ready if live else row.consensus_ready,
                bootstrap_progress_pct=(
                    int(sum(live.node_bootstrap_pct.values()) / max(1, len(live.node_bootstrap_pct)))
                    if live and live.node_bootstrap_pct
                    else row.bootstrap_progress_pct
                ),
                started_at=row.started_at,
                stopped_at=row.stopped_at,
                error=live.error if live else row.error,
            )
        )
    active = mgr.get_active()
    return DeploymentListResponse(
        deployments=summaries,
        active_deployment_id=active.deployment_id if active else None,
        count=len(summaries),
        as_of_seq=seq,
    )


@router.post("", response_model=DeploymentDetailResponse, status_code=202)
async def create_deployment(
    body: DeploymentCreateRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> DeploymentDetailResponse:
    mgr = _get_manager(request)
    data = await mgr.deploy_topology(
        topology_id=body.topology_id,
        revision=body.revision,
        actor=actor,
    )
    return DeploymentDetailResponse.model_validate(data)


@router.post("/preflight", response_model=PreflightResponse)
async def run_deployment_preflight(
    body: PreflightRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> PreflightResponse:
    _ = actor
    mgr = _get_manager(request)
    data = await mgr.run_preflight(
        topology_id=body.topology_id,
        revision=body.revision,
        run_self_test=body.run_self_test,
    )
    return PreflightResponse.model_validate(data)


@router.get("/{deployment_id}", response_model=DeploymentDetailResponse)
async def get_deployment(deployment_id: str, request: Request) -> DeploymentDetailResponse:
    mgr = _get_manager(request)
    data = await mgr.serialize_deployment(deployment_id)
    return DeploymentDetailResponse.model_validate(data)


@router.post("/{deployment_id}/stop", response_model=DeploymentDetailResponse)
async def stop_deployment(
    deployment_id: str,
    request: Request,
    actor: str = Depends(require_operator),
) -> DeploymentDetailResponse:
    mgr = _get_manager(request)
    data = await mgr.stop_deployment(deployment_id, actor=actor)
    return DeploymentDetailResponse.model_validate(data)


@router.get("/{deployment_id}/nodes", response_model=DeploymentNodesListResponse)
async def list_deployment_nodes(deployment_id: str, request: Request) -> DeploymentNodesListResponse:
    mgr = _get_manager(request)
    data = await mgr.serialize_deployment(deployment_id)
    nodes = [DeploymentNodeRuntimeResponse.model_validate(n) for n in data["nodes"]]
    return DeploymentNodesListResponse(
        deployment_id=deployment_id,
        nodes=nodes,
        count=len(nodes),
        as_of_seq=int(data["as_of_seq"]),
    )


@router.post("/{deployment_id}/nodes/{node_id}/restart", response_model=NodeRestartResponse)
async def restart_deployment_node(
    deployment_id: str,
    node_id: str,
    request: Request,
    actor: str = Depends(require_operator),
) -> NodeRestartResponse:
    mgr = _get_manager(request)
    res = await mgr.restart_node(deployment_id, node_id, actor=actor)
    return NodeRestartResponse.model_validate(res)
