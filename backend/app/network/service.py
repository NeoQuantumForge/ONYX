"""Topology Architect application service: CRUD, optimistic concurrency, revisions, import/export."""

from __future__ import annotations

import ipaddress
from datetime import UTC, datetime
from typing import Any, Literal

from app.core.config import Settings
from app.core.errors import (
    NotFoundError,
    OnyxError,
    PreconditionRequiredError,
    TopologyVersionConflictError,
)
from app.core.event_types import EventSeverity, SubjectRef
from app.core.events import EventBus, generate_prefixed_id
from app.core.provenance import Mode
from app.database.engine import DatabaseManager
from app.database.models import TopologyRecord
from app.database.repositories.system import AuditRepository
from app.database.repositories.topologies import TopologyRepository
from app.infrastructure.capabilities import inspect_capabilities
from app.monitoring.resources import ResourceSampler
from app.network.links import LinkConditions, LinkKind, LinkModel
from app.network.nodes import NodeLayout, NodeModel
from app.network.topology import (
    TopologyDocumentPayload,
    TopologyExportDocument,
    TopologyModel,
    TorBackend,
    build_export_document,
    compute_topology_sha256,
    normalize_lab_cidr,
    parse_import_document,
)
from app.network.validation import TopologyValidationReport, validate_topology
from app.protocols.registry import (
    DEFAULT_EXECUTION_BY_KIND,
    Execution,
    NodeKind,
    validate_execution_for_kind,
    validate_node_config,
)


def parse_if_match_version(raw_header: str | None, *, topology_id: str) -> int:
    """Parse an HTTP `If-Match` version header (e.g. `3`, `"3"`, `W/"3"`)."""
    if raw_header is None or not raw_header.strip():
        raise PreconditionRequiredError("topology", topology_id)
    cleaned = raw_header.strip()
    if cleaned.startswith("W/"):
        cleaned = cleaned[2:].strip()
    if len(cleaned) >= 2 and cleaned[0] == '"' and cleaned[-1] == '"':
        cleaned = cleaned[1:-1].strip()
    try:
        version = int(cleaned)
    except ValueError as exc:
        raise OnyxError(
            "INVALID_IF_MATCH",
            f"If-Match header '{raw_header}' must be a positive integer topology version.",
            http_status=400,
        ) from exc
    if version < 1:
        raise OnyxError(
            "INVALID_IF_MATCH",
            f"If-Match header '{raw_header}' must be >= 1.",
            http_status=400,
        )
    return version


def default_topology_lab_cidr(settings: Settings) -> str:
    """Derive a default /24 slice inside `ONYX_LAB_CIDR`."""
    host_net = ipaddress.IPv4Network(settings.lab_cidr, strict=False)
    if host_net.prefixlen >= 24:
        return str(host_net)
    subnets = list(host_net.subnets(new_prefix=24))
    # Use the second /24 (e.g. 10.66.1.0/24) when available, else the first.
    return str(subnets[1] if len(subnets) > 1 else subnets[0])


def _assert_version_matches(topo: TopologyRecord, expected_version: int) -> None:
    if topo.version != expected_version:
        raise TopologyVersionConflictError(topo.id, expected_version, topo.version)


def _normalize_new_node(
    *,
    name: str,
    kind: NodeKind,
    execution: Execution | None,
    config: dict[str, Any] | None,
    layout: NodeLayout | None,
    tags: list[str] | None,
    adversary_profile_id: str | None,
    node_id: str | None = None,
) -> NodeModel:
    resolved_exec = execution if execution is not None else DEFAULT_EXECUTION_BY_KIND[kind]
    validate_execution_for_kind(kind, resolved_exec)
    validated_config = validate_node_config(kind, config)
    return NodeModel(
        id=node_id or generate_prefixed_id("node"),
        name=name.strip(),
        kind=kind,
        execution=resolved_exec,
        config=validated_config,
        layout=layout or NodeLayout(),
        tags=[t.strip() for t in (tags or []) if t.strip()],
        adversary_profile_id=adversary_profile_id,
    )


class TopologyService:
    """Domain service managing versioned topologies with transactional outbox events."""

    def __init__(
        self,
        db: DatabaseManager,
        bus: EventBus,
        settings: Settings,
        sampler: ResourceSampler,
    ) -> None:
        self._db = db
        self._bus = bus
        self._settings = settings
        self._sampler = sampler

    async def list_topologies(self) -> tuple[list[dict[str, Any]], int]:
        async with self._db.read_session() as session:
            items = await TopologyRepository.list_summaries(session)
        as_of_seq = await self._bus.latest_seq()
        return items, as_of_seq

    async def get_topology(self, topology_id: str) -> tuple[TopologyModel, list[dict[str, Any]], int]:
        async with self._db.read_session() as session:
            topo = await TopologyRepository.get_full(session, topology_id)
            if topo is None:
                raise NotFoundError("topology", topology_id)
            rev_rows = await TopologyRepository.list_revisions(session, topology_id)
        revisions = [
            {
                "revision": r.revision,
                "label": r.label,
                "sha256": r.sha256,
                "created_at": r.created_at,
            }
            for r in rev_rows
        ]
        as_of_seq = await self._bus.latest_seq()
        return topo, revisions, as_of_seq

    async def create_topology(
        self,
        *,
        name: str,
        description: str,
        tor_backend: TorBackend,
        lab_cidr: str | None,
        initial_nodes: list[dict[str, Any]] | None,
        initial_links: list[dict[str, Any]] | None,
        actor: str,
    ) -> tuple[TopologyModel, int]:
        resolved_cidr = (
            normalize_lab_cidr(lab_cidr) if lab_cidr else default_topology_lab_cidr(self._settings)
        )
        topo_id = generate_prefixed_id("top")

        id_map: dict[str, str] = {}
        name_map: dict[str, str] = {}
        nodes: list[NodeModel] = []
        for raw_node in initial_nodes or []:
            kind = NodeKind(raw_node["kind"])
            raw_exec = raw_node.get("execution")
            execution = Execution(raw_exec) if raw_exec is not None else None
            layout_raw = raw_node.get("layout")
            layout = NodeLayout.model_validate(layout_raw) if layout_raw is not None else NodeLayout()
            new_node = _normalize_new_node(
                name=str(raw_node["name"]),
                kind=kind,
                execution=execution,
                config=raw_node.get("config"),
                layout=layout,
                tags=raw_node.get("tags"),
                adversary_profile_id=raw_node.get("adversary_profile_id"),
            )
            if raw_node.get("id"):
                id_map[str(raw_node["id"])] = new_node.id
            name_map.setdefault(new_node.name, new_node.id)
            nodes.append(new_node)

        node_ids = {n.id for n in nodes}
        links: list[LinkModel] = []
        for raw_link in initial_links or []:
            raw_a = str(raw_link["a"])
            raw_b = str(raw_link["b"])
            mapped_a = id_map.get(raw_a, name_map.get(raw_a, raw_a))
            mapped_b = id_map.get(raw_b, name_map.get(raw_b, raw_b))
            if mapped_a not in node_ids or mapped_b not in node_ids:
                raise OnyxError(
                    "INVALID_LINK_ENDPOINT",
                    f"Initial link references unknown node(s): a='{raw_a}', b='{raw_b}'.",
                    http_status=422,
                )
            if mapped_a == mapped_b:
                raise OnyxError(
                    "SELF_LINK_FORBIDDEN",
                    f"Self-links are forbidden (node '{mapped_a}').",
                    http_status=422,
                )
            cond_raw = raw_link.get("conditions")
            conditions = LinkConditions.model_validate(cond_raw) if cond_raw is not None else LinkConditions()
            links.append(
                LinkModel(
                    id=generate_prefixed_id("link"),
                    a=mapped_a,
                    b=mapped_b,
                    kind=raw_link.get("kind", "wan"),
                    conditions=conditions,
                )
            )

        async with self._db.write_session() as session:
            topo = await TopologyRepository.create_topology(
                session,
                topology_id=topo_id,
                name=name.strip(),
                description=description.strip(),
                tor_backend=tor_backend,
                lab_cidr=resolved_cidr,
                nodes=nodes,
                links=links,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="topology.create",
                target=topo.id,
                outcome="ok",
                details={
                    "name": topo.name,
                    "tor_backend": topo.tor_backend,
                    "node_count": len(topo.nodes),
                    "link_count": len(topo.links),
                },
            )
            envelope = await self._bus.stage_in_tx(
                session,
                event_type="topology.created",
                payload={
                    "topology_id": topo.id,
                    "name": topo.name,
                    "tor_backend": topo.tor_backend,
                    "lab_cidr": topo.lab_cidr,
                    "node_count": len(topo.nodes),
                    "link_count": len(topo.links),
                },
                source="network.topology",
                mode=Mode.REAL,
                severity=EventSeverity.INFO,
                topology_id=topo.id,
                topology_version=topo.version,
            )
        self._bus.fanout(envelope)
        return topo, envelope.seq

    async def update_topology(
        self,
        topology_id: str,
        *,
        expected_version: int,
        name: str | None,
        description: str | None,
        tor_backend: TorBackend | None,
        lab_cidr: str | None,
        actor: str,
    ) -> tuple[TopologyModel, int]:
        async with self._db.write_session() as session:
            topo_rec = await TopologyRepository.get_record(session, topology_id)
            if topo_rec is None:
                raise NotFoundError("topology", topology_id)
            _assert_version_matches(topo_rec, expected_version)

            if name is not None:
                topo_rec.name = name.strip()
            if description is not None:
                topo_rec.description = description.strip()
            if tor_backend is not None:
                topo_rec.tor_backend = tor_backend
            if lab_cidr is not None:
                topo_rec.lab_cidr = normalize_lab_cidr(lab_cidr)

            new_version = await TopologyRepository.bump_version(topo_rec)
            await session.flush()
            updated = await TopologyRepository.get_full(session, topology_id)
            assert updated is not None

            await AuditRepository.record(
                session,
                actor=actor,
                action="topology.update",
                target=topology_id,
                outcome="ok",
                details={"version": new_version, "name": updated.name, "tor_backend": updated.tor_backend},
            )
            envelope = await self._bus.stage_in_tx(
                session,
                event_type="topology.updated",
                payload={
                    "topology_id": topology_id,
                    "name": updated.name,
                    "description": updated.description,
                    "tor_backend": updated.tor_backend,
                    "lab_cidr": updated.lab_cidr,
                },
                source="network.topology",
                mode=Mode.REAL,
                severity=EventSeverity.INFO,
                topology_id=topology_id,
                topology_version=new_version,
            )
        self._bus.fanout(envelope)
        return updated, envelope.seq

    async def delete_topology(
        self,
        topology_id: str,
        *,
        expected_version: int,
        actor: str,
    ) -> int:
        async with self._db.write_session() as session:
            topo_rec = await TopologyRepository.get_record(session, topology_id)
            if topo_rec is None:
                raise NotFoundError("topology", topology_id)
            _assert_version_matches(topo_rec, expected_version)
            topo_name = topo_rec.name
            await TopologyRepository.delete_topology(session, topo_rec)

            await AuditRepository.record(
                session,
                actor=actor,
                action="topology.delete",
                target=topology_id,
                outcome="ok",
                details={"name": topo_name, "version": expected_version},
            )
            envelope = await self._bus.stage_in_tx(
                session,
                event_type="topology.deleted",
                payload={"topology_id": topology_id, "name": topo_name},
                source="network.topology",
                mode=Mode.REAL,
                severity=EventSeverity.NOTICE,
                topology_id=topology_id,
                topology_version=expected_version,
            )
        self._bus.fanout(envelope)
        return envelope.seq

    async def add_node(
        self,
        topology_id: str,
        *,
        expected_version: int,
        name: str,
        kind: NodeKind,
        execution: Execution | None,
        config: dict[str, Any] | None,
        layout: NodeLayout | None,
        tags: list[str] | None,
        adversary_profile_id: str | None,
        actor: str,
    ) -> tuple[NodeModel, int, int]:
        node = _normalize_new_node(
            name=name,
            kind=kind,
            execution=execution,
            config=config,
            layout=layout,
            tags=tags,
            adversary_profile_id=adversary_profile_id,
        )
        async with self._db.write_session() as session:
            topo_rec = await TopologyRepository.get_record(session, topology_id)
            if topo_rec is None:
                raise NotFoundError("topology", topology_id)
            _assert_version_matches(topo_rec, expected_version)

            created = await TopologyRepository.add_node(session, topology_id, node)
            new_version = await TopologyRepository.bump_version(topo_rec)

            await AuditRepository.record(
                session,
                actor=actor,
                action="topology.node_create",
                target=f"{topology_id}:{created.id}",
                outcome="ok",
                details={"name": created.name, "kind": created.kind.value, "version": new_version},
            )
            envelope = await self._bus.stage_in_tx(
                session,
                event_type="topology.node_created",
                payload={"node": created.model_dump(mode="json")},
                source="network.topology",
                mode=Mode.SIMULATED if created.execution == Execution.SIMULATED else Mode.REAL,
                severity=EventSeverity.INFO,
                subject=SubjectRef(node_id=created.id),
                topology_id=topology_id,
                topology_version=new_version,
            )
        self._bus.fanout(envelope)
        return created, new_version, envelope.seq

    async def update_node(
        self,
        topology_id: str,
        node_id: str,
        *,
        expected_version: int,
        name: str | None,
        kind: NodeKind | None,
        execution: Execution | None,
        config: dict[str, Any] | None,
        layout: NodeLayout | None,
        tags: list[str] | None,
        adversary_profile_id: str | None,
        adversary_profile_provided: bool,
        actor: str,
    ) -> tuple[NodeModel, int, int]:
        async with self._db.write_session() as session:
            topo_rec = await TopologyRepository.get_record(session, topology_id)
            if topo_rec is None:
                raise NotFoundError("topology", topology_id)
            _assert_version_matches(topo_rec, expected_version)

            node_row = await TopologyRepository.get_node(session, topology_id, node_id)
            if node_row is None:
                raise NotFoundError("node", node_id)

            next_kind = kind if kind is not None else NodeKind(node_row.kind)
            next_exec = execution if execution is not None else Execution(node_row.execution)
            if kind is not None and execution is None:
                # If switching kind and previous execution is incompatible, fall back to kind's default
                try:
                    validate_execution_for_kind(next_kind, next_exec)
                except OnyxError:
                    next_exec = DEFAULT_EXECUTION_BY_KIND[next_kind]
            validate_execution_for_kind(next_kind, next_exec)

            if config is not None:
                base_cfg = dict(node_row.config) if kind is None or kind.value == node_row.kind else {}
                base_cfg.update(config)
                next_config = validate_node_config(next_kind, base_cfg)
            elif kind is not None and kind.value != node_row.kind:
                next_config = validate_node_config(next_kind, {"address": node_row.config.get("address")})
            else:
                next_config = dict(node_row.config)

            if layout is not None:
                existing_layout = NodeLayout.model_validate(node_row.layout)
                merged_layout = NodeLayout(
                    architect=layout.architect if layout.architect is not None else existing_layout.architect,
                    globe=layout.globe if layout.globe is not None else existing_layout.globe,
                )
            else:
                merged_layout = NodeLayout.model_validate(node_row.layout)

            if name is not None:
                node_row.name = name.strip()
            node_row.kind = next_kind.value
            node_row.execution = next_exec.value
            node_row.config = next_config
            node_row.layout = merged_layout.model_dump(mode="json")
            if tags is not None:
                node_row.tags = [t.strip() for t in tags if t.strip()]
            if adversary_profile_provided:
                node_row.adversary_profile_id = adversary_profile_id
            node_row.updated_at = datetime.now(UTC)

            new_version = await TopologyRepository.bump_version(topo_rec)
            await session.flush()

            updated = NodeModel(
                id=node_row.id,
                name=node_row.name,
                kind=next_kind,
                execution=next_exec,
                config=next_config,
                layout=merged_layout,
                tags=list(node_row.tags),
                adversary_profile_id=node_row.adversary_profile_id,
            )

            await AuditRepository.record(
                session,
                actor=actor,
                action="topology.node_update",
                target=f"{topology_id}:{node_id}",
                outcome="ok",
                details={"name": updated.name, "version": new_version},
            )
            envelope = await self._bus.stage_in_tx(
                session,
                event_type="topology.node_updated",
                payload={"node": updated.model_dump(mode="json")},
                source="network.topology",
                mode=Mode.SIMULATED if updated.execution == Execution.SIMULATED else Mode.REAL,
                severity=EventSeverity.INFO,
                subject=SubjectRef(node_id=updated.id),
                topology_id=topology_id,
                topology_version=new_version,
            )
        self._bus.fanout(envelope)
        return updated, new_version, envelope.seq

    async def delete_node(
        self,
        topology_id: str,
        node_id: str,
        *,
        expected_version: int,
        actor: str,
    ) -> tuple[list[str], int, int]:
        async with self._db.write_session() as session:
            topo_rec = await TopologyRepository.get_record(session, topology_id)
            if topo_rec is None:
                raise NotFoundError("topology", topology_id)
            _assert_version_matches(topo_rec, expected_version)

            node_row = await TopologyRepository.get_node(session, topology_id, node_id)
            if node_row is None:
                raise NotFoundError("node", node_id)
            node_name = node_row.name

            deleted_links = await TopologyRepository.delete_node_and_links(session, topology_id, node_row)
            new_version = await TopologyRepository.bump_version(topo_rec)

            await AuditRepository.record(
                session,
                actor=actor,
                action="topology.node_delete",
                target=f"{topology_id}:{node_id}",
                outcome="ok",
                details={"name": node_name, "deleted_links": deleted_links, "version": new_version},
            )
            envelope = await self._bus.stage_in_tx(
                session,
                event_type="topology.node_deleted",
                payload={
                    "node_id": node_id,
                    "name": node_name,
                    "deleted_link_ids": deleted_links,
                },
                source="network.topology",
                mode=Mode.REAL,
                severity=EventSeverity.INFO,
                subject=SubjectRef(node_id=node_id),
                topology_id=topology_id,
                topology_version=new_version,
            )
        self._bus.fanout(envelope)
        return deleted_links, new_version, envelope.seq

    async def add_link(
        self,
        topology_id: str,
        *,
        expected_version: int,
        a: str,
        b: str,
        kind: LinkKind,
        conditions: LinkConditions | None,
        actor: str,
    ) -> tuple[LinkModel, int, int]:
        if a == b:
            raise OnyxError("SELF_LINK_FORBIDDEN", f"Self-links are forbidden (node '{a}').", http_status=422)
        async with self._db.write_session() as session:
            topo_rec = await TopologyRepository.get_record(session, topology_id)
            if topo_rec is None:
                raise NotFoundError("topology", topology_id)
            _assert_version_matches(topo_rec, expected_version)

            node_a = await TopologyRepository.get_node(session, topology_id, a)
            node_b = await TopologyRepository.get_node(session, topology_id, b)
            if node_a is None or node_b is None:
                missing = [ep for ep, row in ((a, node_a), (b, node_b)) if row is None]
                raise OnyxError(
                    "INVALID_LINK_ENDPOINT",
                    f"Link endpoint node(s) not found in topology '{topology_id}': {', '.join(missing)}.",
                    http_status=422,
                )

            link = LinkModel(
                id=generate_prefixed_id("link"),
                a=a,
                b=b,
                kind=kind,
                conditions=conditions or LinkConditions(),
            )
            created = await TopologyRepository.add_link(session, topology_id, link)
            new_version = await TopologyRepository.bump_version(topo_rec)

            await AuditRepository.record(
                session,
                actor=actor,
                action="topology.link_create",
                target=f"{topology_id}:{created.id}",
                outcome="ok",
                details={"a": a, "b": b, "kind": kind, "version": new_version},
            )
            envelope = await self._bus.stage_in_tx(
                session,
                event_type="topology.link_created",
                payload={"link": created.model_dump(mode="json")},
                source="network.topology",
                mode=Mode.REAL,
                severity=EventSeverity.INFO,
                subject=SubjectRef(link_id=created.id),
                topology_id=topology_id,
                topology_version=new_version,
            )
        self._bus.fanout(envelope)
        return created, new_version, envelope.seq

    async def update_link(
        self,
        topology_id: str,
        link_id: str,
        *,
        expected_version: int,
        kind: LinkKind | None,
        conditions: LinkConditions | None,
        actor: str,
    ) -> tuple[LinkModel, int, int]:
        async with self._db.write_session() as session:
            topo_rec = await TopologyRepository.get_record(session, topology_id)
            if topo_rec is None:
                raise NotFoundError("topology", topology_id)
            _assert_version_matches(topo_rec, expected_version)

            link_row = await TopologyRepository.get_link(session, topology_id, link_id)
            if link_row is None:
                raise NotFoundError("link", link_id)

            if kind is not None:
                link_row.kind = kind
            if conditions is not None:
                link_row.conditions = conditions.model_dump(mode="json")
            link_row.updated_at = datetime.now(UTC)

            new_version = await TopologyRepository.bump_version(topo_rec)
            await session.flush()

            updated = LinkModel(
                id=link_row.id,
                a=link_row.a_node_id,
                b=link_row.b_node_id,
                kind=link_row.kind,  # type: ignore[arg-type]
                conditions=LinkConditions.model_validate(link_row.conditions),
            )

            await AuditRepository.record(
                session,
                actor=actor,
                action="topology.link_update",
                target=f"{topology_id}:{link_id}",
                outcome="ok",
                details={"kind": updated.kind, "version": new_version},
            )
            envelope = await self._bus.stage_in_tx(
                session,
                event_type="topology.link_updated",
                payload={"link": updated.model_dump(mode="json")},
                source="network.topology",
                mode=Mode.REAL,
                severity=EventSeverity.INFO,
                subject=SubjectRef(link_id=updated.id),
                topology_id=topology_id,
                topology_version=new_version,
            )
        self._bus.fanout(envelope)
        return updated, new_version, envelope.seq

    async def delete_link(
        self,
        topology_id: str,
        link_id: str,
        *,
        expected_version: int,
        actor: str,
    ) -> tuple[int, int]:
        async with self._db.write_session() as session:
            topo_rec = await TopologyRepository.get_record(session, topology_id)
            if topo_rec is None:
                raise NotFoundError("topology", topology_id)
            _assert_version_matches(topo_rec, expected_version)

            link_row = await TopologyRepository.get_link(session, topology_id, link_id)
            if link_row is None:
                raise NotFoundError("link", link_id)
            await TopologyRepository.delete_link(session, link_row)
            new_version = await TopologyRepository.bump_version(topo_rec)

            await AuditRepository.record(
                session,
                actor=actor,
                action="topology.link_delete",
                target=f"{topology_id}:{link_id}",
                outcome="ok",
                details={"version": new_version},
            )
            envelope = await self._bus.stage_in_tx(
                session,
                event_type="topology.link_deleted",
                payload={"link_id": link_id},
                source="network.topology",
                mode=Mode.REAL,
                severity=EventSeverity.INFO,
                subject=SubjectRef(link_id=link_id),
                topology_id=topology_id,
                topology_version=new_version,
            )
        self._bus.fanout(envelope)
        return new_version, envelope.seq

    async def validate_topology(
        self,
        topology_id: str,
        *,
        actor: str,
    ) -> tuple[TopologyValidationReport, int]:
        async with self._db.read_session() as session:
            topo = await TopologyRepository.get_full(session, topology_id)
            if topo is None:
                raise NotFoundError("topology", topology_id)

        capabilities = inspect_capabilities(self._settings)
        snap = self._sampler.snapshot_now()
        report = validate_topology(
            topo,
            profile=self._sampler.active_profile,
            capabilities=capabilities,
            host_lab_cidr=self._settings.lab_cidr,
            tor_process_limit_override=snap.admission.effective_tor_process_ceiling,
        )

        envelope = await self._bus.publish(
            event_type="topology.validated",
            payload={
                "valid": report.valid,
                "error_count": report.error_count,
                "warning_count": report.warning_count,
                "profile": report.profile.value,
                "actor": actor,
            },
            source="network.validation",
            mode=Mode.REAL,
            severity=EventSeverity.INFO if report.valid else EventSeverity.WARNING,
            topology_id=topo.id,
            topology_version=topo.version,
        )
        return report, envelope.seq

    async def save_revision(
        self,
        topology_id: str,
        *,
        expected_version: int | None,
        label: str | None,
        actor: str,
    ) -> tuple[dict[str, Any], int]:
        async with self._db.write_session() as session:
            topo_rec = await TopologyRepository.get_record(session, topology_id)
            if topo_rec is None:
                raise NotFoundError("topology", topology_id)
            if expected_version is not None:
                _assert_version_matches(topo_rec, expected_version)
            topo = await TopologyRepository.get_full(session, topology_id)
            assert topo is not None

            export_doc = build_export_document(topo)
            assert export_doc.document_sha256 is not None
            rev_rec = await TopologyRepository.create_revision(
                session,
                topology_id=topology_id,
                label=label.strip() if label else None,
                document=export_doc.model_dump(mode="json"),
                sha256=export_doc.document_sha256,
            )

            await AuditRepository.record(
                session,
                actor=actor,
                action="topology.save_revision",
                target=f"{topology_id}:rev-{rev_rec.revision}",
                outcome="ok",
                details={"revision": rev_rec.revision, "sha256": rev_rec.sha256},
            )
            envelope = await self._bus.stage_in_tx(
                session,
                event_type="topology.revision_saved",
                payload={
                    "revision": rev_rec.revision,
                    "label": rev_rec.label,
                    "sha256": rev_rec.sha256,
                },
                source="network.topology",
                mode=Mode.REAL,
                severity=EventSeverity.NOTICE,
                topology_id=topology_id,
                topology_version=topo.version,
            )
        self._bus.fanout(envelope)
        return (
            {
                "topology_id": topology_id,
                "revision": rev_rec.revision,
                "label": rev_rec.label,
                "sha256": rev_rec.sha256,
                "document": rev_rec.document,
                "created_at": rev_rec.created_at,
            },
            envelope.seq,
        )

    async def list_revisions(self, topology_id: str) -> tuple[list[dict[str, Any]], int]:
        async with self._db.read_session() as session:
            topo_rec = await TopologyRepository.get_record(session, topology_id)
            if topo_rec is None:
                raise NotFoundError("topology", topology_id)
            revs = await TopologyRepository.list_revisions(session, topology_id)
        as_of_seq = await self._bus.latest_seq()
        return (
            [
                {
                    "revision": r.revision,
                    "label": r.label,
                    "sha256": r.sha256,
                    "created_at": r.created_at,
                }
                for r in revs
            ],
            as_of_seq,
        )

    async def get_revision(self, topology_id: str, revision: int) -> tuple[dict[str, Any], int]:
        async with self._db.read_session() as session:
            rec = await TopologyRepository.get_revision(session, topology_id, revision)
            if rec is None:
                raise NotFoundError("topology_revision", f"{topology_id}@rev{revision}")
        as_of_seq = await self._bus.latest_seq()
        return (
            {
                "topology_id": rec.topology_id,
                "revision": rec.revision,
                "label": rec.label,
                "sha256": rec.sha256,
                "document": rec.document,
                "created_at": rec.created_at,
            },
            as_of_seq,
        )

    async def duplicate_topology(
        self,
        topology_id: str,
        *,
        new_name: str | None,
        actor: str,
    ) -> tuple[TopologyModel, int]:
        async with self._db.read_session() as session:
            source = await TopologyRepository.get_full(session, topology_id)
            if source is None:
                raise NotFoundError("topology", topology_id)

        target_name = new_name.strip() if new_name and new_name.strip() else f"{source.name} (copy)"
        return await self.create_topology(
            name=target_name,
            description=source.description,
            tor_backend=source.tor_backend,
            lab_cidr=source.lab_cidr,
            initial_nodes=[n.model_dump(mode="json") for n in source.nodes],
            initial_links=[item.model_dump(mode="json") for item in source.links],
            actor=actor,
        )

    async def export_topology(self, topology_id: str) -> TopologyExportDocument:
        async with self._db.read_session() as session:
            topo = await TopologyRepository.get_full(session, topology_id)
            if topo is None:
                raise NotFoundError("topology", topology_id)
        return build_export_document(topo)

    async def import_topology(
        self,
        *,
        content: str,
        fmt: Literal["json", "yaml"],
        name_override: str | None,
        actor: str,
    ) -> tuple[TopologyModel, str, int]:
        doc = parse_import_document(content, fmt)
        payload = doc.topology
        resolved_name = name_override.strip() if name_override and name_override.strip() else payload.name
        topo, seq = await self.create_topology(
            name=resolved_name,
            description=payload.description,
            tor_backend=payload.tor_backend,
            lab_cidr=payload.lab_cidr,
            initial_nodes=[n.model_dump(mode="json") for n in payload.nodes],
            initial_links=[item.model_dump(mode="json") for item in payload.links],
            actor=actor,
        )
        # Recompute canonical SHA-256 on the newly stored topology to guarantee losslessness
        stored_payload = TopologyDocumentPayload(
            name=topo.name,
            description=topo.description,
            tor_backend=topo.tor_backend,
            lab_cidr=topo.lab_cidr,
            nodes=topo.nodes,
            links=topo.links,
        )
        digest = compute_topology_sha256(stored_payload)
        return topo, digest, seq
