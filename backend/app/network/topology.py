"""Canonical topology domain models, lossless export documents, and SHA-256 hashing."""

from __future__ import annotations

import hashlib
import ipaddress
import json
from datetime import datetime
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.errors import OnyxError
from app.network.links import LinkModel
from app.network.nodes import NodeModel

TorBackend = Literal["loopback", "namespaced"]


def normalize_lab_cidr(value: str) -> str:
    """Validate and normalize an IPv4 private subnet string."""
    try:
        net = ipaddress.ip_network(value, strict=False)
    except ValueError as exc:
        msg = f"Invalid IPv4 network '{value}'"
        raise ValueError(msg) from exc
    if not isinstance(net, ipaddress.IPv4Network) or not net.is_private:
        msg = f"Topology lab_cidr '{value}' must be an RFC 1918 private IPv4 network."
        raise ValueError(msg)
    return str(net)


class TopologyModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str = Field(min_length=1, max_length=128)
    description: str = ""
    version: int = Field(ge=1)
    tor_backend: TorBackend = "namespaced"
    lab_cidr: str = "10.66.1.0/24"
    nodes: list[NodeModel] = Field(default_factory=list)
    links: list[LinkModel] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    @field_validator("lab_cidr")
    @classmethod
    def _validate_cidr(cls, value: str) -> str:
        return normalize_lab_cidr(value)


class TopologyDocumentPayload(BaseModel):
    """Portable, lossless topology payload embedded in revisions and export/import files."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    description: str = ""
    tor_backend: TorBackend = "namespaced"
    lab_cidr: str = "10.66.1.0/24"
    nodes: list[NodeModel] = Field(default_factory=list)
    links: list[LinkModel] = Field(default_factory=list)

    @field_validator("lab_cidr")
    @classmethod
    def _validate_cidr(cls, value: str) -> str:
        return normalize_lab_cidr(value)


class TopologyExportDocument(BaseModel):
    """Versioned lossless interchange format for JSON and YAML export/import."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    document_sha256: str | None = None
    topology: TopologyDocumentPayload


def _canonical_node_sort_key(node: NodeModel) -> tuple[str, str, str, str, str, str]:
    return (
        node.name,
        node.kind.value,
        node.execution.value,
        json.dumps(node.config, sort_keys=True, separators=(",", ":")),
        json.dumps(node.layout.model_dump(mode="json"), sort_keys=True, separators=(",", ":")),
        json.dumps(node.tags, separators=(",", ":")),
    )


def canonicalize_topology_payload(payload: TopologyDocumentPayload) -> dict[str, Any]:
    """Produce a deterministic, DB-ID-independent canonical dict for lossless hashing.

    Every semantic field (metadata, node name/kind/execution/config/layout/tags/adversary_profile_id,
    link endpoints/kind/conditions) is preserved; only ephemeral database IDs are canonicalized to
    stable ordinal references (`n0`, `n1`, ...) so export -> import -> export is strictly hash-equal.
    """
    sorted_nodes = sorted(payload.nodes, key=_canonical_node_sort_key)
    id_to_ref: dict[str, str] = {}
    canonical_nodes: list[dict[str, Any]] = []
    for idx, node in enumerate(sorted_nodes):
        ref = f"n{idx}"
        id_to_ref[node.id] = ref
        canonical_nodes.append(
            {
                "ref": ref,
                "name": node.name,
                "kind": node.kind.value,
                "execution": node.execution.value,
                "config": node.config,
                "layout": node.layout.model_dump(mode="json"),
                "tags": list(node.tags),
                "adversary_profile_id": node.adversary_profile_id,
            }
        )

    canonical_links: list[dict[str, Any]] = []
    for link in payload.links:
        mapped_a = id_to_ref.get(link.a, link.a)
        mapped_b = id_to_ref.get(link.b, link.b)
        canonical_links.append(
            {
                "a": mapped_a,
                "b": mapped_b,
                "kind": link.kind,
                "conditions": link.conditions.model_dump(mode="json"),
            }
        )
    canonical_links.sort(
        key=lambda item: (
            str(item["a"]),
            str(item["b"]),
            str(item["kind"]),
            json.dumps(item["conditions"], sort_keys=True, separators=(",", ":")),
        )
    )

    return {
        "schema_version": "1.0",
        "name": payload.name,
        "description": payload.description,
        "tor_backend": payload.tor_backend,
        "lab_cidr": payload.lab_cidr,
        "nodes": canonical_nodes,
        "links": canonical_links,
    }


def compute_topology_sha256(payload: TopologyDocumentPayload) -> str:
    """Compute SHA-256 hex digest of the canonical topology representation."""
    canonical = canonicalize_topology_payload(payload)
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_export_document(topology: TopologyModel) -> TopologyExportDocument:
    """Build a canonical lossless export envelope with computed SHA-256."""
    payload = TopologyDocumentPayload(
        name=topology.name,
        description=topology.description,
        tor_backend=topology.tor_backend,
        lab_cidr=topology.lab_cidr,
        nodes=topology.nodes,
        links=topology.links,
    )
    digest = compute_topology_sha256(payload)
    return TopologyExportDocument(
        schema_version="1.0",
        document_sha256=digest,
        topology=payload,
    )


def serialize_export_document(doc: TopologyExportDocument, fmt: Literal["json", "yaml"]) -> str:
    """Serialize an export document to formatted JSON or safe YAML."""
    raw = doc.model_dump(mode="json")
    if fmt == "yaml":
        return str(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True))
    return json.dumps(raw, indent=2, sort_keys=False) + "\n"


def parse_import_document(
    content: str,
    fmt: Literal["json", "yaml"],
) -> TopologyExportDocument:
    """Parse and validate an imported JSON or YAML topology document."""
    try:
        parsed_raw = yaml.safe_load(content) if fmt == "yaml" else json.loads(content)
    except (json.JSONDecodeError, yaml.YAMLError) as exc:
        raise OnyxError(
            "INVALID_IMPORT_DOCUMENT",
            f"Failed to parse {fmt.upper()} topology document: {exc}",
            http_status=400,
        ) from exc

    if not isinstance(parsed_raw, dict):
        raise OnyxError(
            "INVALID_IMPORT_DOCUMENT",
            "Imported topology document must decode to a JSON/YAML object.",
            http_status=400,
        )

    try:
        doc = TopologyExportDocument.model_validate(parsed_raw)
    except Exception as exc:
        raise OnyxError(
            "INVALID_IMPORT_DOCUMENT",
            f"Imported topology document failed schema validation: {exc}",
            http_status=422,
        ) from exc

    computed = compute_topology_sha256(doc.topology)
    if doc.document_sha256 is not None and doc.document_sha256 != computed:
        raise OnyxError(
            "IMPORT_CHECKSUM_MISMATCH",
            (
                "Imported topology document SHA-256 does not match its contents "
                f"(declared {doc.document_sha256}, computed {computed})."
            ),
            http_status=422,
            extra={"declared_sha256": doc.document_sha256, "computed_sha256": computed},
        )
    return doc
