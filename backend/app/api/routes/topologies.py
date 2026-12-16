"""Versioned Network Architect REST endpoints (TECHNICAL_DESIGN.md §5)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import PlainTextResponse

from app.api.schemas import (
    LinkCreateRequest,
    LinkDeleteResponse,
    LinkMutationResponse,
    LinkUpdateRequest,
    NodeCreateRequest,
    NodeDeleteResponse,
    NodeMutationResponse,
    NodeUpdateRequest,
    TopologyCreateRequest,
    TopologyDeleteResponse,
    TopologyDuplicateRequest,
    TopologyExportDocument,
    TopologyImportRequest,
    TopologyImportResponse,
    TopologyListResponse,
    TopologyResponse,
    TopologyRevisionCreateRequest,
    TopologyRevisionDetailResponse,
    TopologyRevisionListResponse,
    TopologyRevisionSummary,
    TopologySummaryResponse,
    TopologyUpdateRequest,
    TopologyValidationResponse,
)
from app.core.permissions import require_operator
from app.network.service import TopologyService, parse_if_match_version
from app.network.topology import build_export_document, serialize_export_document

router = APIRouter(prefix="/topologies", tags=["topologies"])


def _get_service(request: Request) -> TopologyService:
    return TopologyService(
        db=request.app.state.db,
        bus=request.app.state.bus,
        settings=request.app.state.settings,
        sampler=request.app.state.sampler,
    )


import re


_VERIFICATION_CLUTTER_RE = re.compile(
    r"^(?:phase1[4-8]-[a-z0-9_-]*verify|phase18-(?:agency-lab|8nation-scaling)|verify[-_]|test[-_]verify)",
    re.IGNORECASE,
)
_DUPLICATE_PRESET_PREFIXES = (
    "lab-min (loopback)",
    "lab-min (namespaced)",
    "lab-small (loopback)",
    "lab-small (namespaced)",
)


def _filter_topology_clutter(items: list[dict[str, object]]) -> list[dict[str, object]]:
    """Hide automated verification runs and collapse repeated preset copies (keep newest)."""
    filtered: list[dict[str, object]] = []
    seen_presets: set[str] = set()
    for item in items:
        name = str(item.get("name") or "").strip()
        if _VERIFICATION_CLUTTER_RE.search(name):
            continue
        lower_name = name.lower()
        preset_key = next((p for p in _DUPLICATE_PRESET_PREFIXES if lower_name == p), None)
        if preset_key is not None:
            if preset_key in seen_presets:
                continue
            seen_presets.add(preset_key)
        filtered.append(item)
    return filtered


@router.get("", response_model=TopologyListResponse)
async def list_topologies(
    request: Request,
    include_verification: bool = Query(
        default=False,
        description="Include automated phase verification runs and duplicate preset topologies.",
    ),
) -> TopologyListResponse:
    svc = _get_service(request)
    items, as_of_seq = await svc.list_topologies()
    visible = items if include_verification else _filter_topology_clutter(items)
    return TopologyListResponse(
        topologies=[TopologySummaryResponse(**item) for item in visible],
        count=len(visible),
        as_of_seq=as_of_seq,
    )


@router.post("", response_model=TopologyResponse, status_code=201)
async def create_topology(
    body: TopologyCreateRequest,
    request: Request,
    response: Response,
    actor: str = Depends(require_operator),
) -> TopologyResponse:
    svc = _get_service(request)
    topo, seq = await svc.create_topology(
        name=body.name,
        description=body.description,
        tor_backend=body.tor_backend,
        lab_cidr=body.lab_cidr,
        initial_nodes=[n.model_dump(mode="json") for n in body.nodes],
        initial_links=[item.model_dump(mode="json") for item in body.links],
        actor=actor,
    )
    export_doc = build_export_document(topo)
    assert export_doc.document_sha256 is not None
    response.headers["ETag"] = f'"{topo.version}"'
    return TopologyResponse(
        topology=topo,
        revisions=[],
        document_sha256=export_doc.document_sha256,
        as_of_seq=seq,
    )


@router.post("/import", response_model=TopologyImportResponse, status_code=201)
async def import_topology(
    body: TopologyImportRequest,
    request: Request,
    response: Response,
    actor: str = Depends(require_operator),
) -> TopologyImportResponse:
    svc = _get_service(request)
    topo, digest, seq = await svc.import_topology(
        content=body.content,
        fmt=body.format,
        name_override=body.name,
        actor=actor,
    )
    response.headers["ETag"] = f'"{topo.version}"'
    response.headers["X-ONYX-Document-SHA256"] = digest
    return TopologyImportResponse(
        topology=topo,
        document_sha256=digest,
        as_of_seq=seq,
    )


@router.get("/{topology_id}", response_model=TopologyResponse)
async def get_topology(
    topology_id: str,
    request: Request,
    response: Response,
) -> TopologyResponse:
    svc = _get_service(request)
    topo, revisions, as_of_seq = await svc.get_topology(topology_id)
    export_doc = build_export_document(topo)
    assert export_doc.document_sha256 is not None
    response.headers["ETag"] = f'"{topo.version}"'
    return TopologyResponse(
        topology=topo,
        revisions=[TopologyRevisionSummary(**rev) for rev in revisions],
        document_sha256=export_doc.document_sha256,
        as_of_seq=as_of_seq,
    )


@router.patch("/{topology_id}", response_model=TopologyResponse)
async def update_topology(
    topology_id: str,
    body: TopologyUpdateRequest,
    request: Request,
    response: Response,
    if_match: str | None = Header(default=None, alias="If-Match"),
    actor: str = Depends(require_operator),
) -> TopologyResponse:
    expected_version = parse_if_match_version(if_match, topology_id=topology_id)
    svc = _get_service(request)
    topo, seq = await svc.update_topology(
        topology_id,
        expected_version=expected_version,
        name=body.name,
        description=body.description,
        tor_backend=body.tor_backend,
        lab_cidr=body.lab_cidr,
        actor=actor,
    )
    _, revisions, _ = await svc.get_topology(topology_id)
    export_doc = build_export_document(topo)
    assert export_doc.document_sha256 is not None
    response.headers["ETag"] = f'"{topo.version}"'
    return TopologyResponse(
        topology=topo,
        revisions=[TopologyRevisionSummary(**rev) for rev in revisions],
        document_sha256=export_doc.document_sha256,
        as_of_seq=seq,
    )


@router.delete("/{topology_id}", response_model=TopologyDeleteResponse)
async def delete_topology(
    topology_id: str,
    request: Request,
    if_match: str | None = Header(default=None, alias="If-Match"),
    actor: str = Depends(require_operator),
) -> TopologyDeleteResponse:
    expected_version = parse_if_match_version(if_match, topology_id=topology_id)
    svc = _get_service(request)
    seq = await svc.delete_topology(topology_id, expected_version=expected_version, actor=actor)
    return TopologyDeleteResponse(deleted=True, topology_id=topology_id, as_of_seq=seq)


@router.post("/{topology_id}/nodes", response_model=NodeMutationResponse, status_code=201)
async def create_node(
    topology_id: str,
    body: NodeCreateRequest,
    request: Request,
    response: Response,
    if_match: str | None = Header(default=None, alias="If-Match"),
    actor: str = Depends(require_operator),
) -> NodeMutationResponse:
    expected_version = parse_if_match_version(if_match, topology_id=topology_id)
    svc = _get_service(request)
    node, new_version, seq = await svc.add_node(
        topology_id,
        expected_version=expected_version,
        name=body.name,
        kind=body.kind,
        execution=body.execution,
        config=body.config,
        layout=body.layout,
        tags=body.tags,
        adversary_profile_id=body.adversary_profile_id,
        actor=actor,
    )
    response.headers["ETag"] = f'"{new_version}"'
    return NodeMutationResponse(
        topology_id=topology_id,
        version=new_version,
        node=node,
        as_of_seq=seq,
    )


@router.patch("/{topology_id}/nodes/{node_id}", response_model=NodeMutationResponse)
async def update_node(
    topology_id: str,
    node_id: str,
    body: NodeUpdateRequest,
    request: Request,
    response: Response,
    if_match: str | None = Header(default=None, alias="If-Match"),
    actor: str = Depends(require_operator),
) -> NodeMutationResponse:
    expected_version = parse_if_match_version(if_match, topology_id=topology_id)
    svc = _get_service(request)
    node, new_version, seq = await svc.update_node(
        topology_id,
        node_id,
        expected_version=expected_version,
        name=body.name,
        kind=body.kind,
        execution=body.execution,
        config=body.config,
        layout=body.layout,
        tags=body.tags,
        adversary_profile_id=body.adversary_profile_id,
        adversary_profile_provided="adversary_profile_id" in body.model_fields_set,
        actor=actor,
    )
    response.headers["ETag"] = f'"{new_version}"'
    return NodeMutationResponse(
        topology_id=topology_id,
        version=new_version,
        node=node,
        as_of_seq=seq,
    )


@router.delete("/{topology_id}/nodes/{node_id}", response_model=NodeDeleteResponse)
async def delete_node(
    topology_id: str,
    node_id: str,
    request: Request,
    response: Response,
    if_match: str | None = Header(default=None, alias="If-Match"),
    actor: str = Depends(require_operator),
) -> NodeDeleteResponse:
    expected_version = parse_if_match_version(if_match, topology_id=topology_id)
    svc = _get_service(request)
    deleted_links, new_version, seq = await svc.delete_node(
        topology_id,
        node_id,
        expected_version=expected_version,
        actor=actor,
    )
    response.headers["ETag"] = f'"{new_version}"'
    return NodeDeleteResponse(
        topology_id=topology_id,
        version=new_version,
        deleted_node_id=node_id,
        deleted_link_ids=deleted_links,
        as_of_seq=seq,
    )


@router.post("/{topology_id}/links", response_model=LinkMutationResponse, status_code=201)
async def create_link(
    topology_id: str,
    body: LinkCreateRequest,
    request: Request,
    response: Response,
    if_match: str | None = Header(default=None, alias="If-Match"),
    actor: str = Depends(require_operator),
) -> LinkMutationResponse:
    expected_version = parse_if_match_version(if_match, topology_id=topology_id)
    svc = _get_service(request)
    link, new_version, seq = await svc.add_link(
        topology_id,
        expected_version=expected_version,
        a=body.a,
        b=body.b,
        kind=body.kind,
        conditions=body.conditions,
        actor=actor,
    )
    response.headers["ETag"] = f'"{new_version}"'
    return LinkMutationResponse(
        topology_id=topology_id,
        version=new_version,
        link=link,
        as_of_seq=seq,
    )


@router.patch("/{topology_id}/links/{link_id}", response_model=LinkMutationResponse)
async def update_link(
    topology_id: str,
    link_id: str,
    body: LinkUpdateRequest,
    request: Request,
    response: Response,
    if_match: str | None = Header(default=None, alias="If-Match"),
    actor: str = Depends(require_operator),
) -> LinkMutationResponse:
    expected_version = parse_if_match_version(if_match, topology_id=topology_id)
    svc = _get_service(request)
    link, new_version, seq = await svc.update_link(
        topology_id,
        link_id,
        expected_version=expected_version,
        kind=body.kind,
        conditions=body.conditions,
        actor=actor,
    )
    response.headers["ETag"] = f'"{new_version}"'
    return LinkMutationResponse(
        topology_id=topology_id,
        version=new_version,
        link=link,
        as_of_seq=seq,
    )


@router.delete("/{topology_id}/links/{link_id}", response_model=LinkDeleteResponse)
async def delete_link(
    topology_id: str,
    link_id: str,
    request: Request,
    response: Response,
    if_match: str | None = Header(default=None, alias="If-Match"),
    actor: str = Depends(require_operator),
) -> LinkDeleteResponse:
    expected_version = parse_if_match_version(if_match, topology_id=topology_id)
    svc = _get_service(request)
    new_version, seq = await svc.delete_link(
        topology_id,
        link_id,
        expected_version=expected_version,
        actor=actor,
    )
    response.headers["ETag"] = f'"{new_version}"'
    return LinkDeleteResponse(
        topology_id=topology_id,
        version=new_version,
        deleted_link_id=link_id,
        as_of_seq=seq,
    )


@router.post("/{topology_id}/validate", response_model=TopologyValidationResponse)
async def validate_topology_endpoint(
    topology_id: str,
    request: Request,
    actor: str = Depends(require_operator),
) -> TopologyValidationResponse:
    svc = _get_service(request)
    report, seq = await svc.validate_topology(topology_id, actor=actor)
    return TopologyValidationResponse(**report.model_dump(), as_of_seq=seq)


@router.post("/{topology_id}/revisions", response_model=TopologyRevisionDetailResponse, status_code=201)
async def create_revision(
    topology_id: str,
    request: Request,
    body: TopologyRevisionCreateRequest | None = None,
    if_match: str | None = Header(default=None, alias="If-Match"),
    actor: str = Depends(require_operator),
) -> TopologyRevisionDetailResponse:
    expected_version = (
        parse_if_match_version(if_match, topology_id=topology_id) if if_match is not None else None
    )
    svc = _get_service(request)
    rec, seq = await svc.save_revision(
        topology_id,
        expected_version=expected_version,
        label=body.label if body else None,
        actor=actor,
    )
    return TopologyRevisionDetailResponse(
        topology_id=rec["topology_id"],
        revision=rec["revision"],
        label=rec["label"],
        sha256=rec["sha256"],
        document=TopologyExportDocument.model_validate(rec["document"]),
        created_at=rec["created_at"],
        as_of_seq=seq,
    )


@router.get("/{topology_id}/revisions", response_model=TopologyRevisionListResponse)
async def list_revisions(topology_id: str, request: Request) -> TopologyRevisionListResponse:
    svc = _get_service(request)
    revs, as_of_seq = await svc.list_revisions(topology_id)
    return TopologyRevisionListResponse(
        topology_id=topology_id,
        revisions=[TopologyRevisionSummary(**item) for item in revs],
        count=len(revs),
        as_of_seq=as_of_seq,
    )


@router.get("/{topology_id}/revisions/{revision}", response_model=TopologyRevisionDetailResponse)
async def get_revision(
    topology_id: str,
    revision: int,
    request: Request,
) -> TopologyRevisionDetailResponse:
    svc = _get_service(request)
    rec, as_of_seq = await svc.get_revision(topology_id, revision)
    return TopologyRevisionDetailResponse(
        topology_id=rec["topology_id"],
        revision=rec["revision"],
        label=rec["label"],
        sha256=rec["sha256"],
        document=TopologyExportDocument.model_validate(rec["document"]),
        created_at=rec["created_at"],
        as_of_seq=as_of_seq,
    )


@router.post("/{topology_id}/duplicate", response_model=TopologyResponse, status_code=201)
async def duplicate_topology(
    topology_id: str,
    request: Request,
    response: Response,
    body: TopologyDuplicateRequest | None = None,
    actor: str = Depends(require_operator),
) -> TopologyResponse:
    svc = _get_service(request)
    topo, seq = await svc.duplicate_topology(
        topology_id,
        new_name=body.name if body else None,
        actor=actor,
    )
    export_doc = build_export_document(topo)
    assert export_doc.document_sha256 is not None
    response.headers["ETag"] = f'"{topo.version}"'
    return TopologyResponse(
        topology=topo,
        revisions=[],
        document_sha256=export_doc.document_sha256,
        as_of_seq=seq,
    )


@router.get("/{topology_id}/export")
async def export_topology(
    topology_id: str,
    request: Request,
    fmt: Literal["json", "yaml"] = Query(default="json", alias="format"),
) -> PlainTextResponse:
    svc = _get_service(request)
    doc = await svc.export_topology(topology_id)
    assert doc.document_sha256 is not None
    serialized = serialize_export_document(doc, fmt)
    media_type = "application/x-yaml" if fmt == "yaml" else "application/json"
    safe_slug = "".join(
        ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in doc.topology.name
    ).strip("_")
    filename = f"{safe_slug or topology_id}.{fmt}"
    return PlainTextResponse(
        content=serialized,
        media_type=media_type,
        headers={
            "X-ONYX-Document-SHA256": doc.document_sha256,
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )
