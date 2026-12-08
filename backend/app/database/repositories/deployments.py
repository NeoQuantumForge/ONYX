"""Relational repository for Phase 6+ deployments, live node runtime, circuits, and streams."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import (
    CircuitRecord,
    DeploymentRecord,
    NodeRuntimeRecord,
    StreamRecord,
)


class DeploymentRepository:
    """Data-access boundary for `deployments`, `node_runtime`, `circuits`, and `streams`."""

    @staticmethod
    async def create_deployment(
        session: AsyncSession,
        *,
        deployment_id: str,
        topology_id: str,
        revision: int,
        tor_backend: str,
        isolation_level: str,
        status: str,
        lab_cidr: str,
        runtime_path: str,
        metadata: dict[str, Any] | None = None,
    ) -> DeploymentRecord:
        now = datetime.now(UTC)
        rec = DeploymentRecord(
            id=deployment_id,
            topology_id=topology_id,
            revision=revision,
            tor_backend=tor_backend,
            isolation_level=isolation_level,
            status=status,
            lab_cidr=lab_cidr,
            runtime_path=runtime_path,
            consensus_ready=False,
            bootstrap_progress_pct=0,
            started_at=now,
            stopped_at=None,
            error=None,
            metadata_json=dict(metadata or {}),
        )
        session.add(rec)
        await session.flush()
        return rec

    @staticmethod
    async def get_deployment(session: AsyncSession, deployment_id: str) -> DeploymentRecord | None:
        return await session.get(DeploymentRecord, deployment_id)

    @staticmethod
    async def list_deployments(
        session: AsyncSession,
        *,
        limit: int = 50,
    ) -> list[DeploymentRecord]:
        rows = (
            await session.execute(
                select(DeploymentRecord).order_by(DeploymentRecord.started_at.desc()).limit(limit)
            )
        ).scalars().all()
        return list(rows)

    @staticmethod
    async def update_deployment(
        session: AsyncSession,
        deployment_id: str,
        *,
        status: str | None = None,
        consensus_ready: bool | None = None,
        bootstrap_progress_pct: int | None = None,
        stopped_at: datetime | None = None,
        error: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> DeploymentRecord | None:
        rec = await session.get(DeploymentRecord, deployment_id)
        if rec is None:
            return None
        if status is not None:
            rec.status = status
        if consensus_ready is not None:
            rec.consensus_ready = consensus_ready
        if bootstrap_progress_pct is not None:
            rec.bootstrap_progress_pct = bootstrap_progress_pct
        if stopped_at is not None:
            rec.stopped_at = stopped_at
        if error is not None:
            rec.error = error
        if metadata is not None:
            merged = dict(rec.metadata_json or {})
            merged.update(metadata)
            rec.metadata_json = merged
        await session.flush()
        return rec

    @staticmethod
    async def mark_interrupted_on_boot(session: AsyncSession) -> int:
        active_states = ("deploying", "bootstrapping", "running", "degraded", "stopping")
        now = datetime.now(UTC)
        rows = (
            await session.execute(
                select(DeploymentRecord).where(DeploymentRecord.status.in_(active_states))
            )
        ).scalars().all()
        for row in rows:
            row.status = "failed"
            row.stopped_at = now
            row.error = "Interrupted by backend restart"
            await session.execute(
                update(NodeRuntimeRecord)
                .where(NodeRuntimeRecord.deployment_id == row.id)
                .values(status="stopped", pid=None, updated_at=now)
            )
        await session.flush()
        return len(rows)

    @staticmethod
    async def upsert_node_runtime(
        session: AsyncSession,
        *,
        deployment_id: str,
        node_id: str,
        node_name: str,
        kind: str,
        execution: str,
        status: str,
        netns: str | None = None,
        addresses: list[str] | None = None,
        pid: int | None = None,
        or_port: int | None = None,
        dir_port: int | None = None,
        socks_port: int | None = None,
        pt_port: int | None = None,
        control_socket: str | None = None,
        tor_fingerprint: str | None = None,
        tor_flags: list[str] | None = None,
        bootstrap_pct: int | None = None,
        onion_address: str | None = None,
        bridge_line: str | None = None,
        simulated_compromise: bool | None = None,
        last_heartbeat: datetime | None = None,
    ) -> NodeRuntimeRecord:
        now = datetime.now(UTC)
        rec = await session.get(NodeRuntimeRecord, (deployment_id, node_id))
        if rec is None:
            rec = NodeRuntimeRecord(
                deployment_id=deployment_id,
                node_id=node_id,
                node_name=node_name,
                kind=kind,
                execution=execution,
                status=status,
                netns=netns,
                addresses=list(addresses or []),
                pid=pid,
                or_port=or_port,
                dir_port=dir_port,
                socks_port=socks_port,
                pt_port=pt_port,
                control_socket=control_socket,
                tor_fingerprint=tor_fingerprint,
                tor_flags=list(tor_flags or []),
                bootstrap_pct=bootstrap_pct if bootstrap_pct is not None else 0,
                onion_address=onion_address,
                bridge_line=bridge_line,
                simulated_compromise=(
                    bool(simulated_compromise) if simulated_compromise is not None else False
                ),
                last_heartbeat=last_heartbeat,
                updated_at=now,
            )
            session.add(rec)
        else:
            rec.node_name = node_name
            rec.kind = kind
            rec.execution = execution
            rec.status = status
            if netns is not None:
                rec.netns = netns
            if addresses is not None:
                rec.addresses = list(addresses)
            rec.pid = pid
            if or_port is not None:
                rec.or_port = or_port
            if dir_port is not None:
                rec.dir_port = dir_port
            if socks_port is not None:
                rec.socks_port = socks_port
            if pt_port is not None:
                rec.pt_port = pt_port
            if control_socket is not None:
                rec.control_socket = control_socket
            if tor_fingerprint is not None:
                rec.tor_fingerprint = tor_fingerprint
            if tor_flags is not None:
                rec.tor_flags = list(tor_flags)
            if bootstrap_pct is not None:
                rec.bootstrap_pct = bootstrap_pct
            if onion_address is not None:
                rec.onion_address = onion_address
            if bridge_line is not None:
                rec.bridge_line = bridge_line
            if simulated_compromise is not None:
                rec.simulated_compromise = simulated_compromise
            if last_heartbeat is not None:
                rec.last_heartbeat = last_heartbeat
            rec.updated_at = now
        await session.flush()
        return rec

    @staticmethod
    async def list_node_runtimes(
        session: AsyncSession,
        deployment_id: str,
    ) -> list[NodeRuntimeRecord]:
        rows = (
            await session.execute(
                select(NodeRuntimeRecord)
                .where(NodeRuntimeRecord.deployment_id == deployment_id)
                .order_by(NodeRuntimeRecord.node_name.asc())
            )
        ).scalars().all()
        return list(rows)

    @staticmethod
    async def upsert_circuit(
        session: AsyncSession,
        *,
        circuit_id: str,
        deployment_id: str,
        controller_node_id: str,
        tor_circ_id: str,
        purpose: str | None,
        hs_state: str | None,
        rend_query: str | None,
        status: str,
        path: list[dict[str, Any]],
        build_flags: list[str],
        path_selection: str,
        build_time_ms: float | None,
        bytes_read: int,
        bytes_written: int,
        status_history: list[dict[str, Any]],
        created_at: datetime,
        built_at: datetime | None,
        closed_at: datetime | None,
        reason: str | None,
        remote_reason: str | None,
    ) -> CircuitRecord:
        rec = await session.get(CircuitRecord, circuit_id)
        if rec is None:
            rec = CircuitRecord(
                id=circuit_id,
                deployment_id=deployment_id,
                controller_node_id=controller_node_id,
                tor_circ_id=tor_circ_id,
                purpose=purpose,
                hs_state=hs_state,
                rend_query=rend_query,
                status=status,
                path=path,
                build_flags=build_flags,
                path_selection=path_selection,
                build_time_ms=build_time_ms,
                bytes_read=bytes_read,
                bytes_written=bytes_written,
                status_history=status_history,
                created_at=created_at,
                built_at=built_at,
                closed_at=closed_at,
                reason=reason,
                remote_reason=remote_reason,
            )
            session.add(rec)
        else:
            rec.purpose = purpose
            rec.hs_state = hs_state
            rec.rend_query = rend_query
            rec.status = status
            rec.path = path
            rec.build_flags = build_flags
            rec.path_selection = path_selection
            rec.build_time_ms = build_time_ms
            rec.bytes_read = bytes_read
            rec.bytes_written = bytes_written
            rec.status_history = status_history
            rec.built_at = built_at
            rec.closed_at = closed_at
            rec.reason = reason
            rec.remote_reason = remote_reason
        await session.flush()
        return rec

    @staticmethod
    async def list_circuits(
        session: AsyncSession,
        *,
        deployment_id: str | None = None,
        status: str | None = None,
        controller_node_id: str | None = None,
        purpose: str | None = None,
        limit: int = 500,
    ) -> list[CircuitRecord]:
        stmt = select(CircuitRecord)
        if deployment_id:
            stmt = stmt.where(CircuitRecord.deployment_id == deployment_id)
        if status:
            stmt = stmt.where(CircuitRecord.status == status)
        if controller_node_id:
            stmt = stmt.where(CircuitRecord.controller_node_id == controller_node_id)
        if purpose:
            stmt = stmt.where(CircuitRecord.purpose == purpose)
        stmt = stmt.order_by(CircuitRecord.created_at.desc()).limit(limit)
        return list((await session.execute(stmt)).scalars().all())

    @staticmethod
    async def get_circuit(session: AsyncSession, circuit_id: str) -> CircuitRecord | None:
        return await session.get(CircuitRecord, circuit_id)

    @staticmethod
    async def upsert_stream(
        session: AsyncSession,
        *,
        stream_id: str,
        deployment_id: str,
        controller_node_id: str,
        circuit_id: str | None,
        tor_circ_id: str | None,
        tor_stream_id: str,
        target: str,
        purpose: str | None,
        status: str,
        reason: str | None,
        created_at: datetime,
        updated_at: datetime,
        closed_at: datetime | None,
    ) -> StreamRecord:
        rec = await session.get(StreamRecord, stream_id)
        if rec is None:
            rec = StreamRecord(
                id=stream_id,
                deployment_id=deployment_id,
                controller_node_id=controller_node_id,
                circuit_id=circuit_id,
                tor_circ_id=tor_circ_id,
                tor_stream_id=tor_stream_id,
                target=target,
                purpose=purpose,
                status=status,
                reason=reason,
                created_at=created_at,
                updated_at=updated_at,
                closed_at=closed_at,
            )
            session.add(rec)
        else:
            rec.circuit_id = circuit_id
            rec.tor_circ_id = tor_circ_id
            rec.target = target
            rec.purpose = purpose
            rec.status = status
            rec.reason = reason
            rec.updated_at = updated_at
            rec.closed_at = closed_at
        await session.flush()
        return rec

    @staticmethod
    async def list_streams(
        session: AsyncSession,
        *,
        deployment_id: str | None = None,
        circuit_id: str | None = None,
        status: str | None = None,
        limit: int = 500,
    ) -> list[StreamRecord]:
        stmt = select(StreamRecord)
        if deployment_id:
            stmt = stmt.where(StreamRecord.deployment_id == deployment_id)
        if circuit_id:
            stmt = stmt.where(StreamRecord.circuit_id == circuit_id)
        if status:
            stmt = stmt.where(StreamRecord.status == status)
        stmt = stmt.order_by(StreamRecord.created_at.desc()).limit(limit)
        return list((await session.execute(stmt)).scalars().all())
