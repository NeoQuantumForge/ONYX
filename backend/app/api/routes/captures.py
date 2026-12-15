"""Packet Intelligence REST routes (TECHNICAL_DESIGN.md §5)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import FileResponse

from app.api.schemas import (
    CaptureDeleteResponse,
    CaptureFlowsResponse,
    CaptureListResponse,
    CapturePacketsResponse,
    CaptureRecordResponse,
    CaptureStartRequest,
    CaptureSummaryResponse,
    CaptureTimelineResponse,
    CaptureValidateFilterRequest,
    CaptureValidateFilterResponse,
)
from app.capture.service import MAX_IMPORT_BYTES, CaptureService
from app.core.errors import OnyxError
from app.core.permissions import require_operator

router = APIRouter(prefix="/captures", tags=["captures"])


def _get_service(request: Request) -> CaptureService:
    svc: CaptureService = request.app.state.capture_service
    return svc


@router.post("/validate-filter", response_model=CaptureValidateFilterResponse)
async def validate_capture_bpf_filter(
    body: CaptureValidateFilterRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> CaptureValidateFilterResponse:
    _ = actor
    res = await _get_service(request).validate_bpf_filter(body.bpf_filter)
    return CaptureValidateFilterResponse.model_validate(res)


@router.post("", response_model=CaptureRecordResponse, status_code=201)
async def start_capture(
    body: CaptureStartRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> CaptureRecordResponse:
    data = await _get_service(request).start_capture(
        deployment_id=body.deployment_id,
        node_id=body.node_id,
        vantage=body.vantage,
        run_id=body.run_id,
        phase=body.phase,
        bpf_filter=body.bpf_filter,
        snaplen=body.snaplen,
        max_bytes=body.max_bytes,
        max_seconds=body.max_seconds,
        rotate_bytes=body.rotate_bytes,
        ring_files=body.ring_files,
        actor=actor,
    )
    seq = await request.app.state.bus.latest_seq()
    return CaptureRecordResponse.model_validate({**data, "as_of_seq": seq})


@router.post("/import", response_model=CaptureRecordResponse, status_code=201)
async def import_capture(
    request: Request,
    file: UploadFile = File(...),
    actor: str = Depends(require_operator),
) -> CaptureRecordResponse:
    chunks: list[bytes] = []
    total_bytes = 0
    chunk_size = 1024 * 1024
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total_bytes += len(chunk)
        if total_bytes > MAX_IMPORT_BYTES:
            await file.close()
            raise OnyxError(
                "CAPTURE_UPLOAD_TOO_LARGE",
                f"Capture import exceeds maximum allowed upload size ({MAX_IMPORT_BYTES} bytes).",
                http_status=413,
            )
        chunks.append(chunk)
    raw = b"".join(chunks)
    data = await _get_service(request).import_capture(
        filename=file.filename,
        content=raw,
        actor=actor,
    )
    seq = await request.app.state.bus.latest_seq()
    return CaptureRecordResponse.model_validate({**data, "as_of_seq": seq})


@router.get("", response_model=CaptureListResponse)
async def list_captures(
    request: Request,
    deployment_id: str | None = None,
    run_id: str | None = None,
    node_id: str | None = None,
    source: Literal["live", "imported"] | None = None,
    status: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> CaptureListResponse:
    data = await _get_service(request).list_captures(
        deployment_id=deployment_id,
        run_id=run_id,
        node_id=node_id,
        source=source,
        status=status,
        limit=limit,
    )
    seq = await request.app.state.bus.latest_seq()
    return CaptureListResponse.model_validate({**data, "as_of_seq": seq})


@router.get("/{capture_id}", response_model=CaptureRecordResponse)
async def get_capture(capture_id: str, request: Request) -> CaptureRecordResponse:
    data = await _get_service(request).get_capture(capture_id)
    seq = await request.app.state.bus.latest_seq()
    return CaptureRecordResponse.model_validate({**data, "as_of_seq": seq})


@router.post("/{capture_id}/stop", response_model=CaptureRecordResponse)
async def stop_capture(
    capture_id: str,
    request: Request,
    actor: str = Depends(require_operator),
) -> CaptureRecordResponse:
    data = await _get_service(request).stop_capture(capture_id, actor=actor)
    seq = await request.app.state.bus.latest_seq()
    return CaptureRecordResponse.model_validate({**data, "as_of_seq": seq})


@router.delete("/{capture_id}", response_model=CaptureDeleteResponse)
async def delete_capture(
    capture_id: str,
    request: Request,
    actor: str = Depends(require_operator),
) -> CaptureDeleteResponse:
    data = await _get_service(request).delete_capture(capture_id, actor=actor)
    seq = await request.app.state.bus.latest_seq()
    return CaptureDeleteResponse.model_validate({**data, "as_of_seq": seq})


@router.get("/{capture_id}/download")
async def download_capture(
    capture_id: str,
    request: Request,
    format: Literal["pcap", "pcapng"] = Query(default="pcapng"),
) -> FileResponse:
    export_path, filename, sha256, media_type = await _get_service(request).prepare_download(
        capture_id,
        format,
    )
    return FileResponse(
        path=str(export_path),
        media_type=media_type,
        filename=filename,
        headers={
            "X-ONYX-Artifact-SHA256": sha256,
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


@router.get("/{capture_id}/summary", response_model=CaptureSummaryResponse)
async def get_capture_summary(
    capture_id: str,
    request: Request,
    burst_gap_ms: float | None = Query(default=None, ge=1.0, le=10_000.0),
) -> CaptureSummaryResponse:
    data = await _get_service(request).get_summary(capture_id, burst_gap_ms=burst_gap_ms)
    seq = await request.app.state.bus.latest_seq()
    return CaptureSummaryResponse.model_validate({**data, "as_of_seq": seq})


@router.get("/{capture_id}/flows", response_model=CaptureFlowsResponse)
async def get_capture_flows(capture_id: str, request: Request) -> CaptureFlowsResponse:
    data = await _get_service(request).get_flows(capture_id)
    seq = await request.app.state.bus.latest_seq()
    return CaptureFlowsResponse.model_validate({**data, "as_of_seq": seq})


@router.get("/{capture_id}/packets", response_model=CapturePacketsResponse)
async def get_capture_packets(
    capture_id: str,
    request: Request,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    filter: str = Query(default="", max_length=512),
) -> CapturePacketsResponse:
    data = await _get_service(request).get_packets(
        capture_id,
        offset=offset,
        limit=limit,
        display_filter=filter,
    )
    seq = await request.app.state.bus.latest_seq()
    return CapturePacketsResponse.model_validate({**data, "as_of_seq": seq})


@router.get("/{capture_id}/timeline", response_model=CaptureTimelineResponse)
async def get_capture_timeline(capture_id: str, request: Request) -> CaptureTimelineResponse:
    data = await _get_service(request).get_timeline(capture_id)
    seq = await request.app.state.bus.latest_seq()
    return CaptureTimelineResponse.model_validate({**data, "as_of_seq": seq})
