"""REST endpoints for Phase 12 Reports (PDF/CSV/JSON generation, download, and PCAP bundling)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import FileResponse

from app.api.schemas import ReportCreateRequest, ReportListResponse, ReportResponse
from app.core.events import EventBus
from app.core.permissions import require_operator
from app.reporting.service import ReportService

router = APIRouter(prefix="/reports", tags=["reports"])


def _svc(request: Request) -> ReportService:
    svc: ReportService = request.app.state.report_service
    return svc


@router.post("", response_model=ReportResponse, status_code=202)
async def create_report(
    body: ReportCreateRequest,
    request: Request,
    wait: bool = Query(default=False, description="Optionally await report rendering before returning."),
    actor: str = Depends(require_operator),
) -> ReportResponse:
    bus: EventBus = request.app.state.bus
    rep = await _svc(request).create_report(
        run_ids=body.run_ids,
        fmt=body.format,
        title=body.title,
        comparison_id=body.comparison_id,
        actor=actor,
        wait=wait,
    )
    seq = await bus.latest_seq()
    return ReportResponse(**rep, as_of_seq=seq)


@router.get("", response_model=ReportListResponse)
async def list_reports(
    request: Request,
    format: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> ReportListResponse:
    bus: EventBus = request.app.state.bus
    rows = await _svc(request).list_reports(fmt=format, status=status, limit=limit)
    seq = await bus.latest_seq()
    return ReportListResponse(
        reports=[ReportResponse(**r) for r in rows],
        count=len(rows),
        as_of_seq=seq,
    )


@router.get("/{report_id}", response_model=ReportResponse)
async def get_report(report_id: str, request: Request) -> ReportResponse:
    bus: EventBus = request.app.state.bus
    rep = await _svc(request).get_report(report_id)
    seq = await bus.latest_seq()
    return ReportResponse(**rep, as_of_seq=seq)


@router.get("/{report_id}/download")
async def download_report(report_id: str, request: Request) -> FileResponse:
    path, media_type, filename, sha256 = await _svc(request).get_download_info(report_id)
    return FileResponse(
        path=path,
        media_type=media_type,
        filename=filename,
        headers={"X-ONYX-Artifact-SHA256": sha256},
    )


@router.get("/{report_id}/pcap-bundle")
async def download_report_pcap_bundle(report_id: str, request: Request) -> FileResponse:
    zip_path, filename, sha256 = await _svc(request).build_pcap_bundle_zip(report_id)
    return FileResponse(
        path=zip_path,
        media_type="application/zip",
        filename=filename,
        headers={"X-ONYX-Artifact-SHA256": sha256},
    )


@router.delete("/{report_id}", status_code=204)
async def delete_report(
    report_id: str,
    request: Request,
    actor: str = Depends(require_operator),
) -> Response:
    await _svc(request).delete_report(report_id, actor=actor)
    return Response(status_code=204)
