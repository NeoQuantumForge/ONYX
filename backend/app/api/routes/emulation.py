"""Network-condition emulation, partition, and failure-injection REST endpoints (Phase 7)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from app.api.schemas import (
    EmulationLinkClearResponse,
    EmulationLinkConditionRequest,
    EmulationLinkConditionResponse,
    EmulationNodeFailRequest,
    EmulationNodeFailResponse,
    EmulationNodeRecoverRequest,
    EmulationNodeRecoverResponse,
    EmulationPartitionHealResponse,
    EmulationPartitionRequest,
    EmulationPartitionResponse,
    EmulationStateResponse,
)
from app.core.permissions import require_operator
from app.network.emulation import EmulationService

router = APIRouter(prefix="/emulation", tags=["emulation"])


def _get_emulation(request: Request) -> EmulationService:
    svc: EmulationService = request.app.state.emulation_service
    return svc


@router.get("/state", response_model=EmulationStateResponse)
async def get_emulation_state(
    request: Request,
    deployment_id: str | None = Query(default=None),
) -> EmulationStateResponse:
    svc = _get_emulation(request)
    data = await svc.get_state(deployment_id=deployment_id)
    return EmulationStateResponse.model_validate(data)


@router.put("/links/{link_id}/conditions", response_model=EmulationLinkConditionResponse)
async def apply_link_conditions(
    link_id: str,
    body: EmulationLinkConditionRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> EmulationLinkConditionResponse:
    svc = _get_emulation(request)
    data = await svc.apply_link_conditions(
        link_id,
        body.conditions,
        deployment_id=body.deployment_id,
        scope=body.scope,
        actor=actor,
    )
    return EmulationLinkConditionResponse.model_validate(data)


@router.delete("/links/{link_id}/conditions", response_model=EmulationLinkClearResponse)
async def clear_link_conditions(
    link_id: str,
    request: Request,
    deployment_id: str | None = Query(default=None),
    actor: str = Depends(require_operator),
) -> EmulationLinkClearResponse:
    svc = _get_emulation(request)
    data = await svc.clear_link_conditions(
        link_id,
        deployment_id=deployment_id,
        actor=actor,
    )
    return EmulationLinkClearResponse.model_validate(data)


@router.post("/partitions", response_model=EmulationPartitionResponse, status_code=201)
async def create_partition(
    body: EmulationPartitionRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> EmulationPartitionResponse:
    svc = _get_emulation(request)
    data = await svc.create_partition(
        set_a=body.set_a,
        set_b=body.set_b,
        deployment_id=body.deployment_id,
        actor=actor,
    )
    return EmulationPartitionResponse.model_validate(data)


@router.delete("/partitions/{partition_id}", response_model=EmulationPartitionHealResponse)
async def heal_partition(
    partition_id: str,
    request: Request,
    deployment_id: str | None = Query(default=None),
    actor: str = Depends(require_operator),
) -> EmulationPartitionHealResponse:
    svc = _get_emulation(request)
    data = await svc.heal_partition(
        partition_id,
        deployment_id=deployment_id,
        actor=actor,
    )
    return EmulationPartitionHealResponse.model_validate(data)


@router.post("/nodes/{node_id}/fail", response_model=EmulationNodeFailResponse)
async def fail_node(
    node_id: str,
    body: EmulationNodeFailRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> EmulationNodeFailResponse:
    svc = _get_emulation(request)
    data = await svc.fail_node(
        node_id,
        method=body.method,
        deployment_id=body.deployment_id,
        actor=actor,
    )
    return EmulationNodeFailResponse.model_validate(data)


@router.post("/nodes/{node_id}/recover", response_model=EmulationNodeRecoverResponse)
async def recover_node(
    node_id: str,
    request: Request,
    body: EmulationNodeRecoverRequest | None = None,
    actor: str = Depends(require_operator),
) -> EmulationNodeRecoverResponse:
    svc = _get_emulation(request)
    data = await svc.recover_node(
        node_id,
        deployment_id=body.deployment_id if body else None,
        actor=actor,
    )
    return EmulationNodeRecoverResponse.model_validate(data)
