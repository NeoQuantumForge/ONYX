"""Relational repository for versioned topologies, nodes, links, and immutable revisions."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import (
    LinkRecord,
    NodeRecord,
    TopologyRecord,
    TopologyRevisionRecord,
)
from app.network.links import LinkConditions, LinkModel
from app.network.nodes import NodeLayout, NodeModel
from app.network.topology import TopologyModel
from app.protocols.registry import Execution, NodeKind


def _node_record_to_model(row: NodeRecord) -> NodeModel:
    return NodeModel(
        id=row.id,
        name=row.name,
        kind=NodeKind(row.kind),
        execution=Execution(row.execution),
        config=dict(row.config),
        layout=NodeLayout.model_validate(row.layout),
        tags=list(row.tags),
        adversary_profile_id=row.adversary_profile_id,
    )


def _link_record_to_model(row: LinkRecord) -> LinkModel:
    return LinkModel(
        id=row.id,
        a=row.a_node_id,
        b=row.b_node_id,
        kind=row.kind,  # type: ignore[arg-type]
        conditions=LinkConditions.model_validate(row.conditions),
    )


class TopologyRepository:
    """Data-access boundary for `topologies`, `nodes`, `links`, and `topology_revisions`."""

    @staticmethod
    async def list_summaries(session: AsyncSession) -> list[dict[str, Any]]:
        rows = (
            await session.execute(select(TopologyRecord).order_by(TopologyRecord.updated_at.desc()))
        ).scalars().all()
        if not rows:
            return []

        node_counts = dict(
            (
                await session.execute(
                    select(NodeRecord.topology_id, func.count(NodeRecord.id)).group_by(
                        NodeRecord.topology_id
                    )
                )
            ).all()
        )
        link_counts = dict(
            (
                await session.execute(
                    select(LinkRecord.topology_id, func.count(LinkRecord.id)).group_by(
                        LinkRecord.topology_id
                    )
                )
            ).all()
        )
        latest_revs = dict(
            (
                await session.execute(
                    select(
                        TopologyRevisionRecord.topology_id,
                        func.max(TopologyRevisionRecord.revision),
                    ).group_by(TopologyRevisionRecord.topology_id)
                )
            ).all()
        )

        return [
            {
                "id": row.id,
                "name": row.name,
                "description": row.description,
                "version": row.version,
                "tor_backend": row.tor_backend,
                "lab_cidr": row.lab_cidr,
                "node_count": int(node_counts.get(row.id, 0)),
                "link_count": int(link_counts.get(row.id, 0)),
                "latest_revision": int(latest_revs[row.id]) if row.id in latest_revs else None,
                "created_at": row.created_at,
                "updated_at": row.updated_at,
            }
            for row in rows
        ]

    @staticmethod
    async def get_record(session: AsyncSession, topology_id: str) -> TopologyRecord | None:
        return await session.get(TopologyRecord, topology_id)

    @staticmethod
    async def get_full(session: AsyncSession, topology_id: str) -> TopologyModel | None:
        topo = await session.get(TopologyRecord, topology_id)
        if topo is None:
            return None
        node_rows = (
            await session.execute(
                select(NodeRecord)
                .where(NodeRecord.topology_id == topology_id)
                .order_by(NodeRecord.created_at.asc(), NodeRecord.id.asc())
            )
        ).scalars().all()
        link_rows = (
            await session.execute(
                select(LinkRecord)
                .where(LinkRecord.topology_id == topology_id)
                .order_by(LinkRecord.created_at.asc(), LinkRecord.id.asc())
            )
        ).scalars().all()
        return TopologyModel(
            id=topo.id,
            name=topo.name,
            description=topo.description,
            version=topo.version,
            tor_backend=topo.tor_backend,  # type: ignore[arg-type]
            lab_cidr=topo.lab_cidr,
            nodes=[_node_record_to_model(n) for n in node_rows],
            links=[_link_record_to_model(item) for item in link_rows],
            created_at=topo.created_at,
            updated_at=topo.updated_at,
        )

    @staticmethod
    async def create_topology(
        session: AsyncSession,
        *,
        topology_id: str,
        name: str,
        description: str,
        tor_backend: str,
        lab_cidr: str,
        nodes: list[NodeModel],
        links: list[LinkModel],
    ) -> TopologyModel:
        now = datetime.now(UTC)
        topo = TopologyRecord(
            id=topology_id,
            name=name,
            description=description,
            version=1,
            tor_backend=tor_backend,
            lab_cidr=lab_cidr,
            created_at=now,
            updated_at=now,
        )
        session.add(topo)
        await session.flush()

        for node in nodes:
            session.add(
                NodeRecord(
                    id=node.id,
                    topology_id=topology_id,
                    name=node.name,
                    kind=node.kind.value,
                    execution=node.execution.value,
                    config=node.config,
                    layout=node.layout.model_dump(mode="json"),
                    tags=list(node.tags),
                    adversary_profile_id=node.adversary_profile_id,
                    created_at=now,
                    updated_at=now,
                )
            )
        await session.flush()

        for link in links:
            session.add(
                LinkRecord(
                    id=link.id,
                    topology_id=topology_id,
                    a_node_id=link.a,
                    b_node_id=link.b,
                    kind=link.kind,
                    conditions=link.conditions.model_dump(mode="json"),
                    created_at=now,
                    updated_at=now,
                )
            )
        await session.flush()

        return TopologyModel(
            id=topology_id,
            name=name,
            description=description,
            version=1,
            tor_backend=tor_backend,  # type: ignore[arg-type]
            lab_cidr=lab_cidr,
            nodes=nodes,
            links=links,
            created_at=now,
            updated_at=now,
        )

    @staticmethod
    async def bump_version(topo: TopologyRecord) -> int:
        topo.version += 1
        topo.updated_at = datetime.now(UTC)
        return topo.version

    @staticmethod
    async def delete_topology(session: AsyncSession, topo: TopologyRecord) -> None:
        await session.delete(topo)
        await session.flush()

    @staticmethod
    async def get_node(session: AsyncSession, topology_id: str, node_id: str) -> NodeRecord | None:
        row = await session.get(NodeRecord, node_id)
        if row is None or row.topology_id != topology_id:
            return None
        return row

    @staticmethod
    async def add_node(session: AsyncSession, topology_id: str, node: NodeModel) -> NodeModel:
        now = datetime.now(UTC)
        row = NodeRecord(
            id=node.id,
            topology_id=topology_id,
            name=node.name,
            kind=node.kind.value,
            execution=node.execution.value,
            config=node.config,
            layout=node.layout.model_dump(mode="json"),
            tags=list(node.tags),
            adversary_profile_id=node.adversary_profile_id,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
        await session.flush()
        return _node_record_to_model(row)

    @staticmethod
    async def delete_node_and_links(
        session: AsyncSession,
        topology_id: str,
        node_row: NodeRecord,
    ) -> list[str]:
        incident_links = (
            await session.execute(
                select(LinkRecord.id).where(
                    LinkRecord.topology_id == topology_id,
                    (LinkRecord.a_node_id == node_row.id) | (LinkRecord.b_node_id == node_row.id),
                )
            )
        ).scalars().all()
        deleted_link_ids = list(incident_links)
        if deleted_link_ids:
            await session.execute(delete(LinkRecord).where(LinkRecord.id.in_(deleted_link_ids)))
        await session.delete(node_row)
        await session.flush()
        return deleted_link_ids

    @staticmethod
    async def get_link(session: AsyncSession, topology_id: str, link_id: str) -> LinkRecord | None:
        row = await session.get(LinkRecord, link_id)
        if row is None or row.topology_id != topology_id:
            return None
        return row

    @staticmethod
    async def add_link(session: AsyncSession, topology_id: str, link: LinkModel) -> LinkModel:
        now = datetime.now(UTC)
        row = LinkRecord(
            id=link.id,
            topology_id=topology_id,
            a_node_id=link.a,
            b_node_id=link.b,
            kind=link.kind,
            conditions=link.conditions.model_dump(mode="json"),
            created_at=now,
            updated_at=now,
        )
        session.add(row)
        await session.flush()
        return _link_record_to_model(row)

    @staticmethod
    async def delete_link(session: AsyncSession, link_row: LinkRecord) -> None:
        await session.delete(link_row)
        await session.flush()

    @staticmethod
    async def list_revisions(session: AsyncSession, topology_id: str) -> list[TopologyRevisionRecord]:
        return list(
            (
                await session.execute(
                    select(TopologyRevisionRecord)
                    .where(TopologyRevisionRecord.topology_id == topology_id)
                    .order_by(TopologyRevisionRecord.revision.desc())
                )
            )
            .scalars()
            .all()
        )

    @staticmethod
    async def get_revision(
        session: AsyncSession, topology_id: str, revision: int
    ) -> TopologyRevisionRecord | None:
        return await session.get(TopologyRevisionRecord, (topology_id, revision))

    @staticmethod
    async def create_revision(
        session: AsyncSession,
        *,
        topology_id: str,
        label: str | None,
        document: dict[str, Any],
        sha256: str,
    ) -> TopologyRevisionRecord:
        max_rev = (
            await session.execute(
                select(func.max(TopologyRevisionRecord.revision)).where(
                    TopologyRevisionRecord.topology_id == topology_id
                )
            )
        ).scalar_one_or_none()
        next_rev = int(max_rev or 0) + 1
        rec = TopologyRevisionRecord(
            topology_id=topology_id,
            revision=next_rev,
            label=label,
            document=document,
            sha256=sha256,
            created_at=datetime.now(UTC),
        )
        session.add(rec)
        await session.flush()
        return rec
