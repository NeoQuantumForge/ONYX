"""REST endpoints for Phase 11 Research Engine (`/api/v1/analysis/...`)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from app.api.schemas import (
    AnalysisDatasetsResponse,
    AnalysisJobCreateRequest,
    AnalysisJobListResponse,
    AnalysisJobResponse,
    AnalysisReproduceResponse,
    AnalysisResultListResponse,
    AnalysisResultResponse,
)
from app.core.events import EventBus
from app.core.permissions import require_operator
from app.research.service import ResearchService

router = APIRouter(prefix="/analysis", tags=["research"])


def _svc(request: Request) -> ResearchService:
    svc: ResearchService = request.app.state.research_service
    return svc


@router.get("/datasets", response_model=AnalysisDatasetsResponse)
async def list_research_datasets(request: Request) -> AnalysisDatasetsResponse:
    """List completed Phase 9 S17-S20 dataset manifests and stored captures available for analysis."""
    bus: EventBus = request.app.state.bus
    data = await _svc(request).list_datasets()
    seq = await bus.latest_seq()
    return AnalysisDatasetsResponse(**data, as_of_seq=seq)


@router.post("/jobs", response_model=AnalysisJobResponse, status_code=202)
async def submit_analysis_job(
    body: AnalysisJobCreateRequest,
    request: Request,
    wait: bool = Query(default=False, description="Optionally await completion before returning 202."),
    actor: str = Depends(require_operator),
) -> AnalysisJobResponse:
    """Submit a Research Engine analysis job (statistics, correlation, WF, anomaly, comparison)."""
    bus: EventBus = request.app.state.bus
    job = await _svc(request).submit_job(
        kind=body.kind,
        params=body.params,
        seed=body.seed,
        deployment_id=body.deployment_id,
        run_id=body.run_id,
        adversary_profile_id=body.adversary_profile_id,
        actor=actor,
        wait=wait,
    )
    seq = await bus.latest_seq()
    return AnalysisJobResponse(**job, as_of_seq=seq)


@router.get("/jobs", response_model=AnalysisJobListResponse)
async def list_analysis_jobs(
    request: Request,
    kind: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> AnalysisJobListResponse:
    bus: EventBus = request.app.state.bus
    rows = await _svc(request).list_jobs(kind=kind, status=status, limit=limit)
    seq = await bus.latest_seq()
    return AnalysisJobListResponse(
        jobs=[AnalysisJobResponse(**r) for r in rows],
        count=len(rows),
        as_of_seq=seq,
    )


@router.get("/jobs/{job_id}", response_model=AnalysisJobResponse)
async def get_analysis_job(job_id: str, request: Request) -> AnalysisJobResponse:
    bus: EventBus = request.app.state.bus
    job = await _svc(request).get_job(job_id)
    seq = await bus.latest_seq()
    return AnalysisJobResponse(**job, as_of_seq=seq)


@router.get("/results", response_model=AnalysisResultListResponse)
async def list_analysis_results(
    request: Request,
    kind: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> AnalysisResultListResponse:
    bus: EventBus = request.app.state.bus
    rows = await _svc(request).list_results(kind=kind, limit=limit)
    seq = await bus.latest_seq()
    return AnalysisResultListResponse(
        results=[AnalysisResultResponse(**r) for r in rows],
        count=len(rows),
        as_of_seq=seq,
    )


@router.get("/results/{result_id}", response_model=AnalysisResultResponse)
async def get_analysis_result(result_id: str, request: Request) -> AnalysisResultResponse:
    bus: EventBus = request.app.state.bus
    res = await _svc(request).get_result(result_id)
    seq = await bus.latest_seq()
    return AnalysisResultResponse(**res, as_of_seq=seq)


@router.post("/results/{result_id}/reproduce", response_model=AnalysisReproduceResponse)
async def reproduce_analysis_result(
    result_id: str,
    request: Request,
    actor: str = Depends(require_operator),
) -> AnalysisReproduceResponse:
    """Re-execute an analysis from stored inputs/params/seed and verify deterministic match."""
    bus: EventBus = request.app.state.bus
    out = await _svc(request).reproduce_result(result_id, actor=actor)
    seq = await bus.latest_seq()
    return AnalysisReproduceResponse(
        original_result_id=out["original_result_id"],
        reproduced_job_id=out["reproduced_job_id"],
        reproduced_result_id=out["reproduced_result_id"],
        input_manifest_match=bool(out["input_manifest_match"]),
        result_exact_match=bool(out["result_exact_match"]),
        original_input_manifest_sha256=out["original_input_manifest_sha256"],
        reproduced_input_manifest_sha256=out["reproduced_input_manifest_sha256"],
        original_result_sha256=out["original_result_sha256"],
        reproduced_result_sha256=out["reproduced_result_sha256"],
        reproduced_result=AnalysisResultResponse(**out["reproduced_result"]),
        as_of_seq=seq,
    )
