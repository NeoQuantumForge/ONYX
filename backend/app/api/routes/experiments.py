"""REST endpoints for Phase 12 Experiment Management, Catalogue S01-S30, Runs, Playback & Comparisons."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from app.api.schemas import (
    CatalogueScenarioListResponse,
    CatalogueScenarioResponse,
    ExperimentCreateRequest,
    ExperimentDuplicateRequest,
    ExperimentFromTemplateRequest,
    ExperimentImportRequest,
    ExperimentListResponse,
    ExperimentResponse,
    ExperimentUpdateRequest,
    ExperimentValidationResponse,
    ExperimentVersionListResponse,
    ExperimentVersionResponse,
    RunBatchStartResponse,
    RunComparisonCreateRequest,
    RunComparisonListResponse,
    RunComparisonResponse,
    RunEventsResponse,
    RunListResponse,
    RunMeasurementItemResponse,
    RunMeasurementsResponse,
    RunPlaybackResponse,
    RunRerunRequest,
    RunResponse,
    RunStartRequest,
    SchedulerStatusResponse,
)
from app.core.events import EventBus
from app.core.permissions import require_operator
from app.experiments.engine import ExperimentService
from app.experiments.models import ExperimentDefinitionModel
from app.experiments.showcase import list_showcase_scenarios, run_showcase_scenario

router = APIRouter(tags=["experiments"])


def _svc(request: Request) -> ExperimentService:
    svc: ExperimentService = request.app.state.experiment_service
    return svc


def _parse_if_match(if_match: str | None, fallback: int | None) -> int | None:
    if if_match:
        cleaned = if_match.strip().strip('"').lstrip("W/").strip('"').lstrip("v")
        if cleaned.isdigit():
            return int(cleaned)
    return fallback


# --- Catalogue S01-S30 ---


@router.get("/catalogue/scenarios", response_model=CatalogueScenarioListResponse)
async def list_catalogue_scenarios(
    request: Request,
    category: str | None = Query(default=None),
) -> CatalogueScenarioListResponse:
    bus: EventBus = request.app.state.bus
    items = _svc(request).list_catalogue(category=category)
    seq = await bus.latest_seq()
    return CatalogueScenarioListResponse(
        scenarios=[CatalogueScenarioResponse(**s) for s in items],
        count=len(items),
        as_of_seq=seq,
    )


@router.get("/catalogue/scenarios/{scenario_ref}", response_model=CatalogueScenarioResponse)
async def get_catalogue_scenario(scenario_ref: str, request: Request) -> CatalogueScenarioResponse:
    bus: EventBus = request.app.state.bus
    item = _svc(request).get_catalogue_item(scenario_ref)
    seq = await bus.latest_seq()
    return CatalogueScenarioResponse(**item, as_of_seq=seq)


# --- Experiment Definitions & Versions ---


@router.get("/experiments", response_model=ExperimentListResponse)
async def list_experiments(
    request: Request,
    status: str | None = Query(default=None),
    catalogue_ref: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> ExperimentListResponse:
    bus: EventBus = request.app.state.bus
    rows = await _svc(request).list_experiments(status=status, catalogue_ref=catalogue_ref, limit=limit)
    seq = await bus.latest_seq()
    return ExperimentListResponse(
        experiments=[ExperimentResponse(**r) for r in rows],
        count=len(rows),
        as_of_seq=seq,
    )


@router.post("/experiments", response_model=ExperimentResponse, status_code=201)
async def create_experiment(
    body: ExperimentCreateRequest,
    request: Request,
    response: Response,
    actor: str = Depends(require_operator),
) -> ExperimentResponse:
    bus: EventBus = request.app.state.bus
    defn = ExperimentDefinitionModel.model_validate(body.definition)
    created = await _svc(request).create_experiment(defn, change_note=body.change_note, actor=actor)
    seq = await bus.latest_seq()
    response.headers["ETag"] = f'"{created["version"]}"'
    response.headers["X-ONYX-Document-SHA256"] = created["definition_sha256"]
    return ExperimentResponse(**created, as_of_seq=seq)


@router.get("/experiments/showcase")
async def get_showcase_scenarios(request: Request) -> dict[str, object]:
    bus: EventBus = request.app.state.bus
    scenarios = list_showcase_scenarios()
    seq = await bus.latest_seq()
    return {
        "scenarios": scenarios,
        "count": len(scenarios),
        "as_of_seq": seq,
    }


@router.post("/experiments/showcase/{scenario_id}/run")
async def execute_showcase_scenario(
    scenario_id: str,
    request: Request,
    actor: str = Depends(require_operator),
) -> dict[str, object]:
    return await run_showcase_scenario(request, scenario_id, actor=actor)


@router.post("/experiments/from-template", response_model=ExperimentResponse, status_code=201)
async def create_experiment_from_template(
    body: ExperimentFromTemplateRequest,
    request: Request,
    response: Response,
    actor: str = Depends(require_operator),
) -> ExperimentResponse:
    bus: EventBus = request.app.state.bus
    created = await _svc(request).create_from_template(
        scenario_ref=body.scenario_ref,
        topology_id=body.topology_id,
        topology_revision=body.topology_revision,
        name=body.name,
        repetitions=body.repetitions,
        seed=body.seed,
        phase_duration_override_s=body.phase_duration_override_s,
        actor=actor,
    )
    seq = await bus.latest_seq()
    response.headers["ETag"] = f'"{created["version"]}"'
    response.headers["X-ONYX-Document-SHA256"] = created["definition_sha256"]
    return ExperimentResponse(**created, as_of_seq=seq)


@router.post("/experiments/import", response_model=ExperimentResponse, status_code=201)
async def import_experiment(
    body: ExperimentImportRequest,
    request: Request,
    response: Response,
    actor: str = Depends(require_operator),
) -> ExperimentResponse:
    bus: EventBus = request.app.state.bus
    created = await _svc(request).import_experiment(
        content=body.content,
        fmt=body.format,
        topology_id_override=body.topology_id_override,
        actor=actor,
    )
    seq = await bus.latest_seq()
    response.headers["ETag"] = f'"{created["version"]}"'
    response.headers["X-ONYX-Document-SHA256"] = created["definition_sha256"]
    return ExperimentResponse(**created, as_of_seq=seq)


@router.get("/experiments/{experiment_id}", response_model=ExperimentResponse)
async def get_experiment(
    experiment_id: str,
    request: Request,
    response: Response,
) -> ExperimentResponse:
    bus: EventBus = request.app.state.bus
    exp = await _svc(request).get_experiment(experiment_id)
    seq = await bus.latest_seq()
    response.headers["ETag"] = f'"{exp["version"]}"'
    response.headers["X-ONYX-Document-SHA256"] = exp["definition_sha256"]
    return ExperimentResponse(**exp, as_of_seq=seq)


@router.put("/experiments/{experiment_id}", response_model=ExperimentResponse)
async def update_experiment(
    experiment_id: str,
    body: ExperimentUpdateRequest,
    request: Request,
    response: Response,
    if_match: str | None = Header(default=None, alias="If-Match"),
    actor: str = Depends(require_operator),
) -> ExperimentResponse:
    bus: EventBus = request.app.state.bus
    defn = ExperimentDefinitionModel.model_validate(body.definition)
    expected_v = _parse_if_match(if_match, body.expected_version)
    updated = await _svc(request).update_experiment(
        experiment_id,
        defn,
        expected_version=expected_v,
        change_note=body.change_note,
        actor=actor,
    )
    seq = await bus.latest_seq()
    response.headers["ETag"] = f'"{updated["version"]}"'
    response.headers["X-ONYX-Document-SHA256"] = updated["definition_sha256"]
    return ExperimentResponse(**updated, as_of_seq=seq)


@router.delete("/experiments/{experiment_id}", status_code=204)
async def delete_experiment(
    experiment_id: str,
    request: Request,
    actor: str = Depends(require_operator),
) -> Response:
    await _svc(request).delete_experiment(experiment_id, actor=actor)
    return Response(status_code=204)


@router.post("/experiments/{experiment_id}/duplicate", response_model=ExperimentResponse, status_code=201)
async def duplicate_experiment(
    experiment_id: str,
    request: Request,
    body: ExperimentDuplicateRequest | None = None,
    actor: str = Depends(require_operator),
) -> ExperimentResponse:
    bus: EventBus = request.app.state.bus
    dup = await _svc(request).duplicate_experiment(
        experiment_id,
        new_name=body.name if body else None,
        actor=actor,
    )
    seq = await bus.latest_seq()
    return ExperimentResponse(**dup, as_of_seq=seq)


@router.get("/experiments/{experiment_id}/versions", response_model=ExperimentVersionListResponse)
async def list_experiment_versions(experiment_id: str, request: Request) -> ExperimentVersionListResponse:
    bus: EventBus = request.app.state.bus
    vers = await _svc(request).list_versions(experiment_id)
    seq = await bus.latest_seq()
    return ExperimentVersionListResponse(
        experiment_id=experiment_id,
        versions=[ExperimentVersionResponse(**v) for v in vers],
        count=len(vers),
        as_of_seq=seq,
    )


@router.get("/experiments/{experiment_id}/versions/{version}", response_model=ExperimentVersionResponse)
async def get_experiment_version(
    experiment_id: str,
    version: int,
    request: Request,
) -> ExperimentVersionResponse:
    bus: EventBus = request.app.state.bus
    ver = await _svc(request).get_version(experiment_id, version)
    seq = await bus.latest_seq()
    return ExperimentVersionResponse(**ver, as_of_seq=seq)


@router.get("/experiments/{experiment_id}/export")
async def export_experiment(
    experiment_id: str,
    request: Request,
    format: Literal["yaml", "json"] = Query(default="yaml"),
) -> Response:
    text, media_type = await _svc(request).export_experiment(experiment_id, fmt=format)
    return Response(
        content=text,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{experiment_id}.{format}"'},
    )


@router.post("/experiments/{experiment_id}/validate", response_model=ExperimentValidationResponse)
async def validate_experiment(
    experiment_id: str,
    request: Request,
    actor: str = Depends(require_operator),
) -> ExperimentValidationResponse:
    bus: EventBus = request.app.state.bus
    rep = await _svc(request).validate_experiment(experiment_id, actor=actor)
    seq = await bus.latest_seq()
    return ExperimentValidationResponse(**rep.model_dump(mode="json"), as_of_seq=seq)


# --- Runs, Scheduler, Playback & Re-run ---


@router.post("/experiments/{experiment_id}/runs", response_model=RunBatchStartResponse, status_code=202)
async def start_experiment_runs(
    experiment_id: str,
    request: Request,
    body: RunStartRequest | None = None,
    actor: str = Depends(require_operator),
) -> RunBatchStartResponse:
    bus: EventBus = request.app.state.bus
    req_body = body or RunStartRequest()
    started = await _svc(request).start_runs(
        experiment_id,
        repetitions=req_body.repetitions,
        seed=req_body.seed,
        scheduled_for=req_body.scheduled_for,
        reuse_deployment_id=req_body.reuse_deployment_id,
        actor=actor,
    )
    seq = await bus.latest_seq()
    return RunBatchStartResponse(
        batch_id=started["batch_id"],
        experiment_id=started["experiment_id"],
        experiment_version=started["experiment_version"],
        runs=[RunResponse(**r) for r in started["runs"]],
        scheduler=SchedulerStatusResponse(**started["scheduler"]),
        as_of_seq=seq,
    )


@router.get("/runs", response_model=RunListResponse)
async def list_runs(
    request: Request,
    experiment_id: str | None = Query(default=None),
    batch_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> RunListResponse:
    bus: EventBus = request.app.state.bus
    svc = _svc(request)
    rows = await svc.list_runs(experiment_id=experiment_id, batch_id=batch_id, status=status, limit=limit)
    seq = await bus.latest_seq()
    return RunListResponse(
        runs=[RunResponse(**r) for r in rows],
        count=len(rows),
        scheduler=SchedulerStatusResponse(**svc.scheduler.status_snapshot()),
        as_of_seq=seq,
    )


@router.get("/runs/{run_id}", response_model=RunResponse)
async def get_run(run_id: str, request: Request) -> RunResponse:
    bus: EventBus = request.app.state.bus
    run = await _svc(request).get_run(run_id)
    seq = await bus.latest_seq()
    return RunResponse(**run, as_of_seq=seq)


@router.post("/runs/{run_id}/stop", response_model=RunResponse)
async def stop_run(
    run_id: str,
    request: Request,
    actor: str = Depends(require_operator),
) -> RunResponse:
    bus: EventBus = request.app.state.bus
    run = await _svc(request).stop_run(run_id, actor=actor)
    seq = await bus.latest_seq()
    return RunResponse(**run, as_of_seq=seq)


@router.post("/runs/{run_id}/rerun", response_model=RunBatchStartResponse, status_code=202)
async def rerun_run(
    run_id: str,
    request: Request,
    body: RunRerunRequest | None = None,
    actor: str = Depends(require_operator),
) -> RunBatchStartResponse:
    bus: EventBus = request.app.state.bus
    req_body = body or RunRerunRequest()
    started = await _svc(request).rerun_run(
        run_id,
        repetitions=req_body.repetitions,
        scheduled_for=req_body.scheduled_for,
        actor=actor,
    )
    seq = await bus.latest_seq()
    return RunBatchStartResponse(
        batch_id=started["batch_id"],
        experiment_id=started["experiment_id"],
        experiment_version=started["experiment_version"],
        runs=[RunResponse(**r) for r in started["runs"]],
        scheduler=SchedulerStatusResponse(**started["scheduler"]),
        as_of_seq=seq,
    )


@router.get("/runs/{run_id}/measurements", response_model=RunMeasurementsResponse)
async def get_run_measurements(
    run_id: str,
    request: Request,
    metric: str | None = Query(default=None),
    limit: int = Query(default=2000, ge=1, le=5000),
) -> RunMeasurementsResponse:
    bus: EventBus = request.app.state.bus
    rows = await _svc(request).get_run_measurements(run_id, metric=metric, limit=limit)
    seq = await bus.latest_seq()
    return RunMeasurementsResponse(
        run_id=run_id,
        measurements=[RunMeasurementItemResponse(**r) for r in rows],
        count=len(rows),
        as_of_seq=seq,
    )


@router.get("/runs/{run_id}/events", response_model=RunEventsResponse)
async def get_run_events(
    run_id: str,
    request: Request,
    limit: int = Query(default=2000, ge=1, le=5000),
) -> RunEventsResponse:
    bus: EventBus = request.app.state.bus
    evs = await _svc(request).get_run_events(run_id, limit=limit)
    seq = await bus.latest_seq()
    return RunEventsResponse(run_id=run_id, events=evs, count=len(evs), as_of_seq=seq)


@router.get("/runs/{run_id}/playback", response_model=RunPlaybackResponse)
async def get_run_playback(run_id: str, request: Request) -> RunPlaybackResponse:
    bus: EventBus = request.app.state.bus
    pb = await _svc(request).get_run_playback(run_id)
    seq = await bus.latest_seq()
    return RunPlaybackResponse(**pb, as_of_seq=seq)


# --- Multi-run Statistical Comparisons ---


@router.get("/comparisons", response_model=RunComparisonListResponse)
async def list_comparisons(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
) -> RunComparisonListResponse:
    bus: EventBus = request.app.state.bus
    rows = await _svc(request).list_comparisons(limit=limit)
    seq = await bus.latest_seq()
    return RunComparisonListResponse(
        comparisons=[RunComparisonResponse(**r) for r in rows],
        count=len(rows),
        as_of_seq=seq,
    )


@router.post("/comparisons", response_model=RunComparisonResponse, status_code=201)
async def create_comparison(
    body: RunComparisonCreateRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> RunComparisonResponse:
    bus: EventBus = request.app.state.bus
    cmp = await _svc(request).compare_runs(
        run_ids=body.run_ids,
        name=body.name,
        metrics=body.metrics,
        seed=body.seed,
        actor=actor,
    )
    seq = await bus.latest_seq()
    return RunComparisonResponse(**cmp, as_of_seq=seq)


@router.get("/comparisons/{comparison_id}", response_model=RunComparisonResponse)
async def get_comparison(comparison_id: str, request: Request) -> RunComparisonResponse:
    bus: EventBus = request.app.state.bus
    cmp = await _svc(request).get_comparison(comparison_id)
    seq = await bus.latest_seq()
    return RunComparisonResponse(**cmp, as_of_seq=seq)
