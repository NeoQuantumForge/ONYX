"""Kernel network-condition emulation, partition, and failure-injection service (NETWORK_MODEL.md §4)."""

from __future__ import annotations

import math
import time
from datetime import UTC, datetime
from typing import Any, Literal

from app.core.errors import CapabilityUnavailableError, NotFoundError, OnyxError
from app.core.event_types import EventSeverity, SubjectRef
from app.core.events import EventBus, MetricPointSeries, generate_prefixed_id
from app.core.provenance import REAL_INFRA_WRITER, Mode
from app.database.engine import DatabaseManager
from app.database.repositories.deployments import DeploymentRepository
from app.database.repositories.measurements import MeasurementRepository
from app.database.repositories.system import AuditRepository
from app.infrastructure.labd_client import LabdClient
from app.infrastructure.tor.manager import LiveDeploymentState, TorDeploymentManager
from app.network.links import LinkConditions
from labd.schemas import NetemSpec


def split_symmetric_conditions(conditions: LinkConditions) -> tuple[NetemSpec | None, NetemSpec | None]:
    """Compute per-direction NetemSpec so RTT delay and round-trip loss match requested totals.

    - `a_to_b`: full conditions on A->B egress only.
    - `b_to_a`: full conditions on B->A egress only.
    - `both`: half delay/jitter per direction (sum = delay_ms RTT), per-direction loss
      `1 - sqrt(1 - p)` (combined round-trip loss = loss_pct), full rate_kbit on both directions.
    """
    if not conditions.has_active_conditions():
        return None, None

    def _make_spec(
        *,
        delay_ms: float,
        jitter_ms: float,
        loss_pct: float,
        duplicate_pct: float,
        reorder_pct: float,
        corrupt_pct: float,
    ) -> NetemSpec:
        return NetemSpec(
            delay_ms=round(delay_ms, 3),
            jitter_ms=round(jitter_ms, 3),
            jitter_distribution=conditions.jitter_distribution,
            loss_pct=round(loss_pct, 3),
            loss_correlation_pct=round(conditions.loss_correlation_pct, 3),
            duplicate_pct=round(duplicate_pct, 3),
            reorder_pct=round(reorder_pct, 3),
            corrupt_pct=round(corrupt_pct, 3),
            rate_kbit=conditions.rate_kbit,
        )

    if conditions.direction == "a_to_b":
        spec = _make_spec(
            delay_ms=conditions.delay_ms,
            jitter_ms=conditions.jitter_ms,
            loss_pct=conditions.loss_pct,
            duplicate_pct=conditions.duplicate_pct,
            reorder_pct=conditions.reorder_pct,
            corrupt_pct=conditions.corrupt_pct,
        )
        return spec, None

    if conditions.direction == "b_to_a":
        spec = _make_spec(
            delay_ms=conditions.delay_ms,
            jitter_ms=conditions.jitter_ms,
            loss_pct=conditions.loss_pct,
            duplicate_pct=conditions.duplicate_pct,
            reorder_pct=conditions.reorder_pct,
            corrupt_pct=conditions.corrupt_pct,
        )
        return None, spec

    # Symmetric `both`: round-trip delay = d/2 + d/2 = d; round-trip loss = 1 - (1 - p_dir)^2 = p
    p = max(0.0, min(1.0, conditions.loss_pct / 100.0))
    per_dir_loss = (1.0 - math.sqrt(1.0 - p)) * 100.0 if p < 1.0 else 100.0
    per_dir_delay = conditions.delay_ms / 2.0
    per_dir_jitter = conditions.jitter_ms / math.sqrt(2.0) if conditions.jitter_ms > 0.0 else 0.0
    spec_each = _make_spec(
        delay_ms=per_dir_delay,
        jitter_ms=per_dir_jitter,
        loss_pct=per_dir_loss,
        duplicate_pct=conditions.duplicate_pct / 2.0,
        reorder_pct=conditions.reorder_pct / 2.0,
        corrupt_pct=conditions.corrupt_pct / 2.0,
    )
    return spec_each, spec_each


class EmulationService:
    """Applies, reads back, and clears tc/netem/tbf, nftables partitions, and node failures."""

    def __init__(
        self,
        *,
        db: DatabaseManager,
        bus: EventBus,
        tor_manager: TorDeploymentManager,
        labd_client: LabdClient,
    ) -> None:
        self.db = db
        self.bus = bus
        self.tor_manager = tor_manager
        self.labd_client = labd_client

    def _require_namespaced_state(self, deployment_id: str | None = None) -> LiveDeploymentState:
        state = self.tor_manager.get_active(deployment_id)
        if state is None:
            raise NotFoundError("active_deployment", deployment_id or "active")
        if state.tor_backend != "namespaced" or state.ns_plan is None:
            raise CapabilityUnavailableError(
                "traffic_emulation",
                "Active deployment uses the 'loopback' backend; "
                "kernel network emulation requires 'namespaced'.",
                "Deploy a namespaced topology (e.g. 'lab-min (namespaced)') with onyx-labd running.",
            )
        return state

    def has_active_conditions(self, deployment_id: str | None = None) -> bool:
        state = self.tor_manager.get_active(deployment_id)
        if state is None:
            return False
        return bool(state.active_conditions or state.active_partitions or state.failed_nodes)

    async def get_state(self, *, deployment_id: str | None = None) -> dict[str, Any]:
        state = self.tor_manager.get_active(deployment_id)
        seq = await self.bus.latest_seq()
        if state is None:
            return {
                "deployment_id": None,
                "tor_backend": None,
                "emulation_supported": False,
                "reason": "No active deployment.",
                "conditions": [],
                "partitions": [],
                "failed_nodes": [],
                "as_of_seq": seq,
            }
        supported = state.tor_backend == "namespaced" and state.ns_plan is not None
        return {
            "deployment_id": state.deployment_id,
            "tor_backend": state.tor_backend,
            "emulation_supported": supported,
            "reason": (
                "Namespaced deployment active with onyx-labd."
                if supported
                else "Loopback backend does not support tc/netem link conditions or nftables partitions."
            ),
            "conditions": list(state.active_conditions.values()),
            "partitions": list(state.active_partitions.values()),
            "failed_nodes": list(state.failed_nodes.values()),
            "as_of_seq": seq,
        }

    async def apply_link_conditions(
        self,
        link_id: str,
        conditions: LinkConditions,
        *,
        deployment_id: str | None = None,
        scope: Literal["link", "uplink"] = "link",
        actor: str = "operator",
    ) -> dict[str, Any]:
        state = self._require_namespaced_state(deployment_id)
        assert state.ns_plan is not None

        link = next((lnk for lnk in state.topology.links if lnk.id == link_id), None)
        if link is None:
            raise NotFoundError("link", link_id)
        if link.kind == "logical":
            raise OnyxError(
                "LOGICAL_LINK_NOT_DEPLOYED",
                f"Link '{link_id}' is logical-only and cannot receive kernel tc conditions.",
                http_status=422,
            )

        np_a = state.ns_plan.nodes.get(link.a)
        np_b = state.ns_plan.nodes.get(link.b)
        if np_a is None or np_b is None:
            raise OnyxError(
                "LINK_ENDPOINTS_NOT_DEPLOYED",
                f"Link '{link_id}' endpoints are not deployed in network namespaces.",
                http_status=422,
            )

        if conditions.reorder_pct > 0.0 and conditions.delay_ms <= 0.0:
            raise OnyxError(
                "LINK_REORDER_REQUIRES_DELAY",
                "reorder_pct > 0 requires delay_ms > 0 in Linux netem.",
                http_status=422,
            )
        if conditions.jitter_ms > 0.0 and conditions.delay_ms <= 0.0:
            raise OnyxError(
                "LINK_JITTER_REQUIRES_DELAY",
                "jitter_ms > 0 requires delay_ms > 0 in Linux netem.",
                http_status=422,
            )

        spec_ab, spec_ba = split_symmetric_conditions(conditions)
        readback: dict[str, Any] = {}

        if spec_ab is not None:
            if scope == "link":
                spec_ab = spec_ab.model_copy(update={"peer_ip": np_b.ipv4_address})
            readback["a_to_b"] = await self.labd_client.tc_apply(np_a.ns_name, np_a.veth_node, spec_ab)
        else:
            readback["a_to_b"] = await self.labd_client.tc_clear(np_a.ns_name, np_a.veth_node)

        if spec_ba is not None:
            if scope == "link":
                spec_ba = spec_ba.model_copy(update={"peer_ip": np_a.ipv4_address})
            readback["b_to_a"] = await self.labd_client.tc_apply(np_b.ns_name, np_b.veth_node, spec_ba)
        else:
            readback["b_to_a"] = await self.labd_client.tc_clear(np_b.ns_name, np_b.veth_node)

        record = {
            "deployment_id": state.deployment_id,
            "link_id": link_id,
            "node_a": link.a,
            "node_b": link.b,
            "node_a_name": np_a.node_name,
            "node_b_name": np_b.node_name,
            "scope": scope,
            "conditions": conditions.model_dump(mode="json"),
            "per_direction": {
                "a_to_b": spec_ab.model_dump(mode="json") if spec_ab else None,
                "b_to_a": spec_ba.model_dump(mode="json") if spec_ba else None,
            },
            "readback": readback,
            "applied_at": datetime.now(UTC).isoformat(),
            "mode": "real",
            "conditions_emulated": True,
        }
        state.active_conditions[link_id] = record

        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="emulation.apply_conditions",
                target=f"{state.deployment_id}:{link_id}",
                outcome="ok",
                details={"conditions": record["conditions"], "scope": scope},
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="emulation.conditions_applied",
                payload=record,
                source="labd.tc:apply",
                mode=Mode.REAL,
                severity=EventSeverity.NOTICE,
                topology_id=state.topology.id,
                topology_version=state.revision,
                subject=SubjectRef(deployment_id=state.deployment_id, link_id=link_id),
            )
        self.bus.fanout(env)
        return {**record, "as_of_seq": env.seq}

    async def clear_link_conditions(
        self,
        link_id: str,
        *,
        deployment_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        state = self._require_namespaced_state(deployment_id)
        assert state.ns_plan is not None

        link = next((lnk for lnk in state.topology.links if lnk.id == link_id), None)
        if link is None:
            raise NotFoundError("link", link_id)
        np_a = state.ns_plan.nodes.get(link.a)
        np_b = state.ns_plan.nodes.get(link.b)
        if np_a is None or np_b is None:
            raise NotFoundError("link_endpoints", link_id)

        rb_a = await self.labd_client.tc_clear(np_a.ns_name, np_a.veth_node)
        rb_b = await self.labd_client.tc_clear(np_b.ns_name, np_b.veth_node)
        state.active_conditions.pop(link_id, None)

        payload = {
            "deployment_id": state.deployment_id,
            "link_id": link_id,
            "node_a": link.a,
            "node_b": link.b,
            "cleared": True,
            "readback": {"a_to_b": rb_a, "b_to_a": rb_b},
        }
        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="emulation.clear_conditions",
                target=f"{state.deployment_id}:{link_id}",
                outcome="ok",
                details={},
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="emulation.conditions_cleared",
                payload=payload,
                source="labd.tc:clear",
                mode=Mode.REAL,
                severity=EventSeverity.NOTICE,
                topology_id=state.topology.id,
                topology_version=state.revision,
                subject=SubjectRef(deployment_id=state.deployment_id, link_id=link_id),
            )
        self.bus.fanout(env)
        return {**payload, "as_of_seq": env.seq}

    async def create_partition(
        self,
        *,
        set_a: list[str],
        set_b: list[str],
        deployment_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        state = self._require_namespaced_state(deployment_id)
        assert state.ns_plan is not None

        if not set_a or not set_b:
            raise OnyxError(
                "INVALID_PARTITION",
                "Both set_a and set_b must contain at least one node ID.",
                http_status=422,
            )
        if set(set_a) & set(set_b):
            raise OnyxError(
                "INVALID_PARTITION",
                "set_a and set_b must be disjoint node sets.",
                http_status=422,
            )

        ips_a: list[str] = []
        ips_b: list[str] = []
        for nid in set_a:
            np = state.ns_plan.nodes.get(nid)
            if np is None:
                raise NotFoundError("deployed_node", nid)
            ips_a.append(np.ipv4_address)
        for nid in set_b:
            np = state.ns_plan.nodes.get(nid)
            if np is None:
                raise NotFoundError("deployed_node", nid)
            ips_b.append(np.ipv4_address)

        partition_id = generate_prefixed_id("part")
        fw_res = await self.labd_client.fw_partition(
            state.deployment_id,
            state.ns_plan.core_ns,
            partition_id,
            ips_a,
            ips_b,
        )

        # Identify topology link IDs spanning set_a <-> set_b for Architect & Globe severed-arc visuals
        affected_links = [
            lnk.id
            for lnk in state.topology.links
            if (lnk.a in set_a and lnk.b in set_b) or (lnk.a in set_b and lnk.b in set_a)
        ]
        record = {
            "partition_id": partition_id,
            "deployment_id": state.deployment_id,
            "set_a": list(set_a),
            "set_b": list(set_b),
            "ips_a": ips_a,
            "ips_b": ips_b,
            "link_ids": affected_links,
            "rules_added": int(fw_res.get("rules_added", 0)),
            "applied_at": datetime.now(UTC).isoformat(),
            "mode": "real",
        }
        state.active_partitions[partition_id] = record

        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="emulation.create_partition",
                target=f"{state.deployment_id}:{partition_id}",
                outcome="ok",
                details={"set_a": set_a, "set_b": set_b, "rules_added": record["rules_added"]},
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="emulation.partition_applied",
                payload=record,
                source="labd.fw:partition",
                mode=Mode.REAL,
                severity=EventSeverity.WARNING,
                topology_id=state.topology.id,
                topology_version=state.revision,
                subject=SubjectRef(deployment_id=state.deployment_id),
            )
        self.bus.fanout(env)
        return {**record, "as_of_seq": env.seq}

    async def heal_partition(
        self,
        partition_id: str,
        *,
        deployment_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        state = self._require_namespaced_state(deployment_id)
        assert state.ns_plan is not None
        if partition_id not in state.active_partitions:
            raise NotFoundError("partition", partition_id)

        fw_res = await self.labd_client.fw_heal_partition(state.ns_plan.core_ns, partition_id)
        prev = state.active_partitions.pop(partition_id)
        payload = {
            "partition_id": partition_id,
            "deployment_id": state.deployment_id,
            "rules_removed": int(fw_res.get("rules_removed", 0)),
            "healed": True,
            "link_ids": prev.get("link_ids", []),
        }
        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="emulation.heal_partition",
                target=f"{state.deployment_id}:{partition_id}",
                outcome="ok",
                details={"rules_removed": payload["rules_removed"]},
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="emulation.partition_healed",
                payload=payload,
                source="labd.fw:heal",
                mode=Mode.REAL,
                severity=EventSeverity.NOTICE,
                topology_id=state.topology.id,
                topology_version=state.revision,
                subject=SubjectRef(deployment_id=state.deployment_id),
            )
        self.bus.fanout(env)
        return {**payload, "as_of_seq": env.seq}

    async def fail_node(
        self,
        node_id: str,
        *,
        method: Literal["link_down", "sigkill", "sigterm"] = "link_down",
        deployment_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        state = self.tor_manager.get_active(deployment_id)
        if state is None:
            raise NotFoundError("active_deployment", deployment_id or "active")

        node = next((n for n in state.topology.nodes if n.id == node_id), None)
        if node is None:
            raise NotFoundError("node", node_id)

        if method == "link_down":
            if state.tor_backend != "namespaced" or state.ns_plan is None:
                raise CapabilityUnavailableError(
                    "traffic_emulation",
                    "link_down failure injection requires the namespaced backend; "
                    "use sigkill/sigterm on loopback.",
                    "Deploy a namespaced topology with onyx-labd or pass method='sigkill'.",
                )
            np = state.ns_plan.nodes.get(node_id)
            if np is None:
                raise NotFoundError("deployed_node", node_id)
            await self.labd_client.link_set_state(np.ns_name, np.veth_node, "down")
        else:
            sig_name = "SIGKILL" if method == "sigkill" else "SIGTERM"
            if state.tor_backend == "namespaced":
                proc_id = state.node_proc_ids.get(node_id)
                if not proc_id:
                    raise NotFoundError("managed_process", node_id)
                await self.labd_client.proc_signal(proc_id, sig_name)
                state.node_alive[node_id] = False
            else:
                await state.supervisor.stop_node(node_id, grace_s=1.0 if method == "sigkill" else 3.0)

        failed_mono = time.monotonic()
        record = {
            "deployment_id": state.deployment_id,
            "node_id": node_id,
            "node_name": node.name,
            "method": method,
            "failed_at": datetime.now(UTC).isoformat(),
            "failed_mono": failed_mono,
        }
        state.failed_nodes[node_id] = record
        state.node_status[node_id] = "failed"

        async with self.db.write_session() as session:
            await DeploymentRepository.upsert_node_runtime(
                session,
                deployment_id=state.deployment_id,
                node_id=node_id,
                node_name=node.name,
                kind=node.kind.value,
                execution=node.execution.value,
                status="failed",
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="emulation.fail_node",
                target=f"{state.deployment_id}:{node_id}",
                outcome="ok",
                details={"method": method},
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="emulation.node_failure_injected",
                payload={
                    "deployment_id": state.deployment_id,
                    "node_id": node_id,
                    "node_name": node.name,
                    "method": method,
                },
                source="labd.fault:fail",
                mode=Mode.REAL,
                severity=EventSeverity.WARNING,
                topology_id=state.topology.id,
                topology_version=state.revision,
                subject=SubjectRef(deployment_id=state.deployment_id, node_id=node_id),
            )
        self.bus.fanout(env)
        return {
            "deployment_id": state.deployment_id,
            "node_id": node_id,
            "node_name": node.name,
            "method": method,
            "status": "failed",
            "as_of_seq": env.seq,
        }

    async def recover_node(
        self,
        node_id: str,
        *,
        deployment_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        state = self.tor_manager.get_active(deployment_id)
        if state is None:
            raise NotFoundError("active_deployment", deployment_id or "active")

        node = next((n for n in state.topology.nodes if n.id == node_id), None)
        if node is None:
            raise NotFoundError("node", node_id)

        prev_fail = state.failed_nodes.pop(node_id, None)
        method = str(prev_fail["method"]) if prev_fail else "link_down"
        failed_mono = float(prev_fail["failed_mono"]) if prev_fail else time.monotonic()

        if method == "link_down" and state.tor_backend == "namespaced" and state.ns_plan is not None:
            np = state.ns_plan.nodes.get(node_id)
            if np is not None:
                await self.labd_client.link_set_state(np.ns_name, np.veth_node, "up")
        elif node_id in state.plans:
            await self.tor_manager.restart_node(state.deployment_id, node_id, actor=actor)
        elif (
            state.tor_backend == "namespaced"
            and state.ns_plan is not None
            and node_id in state.server_ports
        ):
            np = state.ns_plan.nodes[node_id]
            proc_id = state.node_proc_ids.get(node_id, f"{state.deployment_id}:{node_id}")
            await self.labd_client.proc_stop(proc_id, timeout_s=3.0)
            spawned = await self.labd_client.proc_spawn(
                {
                    "deployment_id": state.deployment_id,
                    "proc_id": proc_id,
                    "kind": "onyx-httpd",
                    "ns": np.ns_name,
                    "listen_host": np.ipv4_address,
                    "http_port": state.server_ports[node_id],
                    "tcp_echo_port": state.server_tcp_echo_ports.get(node_id, 8081),
                    "udp_echo_port": state.server_udp_echo_ports.get(node_id, 8082),
                    "log_rel_path": f"t/{state.ns_plan.dep_tag}/logs/{node.name}.log",
                }
            )
            state.node_pids[node_id] = int(spawned["pid"])
            state.node_alive[node_id] = True

        recovery_ms = round(max(0.0, (time.monotonic() - failed_mono) * 1000.0), 2)
        state.node_status[node_id] = "running"
        now = datetime.now(UTC)

        async with self.db.write_session() as session:
            await DeploymentRepository.upsert_node_runtime(
                session,
                deployment_id=state.deployment_id,
                node_id=node_id,
                node_name=node.name,
                kind=node.kind.value,
                execution=node.execution.value,
                status="running",
            )
            await MeasurementRepository.record(
                session,
                writer=REAL_INFRA_WRITER,
                metric="recovery_ms",
                value=recovery_ms,
                unit="ms",
                mode=Mode.REAL,
                source="labd.fault:recover",
                method=f"recover:{method}",
                conditions_emulated=bool(state.active_conditions or state.active_partitions),
                deployment_id=state.deployment_id,
                subject={"node_id": node_id, "deployment_id": state.deployment_id},
                ts=now,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="emulation.recover_node",
                target=f"{state.deployment_id}:{node_id}",
                outcome="ok",
                details={"method": method, "recovery_ms": recovery_ms},
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="emulation.node_recovered",
                payload={
                    "deployment_id": state.deployment_id,
                    "node_id": node_id,
                    "node_name": node.name,
                    "method": method,
                    "recovery_ms": recovery_ms,
                },
                source="labd.fault:recover",
                mode=Mode.REAL,
                severity=EventSeverity.NOTICE,
                topology_id=state.topology.id,
                topology_version=state.revision,
                subject=SubjectRef(deployment_id=state.deployment_id, node_id=node_id),
            )
        self.bus.fanout(env)
        self.bus.broadcast_metrics(
            [
                MetricPointSeries(
                    metric="recovery_ms",
                    subject={"node_id": node_id, "deployment_id": state.deployment_id},
                    points=[(now.isoformat(), recovery_ms)],
                    unit="ms",
                    mode=Mode.REAL.value,
                )
            ]
        )
        return {
            "deployment_id": state.deployment_id,
            "node_id": node_id,
            "node_name": node.name,
            "status": "running",
            "recovery_ms": recovery_ms,
            "as_of_seq": env.seq,
        }
