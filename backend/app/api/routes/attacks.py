"""REST endpoints for Phase 9 Attack Laboratory, Adversary Model Engine, and Sybil Simulator."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from app.api.schemas import (
    AdversaryObservationsResponse,
    AdversaryProfileDeleteResponse,
    AdversaryProfileDetailResponse,
    AdversaryProfileListResponse,
    AdversaryProfileResponse,
    AttackCatalogueItem,
    AttackCatalogueResponse,
    AttackListResponse,
    AttackRecordResponse,
    AttackStartRequest,
    AttackStopRequest,
    AttackWatchdogStatusResponse,
    SybilModelResponse,
    VisibilityCheckRequest,
    VisibilityCheckResponse,
)
from app.attacks.adversary import AdversaryProfileModel
from app.attacks.service import AttackService
from app.attacks.sybil import SybilMonteCarloRequest
from app.core.events import EventBus
from app.core.permissions import require_operator

router = APIRouter(tags=["attacks"])


def _svc(request: Request) -> AttackService:
    svc: AttackService = request.app.state.attack_service
    return svc


# --- Adversary Model Engine (/adversary-profiles) ---


@router.get("/adversary-profiles", response_model=AdversaryProfileListResponse)
async def list_adversary_profiles(request: Request) -> AdversaryProfileListResponse:
    bus: EventBus = request.app.state.bus
    profiles = await _svc(request).list_profiles()
    seq = await bus.latest_seq()
    return AdversaryProfileListResponse(
        profiles=[AdversaryProfileResponse(**p.model_dump(mode="json")) for p in profiles],
        count=len(profiles),
        as_of_seq=seq,
    )


@router.post("/adversary-profiles", response_model=AdversaryProfileDetailResponse, status_code=201)
async def create_adversary_profile(
    body: AdversaryProfileModel,
    request: Request,
    actor: str = Depends(require_operator),
) -> AdversaryProfileDetailResponse:
    bus: EventBus = request.app.state.bus
    created = await _svc(request).create_profile(body, actor=actor)
    seq = await bus.latest_seq()
    return AdversaryProfileDetailResponse(
        profile=AdversaryProfileResponse(**created.model_dump(mode="json")),
        as_of_seq=seq,
    )


@router.get("/adversary-profiles/{profile_id}", response_model=AdversaryProfileDetailResponse)
async def get_adversary_profile(
    profile_id: str,
    request: Request,
) -> AdversaryProfileDetailResponse:
    bus: EventBus = request.app.state.bus
    profile = await _svc(request).get_profile(profile_id)
    seq = await bus.latest_seq()
    return AdversaryProfileDetailResponse(
        profile=AdversaryProfileResponse(**profile.model_dump(mode="json")),
        as_of_seq=seq,
    )


@router.patch("/adversary-profiles/{profile_id}", response_model=AdversaryProfileDetailResponse)
async def update_adversary_profile(
    profile_id: str,
    body: AdversaryProfileModel,
    request: Request,
    actor: str = Depends(require_operator),
) -> AdversaryProfileDetailResponse:
    bus: EventBus = request.app.state.bus
    updated = await _svc(request).update_profile(profile_id, body, actor=actor)
    seq = await bus.latest_seq()
    return AdversaryProfileDetailResponse(
        profile=AdversaryProfileResponse(**updated.model_dump(mode="json")),
        as_of_seq=seq,
    )


@router.delete("/adversary-profiles/{profile_id}", response_model=AdversaryProfileDeleteResponse)
async def delete_adversary_profile(
    profile_id: str,
    request: Request,
    actor: str = Depends(require_operator),
) -> AdversaryProfileDeleteResponse:
    bus: EventBus = request.app.state.bus
    deleted = await _svc(request).delete_profile(profile_id, actor=actor)
    seq = await bus.latest_seq()
    return AdversaryProfileDeleteResponse(deleted=deleted, profile_id=profile_id, as_of_seq=seq)


@router.post(
    "/adversary-profiles/{profile_id}/visibility-check",
    response_model=VisibilityCheckResponse,
)
async def check_adversary_visibility(
    profile_id: str,
    body: VisibilityCheckRequest,
    request: Request,
) -> VisibilityCheckResponse:
    """Enforce VisibilityContext: returns 200 if allowed or 403 ADVERSARY_VISIBILITY_VIOLATION."""
    bus: EventBus = request.app.state.bus
    res = await _svc(request).check_visibility(
        profile_id,
        deployment_id=body.deployment_id,
        capture_id=body.capture_id,
        node=body.node,
        vantage=body.vantage,
        data_source=body.data_source,
        step=body.step,
        request_ground_truth=body.request_ground_truth,
    )
    seq = await bus.latest_seq()
    return VisibilityCheckResponse(**res, as_of_seq=seq)


@router.get(
    "/adversary-profiles/{profile_id}/observations",
    response_model=AdversaryObservationsResponse,
)
async def get_adversary_observations(
    profile_id: str,
    request: Request,
    deployment_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> AdversaryObservationsResponse:
    bus: EventBus = request.app.state.bus
    res = await _svc(request).get_profile_observations(
        profile_id,
        deployment_id=deployment_id,
        limit=limit,
    )
    seq = await bus.latest_seq()
    return AdversaryObservationsResponse(**res, as_of_seq=seq)


# --- Attack Laboratory (/attacks) ---


@router.get("/attacks/catalogue", response_model=AttackCatalogueResponse)
async def get_attack_catalogue(request: Request) -> AttackCatalogueResponse:
    bus: EventBus = request.app.state.bus
    items = _svc(request).get_catalogue()
    seq = await bus.latest_seq()
    return AttackCatalogueResponse(
        scenarios=[AttackCatalogueItem(**item) for item in items],
        count=len(items),
        as_of_seq=seq,
    )


@router.get("/attacks/watchdog", response_model=AttackWatchdogStatusResponse)
async def get_attack_watchdog_status(request: Request) -> AttackWatchdogStatusResponse:
    bus: EventBus = request.app.state.bus
    res = _svc(request).get_watchdog_status()
    seq = await bus.latest_seq()
    return AttackWatchdogStatusResponse(**res, as_of_seq=seq)


@router.get("/attacks", response_model=AttackListResponse)
async def list_attacks(
    request: Request,
    deployment_id: str | None = Query(default=None),
    scenario_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> AttackListResponse:
    bus: EventBus = request.app.state.bus
    rows = await _svc(request).list_attacks(
        deployment_id=deployment_id,
        scenario_id=scenario_id,
        status=status,
        limit=limit,
    )
    seq = await bus.latest_seq()
    return AttackListResponse(
        attacks=[AttackRecordResponse(**r) for r in rows],
        count=len(rows),
        as_of_seq=seq,
    )


@router.post("/attacks", response_model=AttackRecordResponse, status_code=201)
async def start_attack(
    body: AttackStartRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> AttackRecordResponse:
    bus: EventBus = request.app.state.bus
    rec = await _svc(request).start_attack(
        scenario_id=body.scenario_id,
        deployment_id=body.deployment_id,
        adversary_profile_id=body.adversary_profile_id,
        target_node_ids=body.target_node_ids,
        config=body.config,
        run_id=body.run_id,
        phase=body.phase,
        actor=actor,
    )
    seq = await bus.latest_seq()
    return AttackRecordResponse(**rec, as_of_seq=seq)


@router.get("/attacks/{attack_id}", response_model=AttackRecordResponse)
async def get_attack(attack_id: str, request: Request) -> AttackRecordResponse:
    bus: EventBus = request.app.state.bus
    rec = await _svc(request).refresh_attack(attack_id)
    seq = await bus.latest_seq()
    return AttackRecordResponse(**rec, as_of_seq=seq)


@router.post("/attacks/{attack_id}/stop", response_model=AttackRecordResponse)
async def stop_attack(
    attack_id: str,
    request: Request,
    body: AttackStopRequest | None = None,
    actor: str = Depends(require_operator),
) -> AttackRecordResponse:
    bus: EventBus = request.app.state.bus
    reason = body.reason if body is not None else "operator_stopped"
    rec = await _svc(request).stop_attack(attack_id, actor=actor, reason=reason)
    seq = await bus.latest_seq()
    return AttackRecordResponse(**rec, as_of_seq=seq)


# --- Simulation Models (/models/sybil) ---


@router.post("/models/sybil", response_model=SybilModelResponse)
async def run_sybil_simulation(
    body: SybilMonteCarloRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> SybilModelResponse:
    """Run seeded S21 Sybil Monte Carlo path-selection simulation (strictly mode=simulated)."""
    bus: EventBus = request.app.state.bus
    res = await _svc(request).run_sybil_model(body, actor=actor)
    seq = await bus.latest_seq()
    return SybilModelResponse(**res, as_of_seq=seq)
