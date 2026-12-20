"""Traffic probes, deterministic traffic generators, measurements, and interface counter endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from app.api.schemas import (
    InterfaceCountersResponse,
    MeasurementsListResponse,
    TrafficGeneratorCreateRequest,
    TrafficGeneratorCreateResponse,
    TrafficGeneratorListResponse,
    TrafficGeneratorStopResponse,
    TrafficProbeRequest,
    TrafficProbeResponse,
)
from app.core.permissions import require_operator
from app.traffic.service import TrafficService

router = APIRouter(prefix="/traffic", tags=["traffic"])


def _get_traffic(request: Request) -> TrafficService:
    svc: TrafficService = request.app.state.traffic_service
    return svc


@router.post("/probes", response_model=TrafficProbeResponse)
async def run_traffic_probe(
    body: TrafficProbeRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> TrafficProbeResponse:
    _ = actor
    svc = _get_traffic(request)
    data = await svc.run_probe(
        probe_kind=body.probe_kind,
        source_node_id=body.source_node_id,
        target_node_id=body.target_node_id,
        count=body.count,
        rate_pps=body.rate_pps,
        download_bytes=body.download_bytes,
        http_path=body.http_path,
        deployment_id=body.deployment_id,
    )
    return TrafficProbeResponse.model_validate(data)


class BaselineTelemetryRequest(BaseModel):
    topology_id: str | None = None
    deployment_id: str | None = None


@router.post("/probes/baseline")
async def run_baseline_telemetry_suite(
    request: Request,
    body: BaselineTelemetryRequest | None = None,
    actor: str = Depends(require_operator),
) -> dict[str, Any]:
    _ = actor
    svc = _get_traffic(request)
    geo_svc = getattr(request.app.state, "geo_service", None)
    return await svc.run_baseline_telemetry_suite(
        deployment_id=body.deployment_id if body else None,
        topology_id=body.topology_id if body else None,
        geo_service=geo_svc,
    )


@router.post("/generators", response_model=TrafficGeneratorCreateResponse, status_code=201)
async def start_traffic_generator(
    body: TrafficGeneratorCreateRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> TrafficGeneratorCreateResponse:
    svc = _get_traffic(request)
    data = await svc.start_generator(
        source_node_id=body.source_node_id,
        target_node_id=body.target_node_id,
        transport=body.transport,
        path=body.path,
        pattern=body.pattern,
        rate_rps=body.rate_rps,
        payload_bytes=body.payload_bytes,
        duration_s=body.duration_s,
        seed=body.seed,
        deployment_id=body.deployment_id,
        actor=actor,
    )
    return TrafficGeneratorCreateResponse.model_validate(data)


@router.get("/generators", response_model=TrafficGeneratorListResponse)
async def list_traffic_generators(request: Request) -> TrafficGeneratorListResponse:
    svc = _get_traffic(request)
    data = await svc.list_generators()
    return TrafficGeneratorListResponse.model_validate(data)


@router.delete("/generators/{generator_id}", response_model=TrafficGeneratorStopResponse)
async def stop_traffic_generator(
    generator_id: str,
    request: Request,
    actor: str = Depends(require_operator),
) -> TrafficGeneratorStopResponse:
    svc = _get_traffic(request)
    data = await svc.stop_generator(generator_id, actor=actor)
    return TrafficGeneratorStopResponse.model_validate(data)


@router.get("/measurements", response_model=MeasurementsListResponse)
async def list_measurements(
    request: Request,
    deployment_id: str | None = Query(default=None),
    metric: str | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=5000),
) -> MeasurementsListResponse:
    svc = _get_traffic(request)
    data = await svc.get_measurements(
        deployment_id=deployment_id,
        metric=metric,
        limit=limit,
    )
    return MeasurementsListResponse.model_validate(data)


@router.get("/interface-counters", response_model=InterfaceCountersResponse)
async def get_interface_counters(
    request: Request,
    deployment_id: str | None = Query(default=None),
) -> InterfaceCountersResponse:
    svc = _get_traffic(request)
    data = await svc.get_interface_counters(deployment_id=deployment_id)
    return InterfaceCountersResponse.model_validate(data)
