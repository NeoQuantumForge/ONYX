"""REST endpoints for Phase 10 Defence Laboratory, Config Audit/Drift, and S29 Comparisons."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from app.api.schemas import (
    ComparisonTemplateItem,
    ConfigAuditRequest,
    ConfigAuditResponse,
    DefenceActivateRequest,
    DefenceCatalogueItem,
    DefenceCatalogueResponse,
    DefenceComparisonListResponse,
    DefenceComparisonRequest,
    DefenceComparisonResponse,
    DefenceDeactivateRequest,
    DefenceListResponse,
    DefenceRecordResponse,
    RelayHealthResponse,
)
from app.core.events import EventBus
from app.core.permissions import require_operator
from app.defenses.service import DefenceService

router = APIRouter(prefix="/defences", tags=["defences"])


def _svc(request: Request) -> DefenceService:
    svc: DefenceService = request.app.state.defence_service
    return svc


@router.get("/catalogue", response_model=DefenceCatalogueResponse)
async def get_defence_catalogue(request: Request) -> DefenceCatalogueResponse:
    bus: EventBus = request.app.state.bus
    cat = _svc(request).get_catalogue()
    seq = await bus.latest_seq()
    return DefenceCatalogueResponse(
        defences=[DefenceCatalogueItem(**item) for item in cat["defences"]],
        comparison_templates=[ComparisonTemplateItem(**t) for t in cat["comparison_templates"]],
        tor_pow_supported=bool(cat["tor_pow_supported"]),
        tor_pow_reason=str(cat["tor_pow_reason"]),
        count=int(cat["count"]),
        as_of_seq=seq,
    )


@router.get("/health", response_model=RelayHealthResponse)
async def get_relay_health(
    request: Request,
    deployment_id: str | None = Query(default=None),
) -> RelayHealthResponse:
    bus: EventBus = request.app.state.bus
    res = await _svc(request).get_relay_health(deployment_id=deployment_id)
    seq = await bus.latest_seq()
    return RelayHealthResponse(**res, as_of_seq=seq)


@router.post("/config-audit", response_model=ConfigAuditResponse)
async def run_config_audit(
    request: Request,
    body: ConfigAuditRequest | None = None,
    actor: str = Depends(require_operator),
) -> ConfigAuditResponse:
    """Audit torrc hashes, security rules, live GETCONF drift, binary hashes, and downgrade heuristics."""
    bus: EventBus = request.app.state.bus
    dep_id = body.deployment_id if body is not None else None
    report = await _svc(request).run_config_audit(deployment_id=dep_id, actor=actor)
    seq = await bus.latest_seq()
    return ConfigAuditResponse(**report, as_of_seq=seq)


@router.get("/comparisons", response_model=DefenceComparisonListResponse)
async def list_defence_comparisons(
    request: Request,
    deployment_id: str | None = Query(default=None),
    template_kind: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> DefenceComparisonListResponse:
    bus: EventBus = request.app.state.bus
    rows = await _svc(request).list_comparisons(
        deployment_id=deployment_id,
        template_kind=template_kind,
        limit=limit,
    )
    seq = await bus.latest_seq()
    return DefenceComparisonListResponse(
        comparisons=[DefenceComparisonResponse(**r) for r in rows],
        count=len(rows),
        as_of_seq=seq,
    )


@router.post("/comparisons", response_model=DefenceComparisonResponse, status_code=201)
async def run_defence_comparison(
    body: DefenceComparisonRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> DefenceComparisonResponse:
    """Execute a phased S29 Attack-versus-Defence comparison across R seeded repetitions."""
    bus: EventBus = request.app.state.bus
    rec = await _svc(request).run_comparison(
        template_kind=body.template_kind,
        deployment_id=body.deployment_id,
        repetitions=body.repetitions,
        seed=body.seed,
        include_defence_only=body.include_defence_only,
        target_node_id=body.target_node_id,
        client_node_id=body.client_node_id,
        config=body.config,
        hypothesis=body.hypothesis.model_dump(mode="json") if body.hypothesis else None,
        actor=actor,
    )
    seq = await bus.latest_seq()
    return DefenceComparisonResponse(**rec, as_of_seq=seq)


@router.get("/comparisons/{comparison_id}", response_model=DefenceComparisonResponse)
async def get_defence_comparison(
    comparison_id: str,
    request: Request,
) -> DefenceComparisonResponse:
    bus: EventBus = request.app.state.bus
    rec = await _svc(request).get_comparison(comparison_id)
    seq = await bus.latest_seq()
    return DefenceComparisonResponse(**rec, as_of_seq=seq)


@router.get("", response_model=DefenceListResponse)
async def list_defences(
    request: Request,
    deployment_id: str | None = Query(default=None),
    kind: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> DefenceListResponse:
    bus: EventBus = request.app.state.bus
    rows = await _svc(request).list_defences(
        deployment_id=deployment_id,
        kind=kind,
        status=status,
        limit=limit,
    )
    seq = await bus.latest_seq()
    return DefenceListResponse(
        defences=[DefenceRecordResponse(**r) for r in rows],
        count=len(rows),
        as_of_seq=seq,
    )


@router.post("", response_model=DefenceRecordResponse, status_code=201)
async def activate_defence(
    body: DefenceActivateRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> DefenceRecordResponse:
    bus: EventBus = request.app.state.bus
    rec = await _svc(request).activate_defence(
        kind=body.kind,
        deployment_id=body.deployment_id,
        target_node_ids=body.target_node_ids,
        config=body.config,
        hypothesis=body.hypothesis,
        run_id=body.run_id,
        phase=body.phase,
        actor=actor,
    )
    seq = await bus.latest_seq()
    return DefenceRecordResponse(**rec, as_of_seq=seq)


@router.get("/{defence_id}", response_model=DefenceRecordResponse)
async def get_defence(defence_id: str, request: Request) -> DefenceRecordResponse:
    bus: EventBus = request.app.state.bus
    rec = await _svc(request).get_defence(defence_id)
    seq = await bus.latest_seq()
    return DefenceRecordResponse(**rec, as_of_seq=seq)


@router.post("/{defence_id}/deactivate", response_model=DefenceRecordResponse)
async def deactivate_defence(
    defence_id: str,
    request: Request,
    body: DefenceDeactivateRequest | None = None,
    actor: str = Depends(require_operator),
) -> DefenceRecordResponse:
    bus: EventBus = request.app.state.bus
    reason = body.reason if body is not None else "operator_deactivated"
    rec = await _svc(request).deactivate_defence(defence_id, actor=actor, reason=reason)
    seq = await bus.latest_seq()
    return DefenceRecordResponse(**rec, as_of_seq=seq)
