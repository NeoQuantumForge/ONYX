"""Phase 10 Defence Laboratory orchestration service (S24-S30).

Implements:
- S24 Compromised-node isolation (network nftables, process stop, authority consensus rejection)
- S25 Tor-native padding options (ConnectionPadding, ReducedConnectionPadding, CircuitPadding)
- S25 ONYX-implemented cover traffic (constant_rate / burst_masking with measured overhead)
- S26 Kernel uplink traffic shaping & timing jitter (tc tbf + netem)
- S23/Availability DoS defences (Tor DoS options, RelayBandwidthRate/Burst, HS Intro DoS & PoW)
- Protocol & configuration audit + live Tor GETCONF drift detection + transparent relay health
- S29 Phased Attack-versus-Defence comparison engine (R repetitions, bootstrap CIs, Cliff's delta,
  Cohen's d, Mann-Whitney U / Welch's t, pre-set threshold conclusions)
"""

from __future__ import annotations

import asyncio
import contextlib
import math
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.attacks.service import AttackService
from app.core.config import Settings
from app.core.errors import CapabilityUnavailableError, NotFoundError, OnyxError
from app.core.event_types import EventSeverity, SubjectRef
from app.core.events import EventBus, generate_prefixed_id
from app.core.logging import get_logger
from app.core.provenance import ANALYTICS_WRITER, REAL_INFRA_WRITER, Mode
from app.database.engine import DatabaseManager
from app.database.models import DefenceComparisonRecord, DefenceRecord
from app.database.repositories.defences import DefenceRepository
from app.database.repositories.deployments import DeploymentRepository
from app.database.repositories.measurements import MeasurementRepository
from app.database.repositories.system import AuditRepository
from app.defenses.audit import compute_relay_health_scores, run_deployment_config_audit
from app.defenses.catalogue import (
    COMPARISON_TEMPLATES,
    DEFENCE_CATALOGUE,
    ComparisonTemplateKind,
    DefenceKind,
    DefenceOrigin,
    IsolationMethod,
    limitations_for_defence,
)
from app.defenses.stats import (
    MIN_RECOMMENDED_REPETITIONS,
    compare_phase_samples,
    evaluate_hypothesis,
    summarize_series,
)
from app.infrastructure.capabilities import detect_tor_pow_support
from app.infrastructure.labd_client import LabdClient
from app.infrastructure.tor.controller import parse_ns_all
from app.infrastructure.tor.manager import LiveDeploymentState, TorDeploymentManager
from app.infrastructure.tor.process import probe_http_via_socks5h
from app.network.emulation import EmulationService
from app.protocols.registry import NodeKind
from app.traffic.service import TrafficService
from labd.schemas import NetemSpec

logger = get_logger(__name__)


@dataclass
class _ActiveDefenceRuntime:
    defence_id: str
    deployment_id: str
    kind: DefenceKind
    origin: DefenceOrigin
    target_node_ids: list[str]
    tor_option_overrides: dict[str, dict[str, str]] = field(default_factory=dict)
    cover_proc_ids: list[str] = field(default_factory=list)
    cover_tasks: list[asyncio.Task[None]] = field(default_factory=list)
    cover_stop_event: asyncio.Event = field(default_factory=asyncio.Event)
    cover_request_count: int = 0
    cover_bytes_transferred: int = 0
    isolation_method: str | None = None
    isolation_id: str | None = None


class DefenceService:
    """Orchestrates all reversible Phase 10 defences, config audits, and S29 comparisons."""

    def __init__(
        self,
        *,
        settings: Settings,
        db: DatabaseManager,
        bus: EventBus,
        tor_manager: TorDeploymentManager,
        labd_client: LabdClient,
        emulation_service: EmulationService,
        traffic_service: TrafficService,
        attack_service: AttackService,
    ) -> None:
        self.settings = settings
        self.db = db
        self.bus = bus
        self.tor_manager = tor_manager
        self.labd_client = labd_client
        self.emulation_service = emulation_service
        self.traffic_service = traffic_service
        self.attack_service = attack_service
        self._active: dict[str, _ActiveDefenceRuntime] = {}

    def get_catalogue(self) -> dict[str, Any]:
        pow_supported, pow_reason = detect_tor_pow_support(self.settings.tor_binary)
        return {
            "defences": DEFENCE_CATALOGUE,
            "comparison_templates": COMPARISON_TEMPLATES,
            "tor_pow_supported": pow_supported,
            "tor_pow_reason": pow_reason,
            "count": len(DEFENCE_CATALOGUE),
        }

    def _active_tor_overrides_for_deployment(self, deployment_id: str) -> dict[str, dict[str, str]]:
        merged: dict[str, dict[str, str]] = {}
        for rt in self._active.values():
            if rt.deployment_id != deployment_id:
                continue
            for nid, opts in rt.tor_option_overrides.items():
                merged.setdefault(nid, {}).update(opts)
        return merged

    def _serialize_defence(self, rec: DefenceRecord) -> dict[str, Any]:
        return {
            "id": rec.id,
            "deployment_id": rec.deployment_id,
            "run_id": rec.run_id,
            "phase": rec.phase,
            "scenario_id": rec.scenario_id,
            "kind": rec.kind,
            "origin": rec.origin,
            "name": rec.name,
            "hypothesis": rec.hypothesis,
            "target_node_ids": rec.target_node_ids,
            "config": rec.config,
            "previous_state": rec.previous_state,
            "status": rec.status,
            "mode": rec.mode,
            "measurements": rec.measurements,
            "results": rec.results,
            "limitations": rec.limitations,
            "reversal_verified": rec.reversal_verified,
            "activated_at": rec.activated_at.isoformat(),
            "deactivated_at": rec.deactivated_at.isoformat() if rec.deactivated_at else None,
            "created_at": rec.created_at.isoformat(),
            "updated_at": rec.updated_at.isoformat(),
        }

    def _serialize_comparison(self, rec: DefenceComparisonRecord) -> dict[str, Any]:
        return {
            "id": rec.id,
            "deployment_id": rec.deployment_id,
            "scenario_id": rec.scenario_id,
            "template_kind": rec.template_kind,
            "name": rec.name,
            "hypothesis": rec.hypothesis,
            "repetitions": rec.repetitions,
            "seed": rec.seed,
            "include_defence_only": rec.include_defence_only,
            "config": rec.config,
            "status": rec.status,
            "mode": rec.mode,
            "phase_samples": rec.phase_samples,
            "phase_summaries": rec.phase_summaries,
            "pairwise_stats": rec.pairwise_stats,
            "tradeoff_rows": rec.tradeoff_rows,
            "conclusion": rec.conclusion,
            "warnings": rec.warnings,
            "limitations": rec.limitations,
            "started_at": rec.started_at.isoformat(),
            "ended_at": rec.ended_at.isoformat() if rec.ended_at else None,
            "created_at": rec.created_at.isoformat(),
            "updated_at": rec.updated_at.isoformat(),
        }

    async def list_defences(
        self,
        *,
        deployment_id: str | None = None,
        kind: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        async with self.db.read_session() as session:
            rows = await DefenceRepository.list_defences(
                session,
                deployment_id=deployment_id,
                kind=kind,
                status=status,
                limit=limit,
            )
        return [self._serialize_defence(r) for r in rows]

    async def get_defence(self, defence_id: str) -> dict[str, Any]:
        async with self.db.read_session() as session:
            rec = await DefenceRepository.get_defence(session, defence_id)
        if rec is None:
            raise NotFoundError("defence", defence_id)
        return self._serialize_defence(rec)

    async def list_comparisons(
        self,
        *,
        deployment_id: str | None = None,
        template_kind: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        async with self.db.read_session() as session:
            rows = await DefenceRepository.list_comparisons(
                session,
                deployment_id=deployment_id,
                template_kind=template_kind,
                limit=limit,
            )
        return [self._serialize_comparison(r) for r in rows]

    async def get_comparison(self, comparison_id: str) -> dict[str, Any]:
        async with self.db.read_session() as session:
            rec = await DefenceRepository.get_comparison(session, comparison_id)
        if rec is None:
            raise NotFoundError("defence_comparison", comparison_id)
        return self._serialize_comparison(rec)

    # --- Internal Measurement Helpers ---

    def _default_client_node_id(self, state: LiveDeploymentState) -> str | None:
        for plan in state.plans.values():
            if plan.node.kind == NodeKind.TOR_CLIENT and plan.socks_port is not None:
                return plan.node.id
        return None

    def _default_server_node_id(self, state: LiveDeploymentState) -> str | None:
        if state.server_ports:
            return next(iter(state.server_ports.keys()))
        return None

    async def _read_node_wire_bytes(
        self,
        state: LiveDeploymentState,
        node_id: str,
    ) -> tuple[int, str]:
        """Read real cumulative TX+RX bytes for `node_id` from kernel counters or Tor controller."""
        if state.tor_backend == "namespaced" and state.ns_plan is not None:
            np = state.ns_plan.nodes.get(node_id)
            if np is not None:
                with contextlib.suppress(Exception):
                    st = await self.labd_client.link_stats(np.ns_name, np.veth_node)
                    return int(st.get("rx_bytes", 0)) + int(st.get("tx_bytes", 0)), "labd.iface:counters"
        ctrl = state.controllers.get(node_id)
        if ctrl is not None and ctrl.connected:
            with contextlib.suppress(Exception):
                r_raw = await ctrl.get_info("traffic/read", timeout_s=3.0)
                w_raw = await ctrl.get_info("traffic/written", timeout_s=3.0)
                return int(r_raw.strip() or 0) + int(w_raw.strip() or 0), "tor.control:traffic"
        return 0, "unavailable"

    async def _run_tor_probe_once(
        self,
        state: LiveDeploymentState,
        *,
        client_node_id: str,
        target_node_id: str | None = None,
        http_path: str = "/payload?bytes=4096",
        timeout_s: float = 12.0,
    ) -> dict[str, Any]:
        """Run one real Tor SOCKS HTTP probe through `client_node_id` to a lab HTTP server."""
        srv_id = target_node_id or self._default_server_node_id(state)
        if srv_id is None:
            return {"ok": False, "error": "No lab server in active deployment.", "ttfb_ms": None}
        cplan = state.plans.get(client_node_id)
        if cplan is None or cplan.socks_port is None:
            return {"ok": False, "error": f"Client '{client_node_id}' missing SocksPort.", "ttfb_ms": None}
        host = state.server_hosts.get(srv_id, "127.0.0.1")
        port = state.server_ports[srv_id]
        if state.tor_backend == "namespaced" and state.ns_plan is not None:
            np = state.ns_plan.nodes.get(client_node_id)
            if np is None:
                return {
                    "ok": False,
                    "error": f"Client '{client_node_id}' namespace missing.",
                    "ttfb_ms": None,
                }
            try:
                res = await self.labd_client.proc_run_probe(
                    {
                        "ns": np.ns_name,
                        "probe_kind": "tor_ttfb",
                        "target_host": host,
                        "target_port": port,
                        "socks_host": cplan.address,
                        "socks_port": cplan.socks_port,
                        "http_path": http_path,
                        "timeout_s": timeout_s,
                    },
                    timeout_s=timeout_s + 5.0,
                )
                return res
            except Exception as exc:
                return {"ok": False, "error": str(exc), "ttfb_ms": None}

        # Loopback backend
        probe = await probe_http_via_socks5h(
            socks_host=cplan.address,
            socks_port=cplan.socks_port,
            target_host=host,
            target_port=port,
            path=http_path,
            timeout_s=timeout_s,
        )
        return {
            "ok": probe.ok,
            "status_code": probe.http_status,
            "bytes_received": probe.bytes_received,
            "ttfb_ms": probe.latency_ms,
            "error": probe.error,
        }

    async def _run_tor_probe_batch(
        self,
        state: LiveDeploymentState,
        *,
        client_node_id: str,
        trials: int = 4,
        http_path: str = "/payload?bytes=4096",
        timeout_s: float = 10.0,
    ) -> dict[str, Any]:
        """Run `trials` real Tor probes and return failure rate, mean/std TTFB, and raw samples."""
        ttfbs: list[float] = []
        failures = 0
        bytes_rx = 0
        for _ in range(trials):
            res = await self._run_tor_probe_once(
                state,
                client_node_id=client_node_id,
                http_path=http_path,
                timeout_s=timeout_s,
            )
            if res.get("ok"):
                val = res.get("ttfb_ms")
                if isinstance(val, (int, float)):
                    ttfbs.append(float(val))
                bytes_rx += int(res.get("bytes_received") or 0)
            else:
                failures += 1
        fail_pct = round((failures / trials) * 100.0, 3) if trials > 0 else 0.0
        mean_ttfb = round(sum(ttfbs) / len(ttfbs), 3) if ttfbs else None
        std_ttfb = 0.0
        if len(ttfbs) >= 2 and mean_ttfb is not None:
            std_ttfb = round(
                math.sqrt(sum((x - mean_ttfb) ** 2 for x in ttfbs) / (len(ttfbs) - 1)),
                3,
            )
        return {
            "trials": trials,
            "failures": failures,
            "successes": trials - failures,
            "failure_rate_pct": fail_pct,
            "ttfb_mean_ms": mean_ttfb,
            "ttfb_std_ms": std_ttfb,
            "ttfb_samples_ms": ttfbs,
            "bytes_received": bytes_rx,
        }

    async def _close_client_circuits_using_node(
        self,
        state: LiveDeploymentState,
        target_node_id: str,
        *,
        send_newnym: bool = True,
    ) -> int:
        """Close open client circuits traversing `target_node_id` so Tor immediately builds alternatives."""
        closed = 0
        target_plan = state.plans.get(target_node_id)
        target_fp = target_plan.fingerprint.upper() if (target_plan and target_plan.fingerprint) else None
        for cid, plan in state.plans.items():
            if plan.node.kind != NodeKind.TOR_CLIENT:
                continue
            ctrl = state.controllers.get(cid)
            if ctrl is None or not ctrl.connected:
                continue
            for circ in list(state.registry.circuits.values()):
                if circ.controller_node_id != cid or circ.status in ("closed", "failed"):
                    continue
                uses_target = any(
                    hop.get("node_id") == target_node_id
                    or (
                        target_fp is not None
                        and str(hop.get("fingerprint") or "").upper() == target_fp
                    )
                    for hop in circ.path
                )
                if uses_target:
                    with contextlib.suppress(Exception):
                        await ctrl.close_circuit(circ.tor_circ_id)
                        closed += 1
            if send_newnym:
                with contextlib.suppress(Exception):
                    await ctrl.signal("NEWNYM")
        return closed

    def _count_circuits_using_node_since(
        self,
        state: LiveDeploymentState,
        target_node_id: str,
        since_dt: datetime,
    ) -> tuple[int, int, int]:
        """Return `(new_built_total, new_built_via_target, failed_during_transition)` since `since_dt`."""
        target_plan = state.plans.get(target_node_id)
        target_fp = target_plan.fingerprint.upper() if (target_plan and target_plan.fingerprint) else None
        new_built = 0
        new_via_target = 0
        failed_transition = 0
        for circ in list(state.registry.circuits.values()):
            uses_target = any(
                hop.get("node_id") == target_node_id
                or (
                    target_fp is not None
                    and str(hop.get("fingerprint") or "").upper() == target_fp
                )
                for hop in circ.path
            )
            if circ.status == "failed" and circ.closed_at is not None and circ.closed_at >= since_dt:
                failed_transition += 1
            elif circ.built_at is not None and circ.built_at >= since_dt and circ.status != "failed":
                new_built += 1
                if uses_target:
                    new_via_target += 1
        return new_built, new_via_target, failed_transition

    async def _check_node_in_consensus(
        self,
        state: LiveDeploymentState,
        target_fp: str,
        *,
        prefer: str = "authorities",
    ) -> tuple[bool, list[str]]:
        """Query connected authority/client controllers' `GETINFO ns/all` for `target_fp`."""
        fp_upper = target_fp.upper()
        auth_ids = [nid for nid, p in state.plans.items() if p.node.kind == NodeKind.DIR_AUTH]
        client_ids = [nid for nid, p in state.plans.items() if p.node.kind == NodeKind.TOR_CLIENT]
        order = (auth_ids + client_ids) if prefer == "authorities" else (client_ids + auth_ids)
        for nid in order:
            ctrl = state.controllers.get(nid)
            if ctrl is None or not ctrl.connected:
                continue
            with contextlib.suppress(Exception):
                raw = await ctrl.get_info("ns/all", timeout_s=5.0)
                for entry in parse_ns_all(raw):
                    if entry.fingerprint.upper() == fp_upper:
                        return True, list(entry.flags)
                return False, []
        return False, []

    # --- Activate Defence ---

    async def activate_defence(
        self,
        *,
        kind: DefenceKind,
        deployment_id: str | None = None,
        target_node_ids: list[str] | None = None,
        config: dict[str, Any] | None = None,
        hypothesis: str | None = None,
        run_id: str | None = None,
        phase: str = "defence",
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Activate a reversible Phase 10 defence, measure immediate observables, and persist."""
        state = self.tor_manager.get_active(deployment_id)
        if state is None:
            raise NotFoundError("active_deployment", deployment_id or "active")

        cfg = dict(config or {})
        targets = list(target_node_ids or [])
        defence_id = generate_prefixed_id("def")

        if kind == "node_isolation":
            return await self._activate_node_isolation(
                state,
                defence_id=defence_id,
                target_node_ids=targets,
                config=cfg,
                hypothesis=hypothesis,
                run_id=run_id,
                phase=phase,
                actor=actor,
            )
        if kind == "tor_padding":
            return await self._activate_tor_padding(
                state,
                defence_id=defence_id,
                target_node_ids=targets,
                config=cfg,
                hypothesis=hypothesis,
                run_id=run_id,
                phase=phase,
                actor=actor,
            )
        if kind == "cover_traffic":
            return await self._activate_cover_traffic(
                state,
                defence_id=defence_id,
                target_node_ids=targets,
                config=cfg,
                hypothesis=hypothesis,
                run_id=run_id,
                phase=phase,
                actor=actor,
            )
        if kind == "traffic_shaping":
            return await self._activate_traffic_shaping(
                state,
                defence_id=defence_id,
                target_node_ids=targets,
                config=cfg,
                hypothesis=hypothesis,
                run_id=run_id,
                phase=phase,
                actor=actor,
            )
        if kind == "dos_defense":
            return await self._activate_dos_defense(
                state,
                defence_id=defence_id,
                target_node_ids=targets,
                config=cfg,
                hypothesis=hypothesis,
                run_id=run_id,
                phase=phase,
                actor=actor,
            )
        raise OnyxError("UNSUPPORTED_DEFENCE_KIND", f"Unknown defence kind '{kind}'.", http_status=422)

    async def _activate_node_isolation(
        self,
        state: LiveDeploymentState,
        *,
        defence_id: str,
        target_node_ids: list[str],
        config: dict[str, Any],
        hypothesis: str | None,
        run_id: str | None,
        phase: str,
        actor: str,
    ) -> dict[str, Any]:
        method: IsolationMethod = str(config.get("method", "network"))  # type: ignore[assignment]
        if method not in ("network", "process", "authority", "authority_bad_exit"):
            raise OnyxError(
                "INVALID_ISOLATION_METHOD",
                (
                    f"Unsupported isolation method '{method}'. "
                    "Expected network, process, authority, or authority_bad_exit."
                ),
                http_status=422,
            )

        if not target_node_ids:
            # Default to a guard or middle relay so other relays can still carry traffic
            candidate = next(
                (
                    p.node.id
                    for p in state.plans.values()
                    if p.node.kind in (NodeKind.GUARD, NodeKind.MIDDLE)
                ),
                None,
            )
            if candidate is None:
                raise OnyxError(
                    "TARGET_REQUIRED",
                    "Specify target_node_ids containing at least one deployed relay node.",
                    http_status=422,
                )
            target_node_ids = [candidate]

        target_id = target_node_ids[0]
        plan = state.plans.get(target_id)
        if plan is None:
            raise NotFoundError("deployed_tor_node", target_id)
        if plan.node.kind == NodeKind.DIR_AUTH:
            raise OnyxError(
                "INVALID_ISOLATION_TARGET",
                "Directory authorities cannot be isolated with S24 relay isolation; select a relay node.",
                http_status=422,
            )

        origin: DefenceOrigin = (
            "tor_native" if method in ("authority", "authority_bad_exit") else "network_level"
        )
        client_id = str(config.get("client_node_id") or "") or self._default_client_node_id(state)
        probe_timeout_s = float(config.get("recovery_window_s", 25.0))
        consensus_timeout_s = float(config.get("consensus_timeout_s", 40.0))

        t_start = time.monotonic()
        previous_state: dict[str, Any] = {
            "method": method,
            "node_id": target_id,
            "node_name": plan.node.name,
            "previous_status": state.node_status.get(target_id, "running"),
            "fingerprint": plan.fingerprint,
            "address": plan.address,
        }
        measurements: dict[str, Any] = {}
        results: dict[str, Any] = {
            "method": method,
            "target_node_id": target_id,
            "target_node_name": plan.node.name,
        }

        isolation_id = f"iso_{defence_id[-12:]}"

        if method == "network":
            if state.tor_backend != "namespaced" or state.ns_plan is None:
                raise CapabilityUnavailableError(
                    "traffic_emulation",
                    "Network nftables isolation requires a namespaced deployment with onyx-labd.",
                    "Deploy a namespaced topology or use method='process' or method='authority'.",
                )
            np = state.ns_plan.nodes.get(target_id)
            if np is None:
                raise NotFoundError("deployed_namespace_node", target_id)
            fw_res = await self.labd_client.fw_isolate_node(
                deployment_id=state.deployment_id,
                ns=np.ns_name,
                isolation_id=isolation_id,
            )
            previous_state["ns_name"] = np.ns_name
            previous_state["isolation_id"] = isolation_id
            measurements["isolation_apply_ms"] = round((time.monotonic() - t_start) * 1000.0, 2)
            results["nftables"] = fw_res
            exclusion_dt = datetime.now(UTC)
            closed_count = await self._close_client_circuits_using_node(state, target_id, send_newnym=True)
            results["closed_existing_circuits"] = closed_count

        elif method == "process":
            if state.tor_backend == "namespaced":
                proc_id = state.node_proc_ids.get(target_id)
                if not proc_id:
                    raise NotFoundError("managed_process", target_id)
                ctrl = state.controllers.pop(target_id, None)
                if ctrl is not None:
                    with contextlib.suppress(Exception):
                        await ctrl.close()
                await self.labd_client.proc_stop(proc_id, timeout_s=4.0)
                state.node_alive[target_id] = False
                previous_state["proc_id"] = proc_id
            else:
                ctrl = state.controllers.pop(target_id, None)
                if ctrl is not None:
                    with contextlib.suppress(Exception):
                        await ctrl.close()
                await state.supervisor.stop_node(target_id, grace_s=4.0)
                state.node_alive[target_id] = False
            measurements["isolation_apply_ms"] = round((time.monotonic() - t_start) * 1000.0, 2)
            exclusion_dt = datetime.now(UTC)
            closed_count = await self._close_client_circuits_using_node(state, target_id, send_newnym=True)
            results["closed_existing_circuits"] = closed_count

        else:
            # Authority consensus rejection (`authority` or `authority_bad_exit`)
            authorities = [p for p in state.plans.values() if p.node.kind == NodeKind.DIR_AUTH]
            if not authorities:
                raise OnyxError(
                    "NO_AUTHORITIES",
                    "No lab directory authorities found in the active deployment.",
                    http_status=409,
                )
            if not plan.fingerprint:
                raise OnyxError(
                    "MISSING_FINGERPRINT",
                    f"Target node '{plan.node.name}' does not have a Tor relay fingerprint.",
                    http_status=409,
                )

            auth_records: list[dict[str, Any]] = []
            action_mode = "reject" if method == "authority" else "badexit"
            if state.tor_backend == "namespaced" and state.ns_plan is not None:
                # Write `!reject <fp>` / `!badexit <fp>` into each authority's `approved-routers`
                # via labd closed RPC and reload via SIGNAL HUP so Tor immediately evicts the
                # already-cached router descriptor from the next consensus vote.
                for aplan in authorities:
                    node_rel_dir = f"t/{state.ns_plan.dep_tag}/n{aplan.index:02d}"
                    await self.labd_client.proc_set_auth_approved_routers(
                        node_rel_dir=node_rel_dir,
                        action=action_mode,
                        fingerprint=plan.fingerprint.upper(),
                    )
                    ctrl = state.controllers.get(aplan.node.id)
                    if ctrl is not None and ctrl.connected:
                        if method == "authority_bad_exit":
                            await ctrl.set_conf({"AuthDirListBadExits": "1"})
                        await ctrl.signal("HUP")
                    auth_records.append(
                        {
                            "node_id": aplan.node.id,
                            "mechanism": "labd_approved_routers",
                            "node_rel_dir": node_rel_dir,
                            "action": action_mode,
                            "fingerprint": plan.fingerprint.upper(),
                        }
                    )
            else:
                # Loopback: all relays share 127.0.0.1, so use fingerprint-exact `approved-routers` + HUP
                directive = "!reject" if method == "authority" else "!badexit"
                line_entry = f"{directive} {plan.fingerprint.upper()}\n"
                for aplan in authorities:
                    ar_path = aplan.data_dir / "approved-routers"
                    prev_content = (
                        await asyncio.to_thread(ar_path.read_text, encoding="utf-8")
                        if await asyncio.to_thread(ar_path.is_file)
                        else ""
                    )
                    sep = "" if (not prev_content or prev_content.endswith("\n")) else "\n"
                    new_content = prev_content + sep + line_entry
                    await asyncio.to_thread(ar_path.write_text, new_content, encoding="utf-8")
                    ctrl = state.controllers.get(aplan.node.id)
                    if ctrl is not None and ctrl.connected:
                        if method == "authority_bad_exit":
                            await ctrl.set_conf({"AuthDirListBadExits": "1"})
                        await ctrl.signal("HUP")
                    auth_records.append(
                        {
                            "node_id": aplan.node.id,
                            "mechanism": "approved_routers",
                            "path": str(ar_path),
                            "entry": line_entry.strip(),
                            "previous_content": prev_content,
                        }
                    )

            previous_state["authority_changes"] = auth_records
            measurements["isolation_apply_ms"] = round((time.monotonic() - t_start) * 1000.0, 2)

            # Wait for next consensus published by authorities to reflect rejection (or BadExit)
            excluded = False
            in_consensus_after = True
            flags_after: list[str] = []
            deadline = time.monotonic() + consensus_timeout_s
            while time.monotonic() < deadline:
                present, flags = await self._check_node_in_consensus(
                    state, plan.fingerprint, prefer="authorities"
                )
                in_consensus_after = present
                flags_after = flags
                if method == "authority" and not present:
                    excluded = True
                    break
                if method == "authority_bad_exit" and (not present or "BadExit" in flags):
                    excluded = True
                    break
                await asyncio.sleep(1.5)

            consensus_ms = round((time.monotonic() - t_start) * 1000.0, 2)
            # Briefly wait for client consensus refresh so subsequent new circuits use the new consensus
            if excluded:
                c_deadline = time.monotonic() + 12.0
                while time.monotonic() < c_deadline:
                    c_present, _ = await self._check_node_in_consensus(
                        state, plan.fingerprint, prefer="clients"
                    )
                    if method == "authority" and not c_present:
                        break
                    await asyncio.sleep(1.0)
            measurements["consensus_exclusion_ms"] = consensus_ms
            results["consensus_excluded"] = excluded
            results["in_consensus_after"] = in_consensus_after
            results["flags_after"] = flags_after
            exclusion_dt = datetime.now(UTC)
            closed_count = await self._close_client_circuits_using_node(state, target_id, send_newnym=True)
            results["closed_existing_circuits"] = closed_count

        # Recovery monitoring: probe until client succeeds on circuits avoiding the isolated node
        recovery_ms: float | None = None
        recovery_censored = False
        recovery_probes_attempted = 0
        if client_id is not None:
            rec_start = time.monotonic()
            rec_deadline = rec_start + probe_timeout_s
            while time.monotonic() < rec_deadline:
                recovery_probes_attempted += 1
                probe_res = await self._run_tor_probe_once(
                    state,
                    client_node_id=client_id,
                    http_path="/payload?bytes=2048",
                    timeout_s=min(8.0, max(2.0, rec_deadline - time.monotonic())),
                )
                if probe_res.get("ok"):
                    recovery_ms = round((time.monotonic() - rec_start) * 1000.0, 2)
                    break
                await asyncio.sleep(0.5)
            if recovery_ms is None:
                recovery_censored = True

        # Allow brief settle for CIRC BUILT events to be indexed, then verify new circuits avoid target
        await asyncio.sleep(0.3)
        new_built, new_via_target, failed_transition = self._count_circuits_using_node_since(
            state, target_id, exclusion_dt
        )
        measurements["recovery_time_ms"] = recovery_ms
        measurements["recovery_censored"] = recovery_censored
        measurements["recovery_window_s"] = probe_timeout_s
        measurements["recovery_probes_attempted"] = recovery_probes_attempted
        measurements["new_circuits_built"] = new_built
        measurements["new_circuits_via_target"] = new_via_target
        measurements["failed_circuits_during_transition"] = failed_transition
        results["removed_from_new_circuits"] = new_via_target == 0

        if method == "network" and state.ns_plan is not None:
            np = state.ns_plan.nodes.get(target_id)
            if np is not None:
                with contextlib.suppress(Exception):
                    iso_stats = await self.labd_client.fw_isolation_stats(np.ns_name, isolation_id)
                    measurements["dropped_packets"] = int(iso_stats.get("dropped_packets", 0))
                    measurements["dropped_bytes"] = int(iso_stats.get("dropped_bytes", 0))

        # Update node runtime status to "isolated" across DB and in-memory state
        state.node_status[target_id] = "isolated"
        state.isolated_nodes[target_id] = {
            "defence_id": defence_id,
            "method": method,
            "isolated_at": datetime.now(UTC).isoformat(),
        }

        rt = _ActiveDefenceRuntime(
            defence_id=defence_id,
            deployment_id=state.deployment_id,
            kind="node_isolation",
            origin=origin,
            target_node_ids=[target_id],
            isolation_method=method,
            isolation_id=isolation_id if method == "network" else None,
        )
        self._active[defence_id] = rt

        hyp = hypothesis or (
            f"Isolating {plan.node.name} via '{method}' removes it from all new client circuits "
            "and restores probe reachability."
        )
        lims = limitations_for_defence("node_isolation", origin, method=method)

        async with self.db.write_session() as session:
            await DeploymentRepository.upsert_node_runtime(
                session,
                deployment_id=state.deployment_id,
                node_id=target_id,
                node_name=plan.node.name,
                kind=plan.node.kind.value,
                execution=plan.node.execution.value,
                status="isolated",
            )
            if recovery_ms is not None:
                await MeasurementRepository.record(
                    session,
                    writer=REAL_INFRA_WRITER,
                    metric="isolation_recovery_ms",
                    value=recovery_ms,
                    unit="ms",
                    mode=Mode.REAL,
                    source=f"defence.isolation:{method}",
                    method=f"s24:{method}",
                    conditions_emulated=bool(state.active_conditions or state.active_partitions),
                    deployment_id=state.deployment_id,
                    run_id=run_id,
                    phase=phase,
                    subject={"node_id": target_id, "deployment_id": state.deployment_id},
                )
            rec = await DefenceRepository.create_defence(
                session,
                defence_id=defence_id,
                deployment_id=state.deployment_id,
                run_id=run_id,
                phase=phase,
                scenario_id="S24",
                kind="node_isolation",
                origin=origin,
                name=f"S24 Node Isolation ({method}) — {plan.node.name}",
                hypothesis=hyp,
                target_node_ids=[target_id],
                config={"method": method, **config},
                previous_state=previous_state,
                status="active",
                mode="real",
                measurements=measurements,
                results=results,
                limitations=lims,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="defence.activate.node_isolation",
                target=f"{state.deployment_id}:{target_id}",
                outcome="ok",
                details={"defence_id": defence_id, "method": method},
            )
            ev_act = await self.bus.stage_in_tx(
                session,
                event_type="defence.activated",
                payload={
                    "defence_id": defence_id,
                    "scenario_id": "S24",
                    "kind": "node_isolation",
                    "origin": origin,
                    "method": method,
                    "node_id": target_id,
                    "node_name": plan.node.name,
                },
                source="defenses.isolation",
                mode=Mode.REAL,
                severity=EventSeverity.NOTICE,
                topology_id=state.topology.id,
                topology_version=state.revision,
                run_id=run_id,
                phase=phase,
                subject=SubjectRef(deployment_id=state.deployment_id, node_id=target_id),
            )
            ev_iso = await self.bus.stage_in_tx(
                session,
                event_type="defence.node_isolated",
                payload={
                    "defence_id": defence_id,
                    "node_id": target_id,
                    "node_name": plan.node.name,
                    "method": method,
                    "isolated": True,
                    "recovery_time_ms": recovery_ms,
                    "new_circuits_via_target": new_via_target,
                },
                source="defenses.isolation",
                mode=Mode.REAL,
                severity=EventSeverity.WARNING,
                topology_id=state.topology.id,
                topology_version=state.revision,
                run_id=run_id,
                phase=phase,
                subject=SubjectRef(deployment_id=state.deployment_id, node_id=target_id),
            )
        self.bus.fanout(ev_act)
        self.bus.fanout(ev_iso)
        return self._serialize_defence(rec)

    async def _activate_tor_padding(
        self,
        state: LiveDeploymentState,
        *,
        defence_id: str,
        target_node_ids: list[str],
        config: dict[str, Any],
        hypothesis: str | None,
        run_id: str | None,
        phase: str,
        actor: str,
    ) -> dict[str, Any]:
        clients = target_node_ids or [
            p.node.id for p in state.plans.values() if p.node.kind == NodeKind.TOR_CLIENT
        ]
        if not clients:
            raise OnyxError(
                "NO_TOR_CLIENT",
                "No Tor client nodes found in active deployment.",
                http_status=409,
            )

        conn_padding = str(config.get("connection_padding", "1"))
        reduced_padding = "1" if config.get("reduced_connection_padding") else "0"
        circ_padding = "1" if config.get("circuit_padding", True) else "0"
        if conn_padding not in ("auto", "0", "1"):
            raise OnyxError(
                "INVALID_PADDING_OPTION",
                "connection_padding must be 'auto', '0', or '1'.",
                http_status=422,
            )

        desired_opts = {
            "ConnectionPadding": conn_padding,
            "ReducedConnectionPadding": reduced_padding,
            "CircuitPadding": circ_padding,
        }

        primary_client = clients[0]
        measure_s = float(config.get("measure_window_s", 1.5))

        # Baseline wire & probe before applying Tor padding
        b_bytes_0, byte_src = await self._read_node_wire_bytes(state, primary_client)
        base_probe = await self._run_tor_probe_batch(state, client_node_id=primary_client, trials=2)
        await asyncio.sleep(min(2.0, max(0.3, measure_s)))
        b_bytes_1, _ = await self._read_node_wire_bytes(state, primary_client)
        baseline_bytes = max(0, b_bytes_1 - b_bytes_0)

        previous_by_node: dict[str, dict[str, list[str]]] = {}
        overrides_by_node: dict[str, dict[str, str]] = {}
        verified_by_node: dict[str, dict[str, list[str]]] = {}
        for nid in clients:
            ctrl = state.controllers.get(nid)
            if ctrl is None or not ctrl.connected:
                raise OnyxError(
                    "TOR_CONTROLLER_UNAVAILABLE",
                    f"Tor control socket for client '{nid}' is not connected.",
                    http_status=409,
                )
            previous_by_node[nid] = await ctrl.get_conf(list(desired_opts.keys()))
            await ctrl.set_conf(desired_opts)
            verified_by_node[nid] = await ctrl.get_conf(list(desired_opts.keys()))
            overrides_by_node[nid] = dict(desired_opts)

        # Active wire & probe measurement
        a_bytes_0, _ = await self._read_node_wire_bytes(state, primary_client)
        active_probe = await self._run_tor_probe_batch(state, client_node_id=primary_client, trials=2)
        await asyncio.sleep(min(2.0, max(0.3, measure_s)))
        a_bytes_1, _ = await self._read_node_wire_bytes(state, primary_client)
        active_bytes = max(0, a_bytes_1 - a_bytes_0)
        overhead_bytes = active_bytes - baseline_bytes
        overhead_pct = (
            round((overhead_bytes / baseline_bytes) * 100.0, 2) if baseline_bytes > 0 else 0.0
        )
        ttfb_delta = (
            round(active_probe["ttfb_mean_ms"] - base_probe["ttfb_mean_ms"], 3)
            if (active_probe["ttfb_mean_ms"] is not None and base_probe["ttfb_mean_ms"] is not None)
            else None
        )

        rt = _ActiveDefenceRuntime(
            defence_id=defence_id,
            deployment_id=state.deployment_id,
            kind="tor_padding",
            origin="tor_native",
            target_node_ids=clients,
            tor_option_overrides=overrides_by_node,
        )
        self._active[defence_id] = rt

        measurements = {
            "byte_counter_source": byte_src,
            "baseline_wire_bytes": baseline_bytes,
            "active_wire_bytes": active_bytes,
            "overhead_bytes": overhead_bytes,
            "overhead_pct": overhead_pct,
            "baseline_ttfb_ms": base_probe["ttfb_mean_ms"],
            "active_ttfb_ms": active_probe["ttfb_mean_ms"],
            "ttfb_delta_ms": ttfb_delta,
        }
        results = {
            "applied_options": desired_opts,
            "verified_getconf": verified_by_node,
            "origin": "tor_native",
        }
        hyp = hypothesis or (
            f"Tor-native padding ({desired_opts}) alters channel traffic with measurable wire overhead."
        )
        lims = limitations_for_defence("tor_padding", "tor_native")

        async with self.db.write_session() as session:
            rec = await DefenceRepository.create_defence(
                session,
                defence_id=defence_id,
                deployment_id=state.deployment_id,
                run_id=run_id,
                phase=phase,
                scenario_id="S25",
                kind="tor_padding",
                origin="tor_native",
                name="S25 Tor-Native Padding Options",
                hypothesis=hyp,
                target_node_ids=clients,
                config={**config, "applied_options": desired_opts},
                previous_state={"tor_options": previous_by_node},
                status="active",
                mode="real",
                measurements=measurements,
                results=results,
                limitations=lims,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="defence.activate.tor_padding",
                target=f"{state.deployment_id}:{','.join(clients)}",
                outcome="ok",
                details={"defence_id": defence_id, "options": desired_opts},
            )
            ev_act = await self.bus.stage_in_tx(
                session,
                event_type="defence.activated",
                payload={
                    "defence_id": defence_id,
                    "scenario_id": "S25",
                    "kind": "tor_padding",
                    "origin": "tor_native",
                    "options": desired_opts,
                },
                source="defenses.padding",
                mode=Mode.REAL,
                severity=EventSeverity.NOTICE,
                topology_id=state.topology.id,
                topology_version=state.revision,
                run_id=run_id,
                phase=phase,
                subject=SubjectRef(deployment_id=state.deployment_id, node_id=primary_client),
            )
            ev_pad = await self.bus.stage_in_tx(
                session,
                event_type="defence.padding_enabled",
                payload={
                    "defence_id": defence_id,
                    "origin": "tor_native",
                    "options": desired_opts,
                    "overhead_bytes": overhead_bytes,
                },
                source="defenses.padding",
                mode=Mode.REAL,
                severity=EventSeverity.INFO,
                topology_id=state.topology.id,
                topology_version=state.revision,
                run_id=run_id,
                phase=phase,
                subject=SubjectRef(deployment_id=state.deployment_id, node_id=primary_client),
            )
        self.bus.fanout(ev_act)
        self.bus.fanout(ev_pad)
        return self._serialize_defence(rec)

    async def _activate_cover_traffic(
        self,
        state: LiveDeploymentState,
        *,
        defence_id: str,
        target_node_ids: list[str],
        config: dict[str, Any],
        hypothesis: str | None,
        run_id: str | None,
        phase: str,
        actor: str,
    ) -> dict[str, Any]:
        clients = target_node_ids or [
            p.node.id for p in state.plans.values() if p.node.kind == NodeKind.TOR_CLIENT
        ]
        if not clients:
            raise OnyxError(
                "NO_TOR_CLIENT",
                "No Tor client nodes found in active deployment.",
                http_status=409,
            )
        primary_client = clients[0]
        cplan = state.plans.get(primary_client)
        if cplan is None or cplan.socks_port is None:
            raise OnyxError(
                "INVALID_CLIENT_NODE",
                f"Node '{primary_client}' is not a Tor client with a SocksPort.",
                http_status=422,
            )
        srv_id = self._default_server_node_id(state)
        if srv_id is None:
            raise OnyxError(
                "NO_LAB_SERVER",
                "No lab HTTP sink server found in active deployment.",
                http_status=409,
            )
        target_host = state.server_hosts.get(srv_id, "127.0.0.1")
        target_port = state.server_ports[srv_id]

        mode_pattern = str(config.get("pattern", "constant_rate"))
        if mode_pattern not in ("constant_rate", "burst_masking"):
            raise OnyxError(
                "INVALID_COVER_PATTERN",
                "Cover traffic pattern must be 'constant_rate' or 'burst_masking'.",
                http_status=422,
            )
        rate_rps = max(0.2, min(10.0, float(config.get("rate_rps", 2.0))))
        payload_bytes = max(512, min(262_144, int(config.get("payload_bytes", 16384))))
        duration_s = max(5.0, min(600.0, float(config.get("duration_s", 180.0))))
        seed = int(config.get("seed", 42))
        measure_window_s = max(1.0, min(10.0, float(config.get("measure_window_s", 2.5))))

        # 1. Measure idle/baseline wire bytes + probe TTFB over identical window
        b0, byte_src = await self._read_node_wire_bytes(state, primary_client)
        base_probe = await self._run_tor_probe_batch(
            state, client_node_id=primary_client, trials=2, http_path="/payload?bytes=2048"
        )
        await asyncio.sleep(measure_window_s)
        b1, _ = await self._read_node_wire_bytes(state, primary_client)
        baseline_bytes = max(0, b1 - b0)

        # 2. Launch ONYX cover traffic through the same Tor client to the lab HTTP sink
        rt = _ActiveDefenceRuntime(
            defence_id=defence_id,
            deployment_id=state.deployment_id,
            kind="cover_traffic",
            origin="onyx_implemented",
            target_node_ids=[primary_client],
        )
        proc_ids: list[str] = []
        if state.tor_backend == "namespaced" and state.ns_plan is not None:
            np = state.ns_plan.nodes.get(primary_client)
            if np is None:
                raise NotFoundError("deployed_namespace_node", primary_client)
            proc_id = f"{state.deployment_id}:cov_{defence_id[-10:]}"
            gen_cfg = {
                "generator_id": f"cov_{defence_id[-10:]}",
                "cover_mode": True,
                "transport": "http",
                "path": "tor_socks",
                "pattern": mode_pattern,
                "rate_rps": rate_rps,
                "payload_bytes": payload_bytes,
                "duration_s": duration_s,
                "seed": seed,
                "target_host": target_host,
                "target_port": target_port,
                "socks_host": cplan.address,
                "socks_port": cplan.socks_port,
            }
            await self.labd_client.proc_spawn(
                {
                    "deployment_id": state.deployment_id,
                    "proc_id": proc_id,
                    "kind": "onyx-trafficgen",
                    "ns": np.ns_name,
                    "generator_config": gen_cfg,
                }
            )
            proc_ids.append(proc_id)
            rt.cover_proc_ids.append(proc_id)
        else:
            # Loopback cover-traffic worker running real Tor SOCKS dummy fetches
            async def _loopback_cover_worker() -> None:
                interval = 1.0 / rate_rps
                deadline_m = time.monotonic() + duration_s
                while not rt.cover_stop_event.is_set() and time.monotonic() < deadline_m:
                    res = await self._run_tor_probe_once(
                        state,
                        client_node_id=primary_client,
                        http_path=f"/payload?bytes={payload_bytes}",
                        timeout_s=10.0,
                    )
                    rt.cover_request_count += 1
                    rt.cover_bytes_transferred += int(res.get("bytes_received") or 0)
                    try:
                        await asyncio.wait_for(rt.cover_stop_event.wait(), timeout=interval)
                    except TimeoutError:
                        pass

            task = asyncio.create_task(_loopback_cover_worker(), name=f"onyx-cover-{defence_id}")
            rt.cover_tasks.append(task)

        self._active[defence_id] = rt

        # 3. Measure active wire bytes + probe TTFB with cover traffic running
        a0, _ = await self._read_node_wire_bytes(state, primary_client)
        await asyncio.sleep(measure_window_s)
        active_probe = await self._run_tor_probe_batch(
            state, client_node_id=primary_client, trials=2, http_path="/payload?bytes=2048"
        )
        a1, _ = await self._read_node_wire_bytes(state, primary_client)
        active_bytes = max(0, a1 - a0)
        overhead_bytes = active_bytes - baseline_bytes
        overhead_pct = (
            round((overhead_bytes / baseline_bytes) * 100.0, 2)
            if baseline_bytes > 0
            else (100.0 if active_bytes > 0 else 0.0)
        )
        ttfb_delta = (
            round(active_probe["ttfb_mean_ms"] - base_probe["ttfb_mean_ms"], 3)
            if (active_probe["ttfb_mean_ms"] is not None and base_probe["ttfb_mean_ms"] is not None)
            else None
        )

        measurements = {
            "byte_counter_source": byte_src,
            "measure_window_s": measure_window_s,
            "baseline_wire_bytes": baseline_bytes,
            "active_wire_bytes": active_bytes,
            "overhead_bytes": overhead_bytes,
            "overhead_pct": overhead_pct,
            "baseline_ttfb_ms": base_probe["ttfb_mean_ms"],
            "active_ttfb_ms": active_probe["ttfb_mean_ms"],
            "ttfb_delta_ms": ttfb_delta,
            "rate_rps": rate_rps,
            "payload_bytes": payload_bytes,
        }
        results = {
            "origin": "onyx_implemented",
            "not_a_tor_feature": True,
            "pattern": mode_pattern,
            "sink_node_id": srv_id,
            "cover_proc_ids": proc_ids,
            "measured_overhead_positive": overhead_bytes > 0,
        }
        hyp = hypothesis or (
            f"ONYX {mode_pattern} cover traffic ({rate_rps} req/s x {payload_bytes} B) injects "
            "measurable wire traffic overhead through the Tor client."
        )
        lims = limitations_for_defence("cover_traffic", "onyx_implemented")

        async with self.db.write_session() as session:
            await MeasurementRepository.record(
                session,
                writer=REAL_INFRA_WRITER,
                metric="cover_traffic_overhead_bytes",
                value=float(overhead_bytes),
                unit="bytes",
                mode=Mode.REAL,
                source=byte_src,
                method=f"s25:onyx_cover:{mode_pattern}",
                conditions_emulated=bool(state.active_conditions or state.active_partitions),
                deployment_id=state.deployment_id,
                run_id=run_id,
                phase=phase,
                subject={"node_id": primary_client, "deployment_id": state.deployment_id},
            )
            rec = await DefenceRepository.create_defence(
                session,
                defence_id=defence_id,
                deployment_id=state.deployment_id,
                run_id=run_id,
                phase=phase,
                scenario_id="S25",
                kind="cover_traffic",
                origin="onyx_implemented",
                name=f"S25 ONYX Cover Traffic ({mode_pattern})",
                hypothesis=hyp,
                target_node_ids=[primary_client],
                config={
                    "pattern": mode_pattern,
                    "rate_rps": rate_rps,
                    "payload_bytes": payload_bytes,
                    "duration_s": duration_s,
                    "seed": seed,
                },
                previous_state={"cover_proc_ids": proc_ids},
                status="active",
                mode="real",
                measurements=measurements,
                results=results,
                limitations=lims,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="defence.activate.cover_traffic",
                target=f"{state.deployment_id}:{primary_client}",
                outcome="ok",
                details={"defence_id": defence_id, "pattern": mode_pattern, "overhead_bytes": overhead_bytes},
            )
            ev_act = await self.bus.stage_in_tx(
                session,
                event_type="defence.activated",
                payload={
                    "defence_id": defence_id,
                    "scenario_id": "S25",
                    "kind": "cover_traffic",
                    "origin": "onyx_implemented",
                    "pattern": mode_pattern,
                },
                source="defenses.cover_traffic",
                mode=Mode.REAL,
                severity=EventSeverity.NOTICE,
                topology_id=state.topology.id,
                topology_version=state.revision,
                run_id=run_id,
                phase=phase,
                subject=SubjectRef(deployment_id=state.deployment_id, node_id=primary_client),
            )
            ev_pad = await self.bus.stage_in_tx(
                session,
                event_type="defence.padding_enabled",
                payload={
                    "defence_id": defence_id,
                    "origin": "onyx_implemented",
                    "not_a_tor_feature": True,
                    "pattern": mode_pattern,
                    "overhead_bytes": overhead_bytes,
                    "overhead_pct": overhead_pct,
                },
                source="defenses.cover_traffic",
                mode=Mode.REAL,
                severity=EventSeverity.INFO,
                topology_id=state.topology.id,
                topology_version=state.revision,
                run_id=run_id,
                phase=phase,
                subject=SubjectRef(deployment_id=state.deployment_id, node_id=primary_client),
            )
        self.bus.fanout(ev_act)
        self.bus.fanout(ev_pad)
        return self._serialize_defence(rec)

    async def _activate_traffic_shaping(
        self,
        state: LiveDeploymentState,
        *,
        defence_id: str,
        target_node_ids: list[str],
        config: dict[str, Any],
        hypothesis: str | None,
        run_id: str | None,
        phase: str,
        actor: str,
    ) -> dict[str, Any]:
        if state.tor_backend != "namespaced" or state.ns_plan is None:
            raise CapabilityUnavailableError(
                "traffic_emulation",
                "Kernel uplink traffic shaping (tbf/netem) requires a namespaced deployment with onyx-labd.",
                "Deploy a namespaced topology (e.g. lab-min-ns) with onyx-labd running.",
            )

        targets = target_node_ids or [
            p.node.id for p in state.plans.values() if p.node.kind == NodeKind.TOR_CLIENT
        ]
        if not targets:
            raise OnyxError(
                "NO_TARGET_NODE",
                "No target nodes available for traffic shaping.",
                http_status=409,
            )
        primary = targets[0]

        rate_kbit_raw = config.get("rate_kbit", 2000)
        rate_kbit = int(rate_kbit_raw) if rate_kbit_raw is not None else None
        delay_ms = float(config.get("delay_ms", 15.0))
        jitter_ms = float(config.get("jitter_ms", 10.0))
        jitter_dist = str(config.get("jitter_distribution", "normal"))
        if jitter_ms > 0.0 and delay_ms <= 0.0:
            delay_ms = max(1.0, jitter_ms)

        spec = NetemSpec(
            delay_ms=delay_ms,
            jitter_ms=jitter_ms,
            jitter_distribution=jitter_dist,  # type: ignore[arg-type]
            rate_kbit=rate_kbit,
        )

        # Baseline probes before shaping
        primary_has_socks = primary in state.plans and state.plans[primary].socks_port is not None
        client_id = primary if primary_has_socks else self._default_client_node_id(state)
        base_probe = (
            await self._run_tor_probe_batch(state, client_node_id=client_id, trials=2)
            if client_id
            else {"ttfb_mean_ms": None, "ttfb_std_ms": None}
        )

        applied_readback: dict[str, Any] = {}
        shaped_ns: list[dict[str, str]] = []
        for nid in targets:
            np = state.ns_plan.nodes.get(nid)
            if np is None:
                raise NotFoundError("deployed_namespace_node", nid)
            rb = await self.labd_client.tc_apply(np.ns_name, np.veth_node, spec)
            applied_readback[nid] = rb
            shaped_ns.append({"node_id": nid, "ns": np.ns_name, "iface": np.veth_node})

        shaped_probe = (
            await self._run_tor_probe_batch(state, client_node_id=client_id, trials=2)
            if client_id
            else {"ttfb_mean_ms": None, "ttfb_std_ms": None}
        )
        ttfb_delta = (
            round(shaped_probe["ttfb_mean_ms"] - base_probe["ttfb_mean_ms"], 3)
            if (shaped_probe["ttfb_mean_ms"] is not None and base_probe["ttfb_mean_ms"] is not None)
            else None
        )

        rt = _ActiveDefenceRuntime(
            defence_id=defence_id,
            deployment_id=state.deployment_id,
            kind="traffic_shaping",
            origin="network_level",
            target_node_ids=targets,
        )
        self._active[defence_id] = rt

        measurements = {
            "rate_kbit": rate_kbit,
            "delay_ms": delay_ms,
            "jitter_ms": jitter_ms,
            "baseline_ttfb_ms": base_probe["ttfb_mean_ms"],
            "shaped_ttfb_ms": shaped_probe["ttfb_mean_ms"],
            "ttfb_delta_ms": ttfb_delta,
        }
        results = {
            "origin": "network_level",
            "tc_readback": applied_readback,
            "shaped_interfaces": shaped_ns,
        }
        hyp = hypothesis or (
            f"Kernel uplink shaping (rate={rate_kbit} kbit/s, delay={delay_ms}±{jitter_ms} ms) "
            "smooths traffic timing at a quantifiable latency cost."
        )
        lims = limitations_for_defence("traffic_shaping", "network_level")

        async with self.db.write_session() as session:
            rec = await DefenceRepository.create_defence(
                session,
                defence_id=defence_id,
                deployment_id=state.deployment_id,
                run_id=run_id,
                phase=phase,
                scenario_id="S26",
                kind="traffic_shaping",
                origin="network_level",
                name=f"S26 Kernel Traffic Shaping ({rate_kbit or 'unthrottled'} kbit/s, ±{jitter_ms}ms)",
                hypothesis=hyp,
                target_node_ids=targets,
                config=spec.model_dump(mode="json"),
                previous_state={"shaped_interfaces": shaped_ns},
                status="active",
                mode="real",
                measurements=measurements,
                results=results,
                limitations=lims,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="defence.activate.traffic_shaping",
                target=f"{state.deployment_id}:{','.join(targets)}",
                outcome="ok",
                details={"defence_id": defence_id, "spec": spec.model_dump(mode="json")},
            )
            ev_act = await self.bus.stage_in_tx(
                session,
                event_type="defence.activated",
                payload={
                    "defence_id": defence_id,
                    "scenario_id": "S26",
                    "kind": "traffic_shaping",
                    "origin": "network_level",
                    "spec": spec.model_dump(mode="json"),
                },
                source="defenses.shaping",
                mode=Mode.REAL,
                severity=EventSeverity.NOTICE,
                topology_id=state.topology.id,
                topology_version=state.revision,
                run_id=run_id,
                phase=phase,
                subject=SubjectRef(deployment_id=state.deployment_id, node_id=primary),
            )
            ev_shp = await self.bus.stage_in_tx(
                session,
                event_type="defence.shaping_applied",
                payload={
                    "defence_id": defence_id,
                    "origin": "network_level",
                    "targets": targets,
                    "spec": spec.model_dump(mode="json"),
                    "ttfb_delta_ms": ttfb_delta,
                },
                source="defenses.shaping",
                mode=Mode.REAL,
                severity=EventSeverity.INFO,
                topology_id=state.topology.id,
                topology_version=state.revision,
                run_id=run_id,
                phase=phase,
                subject=SubjectRef(deployment_id=state.deployment_id, node_id=primary),
            )
        self.bus.fanout(ev_act)
        self.bus.fanout(ev_shp)
        return self._serialize_defence(rec)

    async def _activate_dos_defense(
        self,
        state: LiveDeploymentState,
        *,
        defence_id: str,
        target_node_ids: list[str],
        config: dict[str, Any],
        hypothesis: str | None,
        run_id: str | None,
        phase: str,
        actor: str,
    ) -> dict[str, Any]:
        pow_requested = bool(config.get("hs_pow_enabled", False))
        pow_supported, pow_reason = detect_tor_pow_support(self.settings.tor_binary)
        if pow_requested and not pow_supported:
            raise CapabilityUnavailableError(
                "tor_hs_pow",
                pow_reason,
                "Install Tor built with Equi-X PoW module (`tor --list-modules` -> pow: yes).",
            )

        targets = target_node_ids or [
            p.node.id
            for p in state.plans.values()
            if p.node.kind in (NodeKind.GUARD, NodeKind.MIDDLE, NodeKind.EXIT)
        ]
        if not targets:
            raise OnyxError("NO_RELAY_NODES", "No relay nodes found for DoS defence.", http_status=409)

        relay_opts: dict[str, str] = {}
        if config.get("dos_connection_enabled", True):
            relay_opts["DoSConnectionEnabled"] = "1"
            if config.get("dos_connection_max_concurrent") is not None:
                relay_opts["DoSConnectionMaxConcurrentCount"] = str(
                    max(2, min(10_000, int(config["dos_connection_max_concurrent"])))
                )
        if config.get("dos_circuit_creation_enabled", True):
            relay_opts["DoSCircuitCreationEnabled"] = "1"
            if config.get("dos_circuit_creation_rate") is not None:
                relay_opts["DoSCircuitCreationRate"] = str(
                    max(1, min(10_000, int(config["dos_circuit_creation_rate"])))
                )
            if config.get("dos_circuit_creation_burst") is not None:
                relay_opts["DoSCircuitCreationBurst"] = str(
                    max(1, min(10_000, int(config["dos_circuit_creation_burst"])))
                )
        if config.get("relay_bandwidth_rate_kbit") is not None:
            rate_kb = max(64, min(10_000_000, int(config["relay_bandwidth_rate_kbit"])))
            relay_opts["RelayBandwidthRate"] = f"{rate_kb} KBit"
        if config.get("relay_bandwidth_burst_kbit") is not None:
            burst_kb = max(64, min(10_000_000, int(config["relay_bandwidth_burst_kbit"])))
            relay_opts["RelayBandwidthBurst"] = f"{burst_kb} KBit"

        tc_rate_kbit_raw = config.get("tc_rate_kbit")
        tc_rate_kbit = int(tc_rate_kbit_raw) if tc_rate_kbit_raw is not None else None

        previous_tor: dict[str, dict[str, list[str]]] = {}
        overrides_by_node: dict[str, dict[str, str]] = {}
        verified: dict[str, dict[str, Any]] = {}
        tc_interfaces: list[dict[str, str]] = []

        for nid in targets:
            plan = state.plans.get(nid)
            if plan is None:
                raise NotFoundError("deployed_tor_node", nid)
            ctrl = state.controllers.get(nid)
            if ctrl is not None and ctrl.connected and relay_opts and plan.node.kind in (
                NodeKind.GUARD,
                NodeKind.MIDDLE,
                NodeKind.EXIT,
                NodeKind.BRIDGE,
            ):
                previous_tor[nid] = await ctrl.get_conf(list(relay_opts.keys()))
                await ctrl.set_conf(relay_opts)
                verified[nid] = await ctrl.get_conf(list(relay_opts.keys()))
                overrides_by_node[nid] = dict(relay_opts)
            if plan.node.kind == NodeKind.ONION_SERVICE:
                # Apply real HiddenServicePoW* & HiddenServiceEnableIntroDoS* directives to torrc + RELOAD
                from app.geo.onion_pow import (
                    OnionPowConfig,
                    rewrite_torrc_with_onion_pow,
                    verify_torrc_with_tor,
                )

                hs_cfg = OnionPowConfig(
                    pow_enabled=pow_requested,
                    pow_queue_rate=int(config.get("hs_pow_queue_rate", 250)),
                    pow_queue_burst=int(config.get("hs_pow_queue_burst", 2500)),
                    intro_dos_enabled=bool(config.get("hs_intro_dos_enabled", False)),
                    intro_dos_rate_per_sec=int(config.get("hs_intro_dos_rate_per_sec", 25)),
                    intro_dos_burst_per_sec=int(config.get("hs_intro_dos_burst_per_sec", 200)),
                ).normalized()
                tor_verify_ok = False
                tor_verify_msg = "torrc_not_present"
                reload_sent = False
                if plan.torrc_path.exists():
                    orig_text = plan.torrc_path.read_text(encoding="utf-8")
                    updated_text = rewrite_torrc_with_onion_pow(orig_text, hs_cfg)
                    plan.torrc_path.write_text(updated_text, encoding="utf-8")
                    tor_verify_ok, tor_verify_msg = verify_torrc_with_tor(
                        self.settings.tor_binary,
                        plan.torrc_path,
                    )
                    if not tor_verify_ok:
                        plan.torrc_path.write_text(orig_text, encoding="utf-8")
                    elif ctrl is not None and ctrl.connected:
                        await ctrl.signal("RELOAD")
                        reload_sent = True
                verified[nid] = {
                    "hs_intro_dos_requested": hs_cfg.intro_dos_enabled,
                    "hs_pow_requested": hs_cfg.pow_enabled,
                    "hs_pow_supported": pow_supported,
                    "hs_pow_queue_rate": hs_cfg.pow_queue_rate,
                    "hs_pow_queue_burst": hs_cfg.pow_queue_burst,
                    "hs_intro_dos_rate_per_sec": hs_cfg.intro_dos_rate_per_sec,
                    "hs_intro_dos_burst_per_sec": hs_cfg.intro_dos_burst_per_sec,
                    "tor_verify_config_ok": tor_verify_ok,
                    "tor_verify_message": tor_verify_msg,
                    "tor_reload_sent": reload_sent,
                }
            if tc_rate_kbit is not None and state.tor_backend == "namespaced" and state.ns_plan is not None:
                np = state.ns_plan.nodes.get(nid)
                if np is not None:
                    await self.labd_client.tc_apply(
                        np.ns_name,
                        np.veth_node,
                        NetemSpec(rate_kbit=tc_rate_kbit),
                    )
                    tc_interfaces.append({"node_id": nid, "ns": np.ns_name, "iface": np.veth_node})

        origin: DefenceOrigin = (
            "network_level" if (tc_rate_kbit is not None and not relay_opts) else "tor_native"
        )
        client_id = self._default_client_node_id(state)
        probe_after = (
            await self._run_tor_probe_batch(state, client_node_id=client_id, trials=2)
            if client_id
            else {"failure_rate_pct": 0.0, "ttfb_mean_ms": None}
        )

        rt = _ActiveDefenceRuntime(
            defence_id=defence_id,
            deployment_id=state.deployment_id,
            kind="dos_defense",
            origin=origin,
            target_node_ids=targets,
            tor_option_overrides=overrides_by_node,
        )
        self._active[defence_id] = rt

        fail_rate_val = probe_after.get("failure_rate_pct")
        fail_rate_num = float(fail_rate_val) if isinstance(fail_rate_val, (int, float)) else 0.0
        measurements = {
            "probe_success_rate_pct": round(100.0 - fail_rate_num, 2),
            "ttfb_ms": probe_after.get("ttfb_mean_ms"),
            "tc_rate_kbit": tc_rate_kbit,
        }
        results = {
            "origin": origin,
            "applied_tor_options": relay_opts,
            "verified_by_node": verified,
            "pow_supported": pow_supported,
            "pow_reason": pow_reason,
            "tc_interfaces": tc_interfaces,
        }
        hyp = hypothesis or (
            "Enabling Tor DoS connection/circuit rate limits protects relay availability "
            "under bounded S23 load."
        )
        lims = limitations_for_defence("dos_defense", origin)

        async with self.db.write_session() as session:
            rec = await DefenceRepository.create_defence(
                session,
                defence_id=defence_id,
                deployment_id=state.deployment_id,
                run_id=run_id,
                phase=phase,
                scenario_id="S23",
                kind="dos_defense",
                origin=origin,
                name="Tor DoS Mitigation & Relay Rate Limiting",
                hypothesis=hyp,
                target_node_ids=targets,
                config={**config, "applied_tor_options": relay_opts},
                previous_state={"tor_options": previous_tor, "tc_interfaces": tc_interfaces},
                status="active",
                mode="real",
                measurements=measurements,
                results=results,
                limitations=lims,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="defence.activate.dos_defense",
                target=f"{state.deployment_id}:{','.join(targets)}",
                outcome="ok",
                details={"defence_id": defence_id, "options": relay_opts, "tc_rate_kbit": tc_rate_kbit},
            )
            ev_act = await self.bus.stage_in_tx(
                session,
                event_type="defence.activated",
                payload={
                    "defence_id": defence_id,
                    "scenario_id": "S23",
                    "kind": "dos_defense",
                    "origin": origin,
                    "options": relay_opts,
                },
                source="defenses.dos",
                mode=Mode.REAL,
                severity=EventSeverity.NOTICE,
                topology_id=state.topology.id,
                topology_version=state.revision,
                run_id=run_id,
                phase=phase,
                subject=SubjectRef(deployment_id=state.deployment_id, node_id=targets[0]),
            )
            ev_dos = await self.bus.stage_in_tx(
                session,
                event_type="defence.dos_defense_applied",
                payload={
                    "defence_id": defence_id,
                    "origin": origin,
                    "targets": targets,
                    "options": relay_opts,
                    "pow_supported": pow_supported,
                },
                source="defenses.dos",
                mode=Mode.REAL,
                severity=EventSeverity.INFO,
                topology_id=state.topology.id,
                topology_version=state.revision,
                run_id=run_id,
                phase=phase,
                subject=SubjectRef(deployment_id=state.deployment_id, node_id=targets[0]),
            )
        self.bus.fanout(ev_act)
        self.bus.fanout(ev_dos)
        return self._serialize_defence(rec)

    # --- Deactivate & Verify Reversal ---

    async def deactivate_defence(
        self,
        defence_id: str,
        *,
        actor: str = "operator",
        reason: str = "operator_deactivated",
    ) -> dict[str, Any]:
        """Revert an active defence cleanly and record `reversal_verified`."""
        async with self.db.read_session() as session:
            rec = await DefenceRepository.get_defence(session, defence_id)
        if rec is None:
            raise NotFoundError("defence", defence_id)
        if rec.status == "deactivated":
            return self._serialize_defence(rec)

        rt = self._active.pop(defence_id, None)
        state = self.tor_manager.get_active(rec.deployment_id)
        prev = dict(rec.previous_state or {})
        reversal_ok = True
        reversal_details: dict[str, Any] = {"reason": reason}

        if rec.kind == "node_isolation":
            method = str(prev.get("method") or rec.config.get("method", "network"))
            target_id = str(prev.get("node_id") or (rec.target_node_ids[0] if rec.target_node_ids else ""))
            if state is not None and target_id:
                if method == "network":
                    ns_name = prev.get("ns_name")
                    iso_id = prev.get("isolation_id")
                    if isinstance(ns_name, str) and isinstance(iso_id, str):
                        try:
                            uniso = await self.labd_client.fw_unisolate_node(ns_name, iso_id)
                            reversal_details["nftables"] = uniso
                            reversal_ok = not bool(uniso.get("isolated", True))
                        except Exception as exc:
                            reversal_ok = False
                            reversal_details["error"] = str(exc)
                elif method == "process":
                    try:
                        await self.tor_manager.restart_node(state.deployment_id, target_id, actor=actor)
                        reversal_details["restarted"] = True
                    except Exception as exc:
                        reversal_ok = False
                        reversal_details["error"] = str(exc)
                else:
                    for change in prev.get("authority_changes", []):
                        try:
                            if change.get("mechanism") == "labd_approved_routers":
                                await self.labd_client.proc_set_auth_approved_routers(
                                    node_rel_dir=str(change["node_rel_dir"]),
                                    action="clear",
                                    fingerprint=str(change["fingerprint"]),
                                )
                                ctrl = state.controllers.get(str(change["node_id"]))
                                if ctrl is not None and ctrl.connected:
                                    await ctrl.signal("HUP")
                            elif change.get("mechanism") == "setconf":
                                ctrl = state.controllers.get(str(change["node_id"]))
                                if ctrl is not None and ctrl.connected:
                                    opt = str(change["option"])
                                    prev_vals = change.get("previous") or []
                                    if prev_vals:
                                        await ctrl.set_conf({opt: str(prev_vals[-1])})
                                    else:
                                        await ctrl.reset_conf([opt])
                            elif change.get("mechanism") == "approved_routers":
                                ar_path = Path(str(change["path"]))
                                await asyncio.to_thread(
                                    ar_path.write_text,
                                    str(change.get("previous_content", "")),
                                    encoding="utf-8",
                                )
                                ctrl = state.controllers.get(str(change["node_id"]))
                                if ctrl is not None and ctrl.connected:
                                    await ctrl.signal("HUP")
                        except Exception as exc:
                            reversal_ok = False
                            reversal_details["error"] = str(exc)

                state.isolated_nodes.pop(target_id, None)
                restored_status = str(prev.get("previous_status") or "running")
                state.node_status[target_id] = restored_status
                plan = state.plans.get(target_id)
                if plan is not None:
                    async with self.db.write_session() as session:
                        await DeploymentRepository.upsert_node_runtime(
                            session,
                            deployment_id=state.deployment_id,
                            node_id=target_id,
                            node_name=plan.node.name,
                            kind=plan.node.kind.value,
                            execution=plan.node.execution.value,
                            status=restored_status,
                        )
                        ev_uniso = await self.bus.stage_in_tx(
                            session,
                            event_type="defence.node_isolated",
                            payload={
                                "defence_id": defence_id,
                                "node_id": target_id,
                                "node_name": plan.node.name,
                                "method": method,
                                "isolated": False,
                            },
                            source="defenses.isolation",
                            mode=Mode.REAL,
                            severity=EventSeverity.NOTICE,
                            topology_id=state.topology.id,
                            subject=SubjectRef(deployment_id=state.deployment_id, node_id=target_id),
                        )
                    self.bus.fanout(ev_uniso)

        elif rec.kind in ("tor_padding", "dos_defense"):
            if state is not None:
                for nid, opt_map in (prev.get("tor_options") or {}).items():
                    ctrl = state.controllers.get(nid)
                    if ctrl is None or not ctrl.connected:
                        continue
                    to_set: dict[str, str] = {}
                    to_reset: list[str] = []
                    for opt, vals in opt_map.items():
                        if vals:
                            to_set[opt] = str(vals[-1])
                        else:
                            to_reset.append(opt)
                    try:
                        if to_set:
                            await ctrl.set_conf(to_set)
                        if to_reset:
                            await ctrl.reset_conf(to_reset)
                    except Exception as exc:
                        reversal_ok = False
                        reversal_details["error"] = str(exc)
                for iface_rec in prev.get("tc_interfaces") or []:
                    with contextlib.suppress(Exception):
                        await self.labd_client.tc_clear(str(iface_rec["ns"]), str(iface_rec["iface"]))

        elif rec.kind == "cover_traffic":
            if rt is not None:
                rt.cover_stop_event.set()
                for t in rt.cover_tasks:
                    t.cancel()
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await t
                for pid in rt.cover_proc_ids:
                    with contextlib.suppress(Exception):
                        await self.labd_client.proc_stop(pid, timeout_s=3.0)
            else:
                for pid in prev.get("cover_proc_ids") or []:
                    with contextlib.suppress(Exception):
                        await self.labd_client.proc_stop(str(pid), timeout_s=3.0)
            reversal_details["stopped_cover_workers"] = True

        elif rec.kind == "traffic_shaping":
            for iface_rec in prev.get("shaped_interfaces") or []:
                try:
                    await self.labd_client.tc_clear(str(iface_rec["ns"]), str(iface_rec["iface"]))
                except Exception as exc:
                    reversal_ok = False
                    reversal_details["error"] = str(exc)

        updated_results = dict(rec.results or {})
        updated_results["reversal"] = reversal_details
        now = datetime.now(UTC)
        async with self.db.write_session() as session:
            updated = await DefenceRepository.update_defence(
                session,
                defence_id,
                status="deactivated",
                results=updated_results,
                reversal_verified=reversal_ok,
                deactivated_at=now,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="defence.deactivate",
                target=defence_id,
                outcome="ok" if reversal_ok else "partial",
                details={"kind": rec.kind, "reversal_verified": reversal_ok, "reason": reason},
            )
            ev = await self.bus.stage_in_tx(
                session,
                event_type="defence.deactivated",
                payload={
                    "defence_id": defence_id,
                    "kind": rec.kind,
                    "origin": rec.origin,
                    "reversal_verified": reversal_ok,
                    "reason": reason,
                },
                source="defenses.service",
                mode=Mode.REAL,
                severity=EventSeverity.NOTICE,
                run_id=rec.run_id,
                phase=rec.phase,
                subject=SubjectRef(
                    deployment_id=rec.deployment_id,
                    node_id=rec.target_node_ids[0] if rec.target_node_ids else None,
                ),
            )
        self.bus.fanout(ev)
        assert updated is not None
        return self._serialize_defence(updated)

    async def deactivate_all_active(self, *, actor: str = "system.shutdown") -> int:
        ids = list(self._active.keys())
        count = 0
        for did in ids:
            with contextlib.suppress(Exception):
                await self.deactivate_defence(did, actor=actor, reason=actor)
                count += 1
        return count

    # --- Configuration Audit, Drift Detection & Relay Health ---

    async def run_config_audit(
        self,
        *,
        deployment_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Audit generated torrcs, live GETCONF drift, binary hashes, and downgrade heuristics.

        Emits `defence.config_drift_detected` on the EventBus for every detected drift finding.
        """
        state = self.tor_manager.get_active(deployment_id)
        if state is None:
            raise NotFoundError("active_deployment", deployment_id or "active")

        overrides = self._active_tor_overrides_for_deployment(state.deployment_id)
        report = await run_deployment_config_audit(
            state,
            settings=self.settings,
            active_defence_overrides=overrides,
        )

        emitted_events: list[Any] = []
        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="defence.config_audit",
                target=state.deployment_id,
                outcome="ok" if report["passed"] else "drift_or_issue",
                details={
                    "drift_count": report["drift_count"],
                    "security_error_count": report["security_error_count"],
                    "binary_mismatch_count": report["binary_mismatch_count"],
                },
            )
            for finding in report["drift_findings"]:
                ev = await self.bus.stage_in_tx(
                    session,
                    event_type="defence.config_drift_detected",
                    payload={
                        "deployment_id": state.deployment_id,
                        **finding,
                    },
                    source=str(finding.get("source") or "defenses.audit"),
                    mode=Mode.REAL,
                    severity=EventSeverity.WARNING,
                    topology_id=state.topology.id,
                    topology_version=state.revision,
                    subject=SubjectRef(
                        deployment_id=state.deployment_id,
                        node_id=str(finding.get("node_id") or "") or None,
                    ),
                )
                emitted_events.append(ev)
        for ev in emitted_events:
            self.bus.fanout(ev)
        return report

    async def get_relay_health(self, *, deployment_id: str | None = None) -> dict[str, Any]:
        state = self.tor_manager.get_active(deployment_id)
        if state is None:
            if deployment_id is not None:
                raise NotFoundError("active_deployment", deployment_id)
            return {
                "deployment_id": None,
                "measured_at": datetime.now(UTC).isoformat(),
                "formula": {
                    "expression": (
                        "40 * alive + 30 * control_responsive + 20 * (bootstrap_pct / 100) "
                        "+ 10 * max(0, 1 - min(log_warnings, 10) / 10)"
                    ),
                    "note": "No active Tor deployment currently running.",
                },
                "nodes": [],
                "count": 0,
                "mode": "real",
            }
        return await compute_relay_health_scores(state)

    # --- S29 Attack-versus-Defence Comparison Engine ---

    async def run_comparison(
        self,
        *,
        template_kind: ComparisonTemplateKind,
        deployment_id: str | None = None,
        repetitions: int = 5,
        seed: int = 42,
        include_defence_only: bool = True,
        target_node_id: str | None = None,
        client_node_id: str | None = None,
        config: dict[str, Any] | None = None,
        hypothesis: dict[str, Any] | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Run a phased Attack-vs-Defence comparison (S29) across R seeded repetitions."""
        state = self.tor_manager.get_active(deployment_id)
        if state is None:
            raise NotFoundError("active_deployment", deployment_id or "active")

        tmpl = next((t for t in COMPARISON_TEMPLATES if t["template_kind"] == template_kind), None)
        if tmpl is None:
            raise OnyxError(
                "UNKNOWN_TEMPLATE",
                f"Unknown comparison template '{template_kind}'.",
                http_status=422,
            )

        if tmpl["requires_namespaced"] and (state.tor_backend != "namespaced" or state.ns_plan is None):
            raise CapabilityUnavailableError(
                "traffic_emulation",
                f"Comparison template '{template_kind}' requires a namespaced deployment with onyx-labd.",
                "Deploy a namespaced topology (e.g. lab-min-ns) with onyx-labd running.",
            )

        cfg = dict(config or {})
        trials_per_rep = max(2, min(12, int(cfg.get("trials_per_rep", 3))))
        resolved_client = client_node_id or self._default_client_node_id(state)
        if resolved_client is None:
            raise OnyxError("NO_TOR_CLIENT", "No Tor client available in active deployment.", http_status=409)

        # Pick target relay: prefer an active guard currently used by client circuits for S22/S23!
        resolved_target = target_node_id or self._select_active_relay_target(state, resolved_client)
        if resolved_target is None:
            raise OnyxError(
                "NO_RELAY_TARGET",
                "No relay node available in active deployment.",
                http_status=409,
            )

        hyp_cfg = {**tmpl["default_hypothesis"], **(hypothesis or {})}
        warnings: list[str] = []
        if repetitions < MIN_RECOMMENDED_REPETITIONS:
            warnings.append(
                f"Repetitions R={repetitions} is below the recommended minimum R >= "
                f"{MIN_RECOMMENDED_REPETITIONS} (DEFENCE_LABORATORY.md §3); conclusion will be "
                "forced to 'inconclusive'."
            )

        phases = ["baseline", "attack", "attack_defence"]
        if include_defence_only:
            phases.append("defence_only")

        phase_samples: dict[str, list[dict[str, Any]]] = {p: [] for p in phases}
        started_at = datetime.now(UTC)
        comparison_id = generate_prefixed_id("cmp")

        for rep_idx in range(repetitions):
            rep_seed = seed + rep_idx
            # Re-check active guard each repetition when target was not explicitly pinned
            rep_target = (
                target_node_id
                if target_node_id is not None
                else (self._select_active_relay_target(state, resolved_client) or resolved_target)
            )
            for phase_name in phases:
                sample = await self._execute_comparison_phase(
                    state,
                    template_kind=template_kind,
                    phase_name=phase_name,
                    rep_index=rep_idx,
                    rep_seed=rep_seed,
                    client_node_id=resolved_client,
                    target_node_id=rep_target,
                    trials=trials_per_rep,
                    cfg=cfg,
                    actor=actor,
                )
                phase_samples[phase_name].append(sample)

        # Aggregate metrics across repetitions
        metric_keys = ["failure_rate_pct", "ttfb_mean_ms", "ttfb_std_ms", "wire_bytes_delta"]
        phase_summaries: dict[str, dict[str, Any]] = {}
        for phase_name in phases:
            phase_summaries[phase_name] = {}
            for m_key in metric_keys:
                vals = [
                    float(s[m_key])
                    for s in phase_samples[phase_name]
                    if s.get(m_key) is not None
                ]
                phase_summaries[phase_name][m_key] = summarize_series(
                    vals,
                    seed=seed + hash(f"{phase_name}:{m_key}") % 10_000,
                    n_resamples=2000,
                )

        # Compute pairwise comparisons: attack vs baseline, attack_defence vs attack, defence_only vs baseline
        pair_defs: list[tuple[str, str, str]] = [
            ("attack_vs_baseline", "baseline", "attack"),
            ("attack_defence_vs_attack", "attack", "attack_defence"),
        ]
        if include_defence_only:
            pair_defs.append(("defence_only_vs_baseline", "baseline", "defence_only"))

        pairwise_stats: dict[str, dict[str, Any]] = {}
        for pair_key, pa, pb in pair_defs:
            pairwise_stats[pair_key] = {}
            for m_key in metric_keys:
                vals_a = [float(s[m_key]) for s in phase_samples[pa] if s.get(m_key) is not None]
                vals_b = [float(s[m_key]) for s in phase_samples[pb] if s.get(m_key) is not None]
                pairwise_stats[pair_key][m_key] = compare_phase_samples(
                    vals_a,
                    vals_b,
                    seed=seed + hash(f"{pair_key}:{m_key}") % 10_000,
                    n_resamples=2000,
                    alpha=float(hyp_cfg.get("alpha", 0.05)),
                )

        # Build trade-off table ("security metric vs cost")
        tradeoff_rows: list[dict[str, Any]] = []
        for phase_name in phases:
            summ = phase_summaries[phase_name]
            tradeoff_rows.append(
                {
                    "phase": phase_name,
                    "repetitions": len(phase_samples[phase_name]),
                    "failure_rate_pct_mean": summ["failure_rate_pct"]["mean"],
                    "failure_rate_pct_ci_95": summ["failure_rate_pct"]["mean_ci_95"],
                    "ttfb_mean_ms": summ["ttfb_mean_ms"]["mean"],
                    "ttfb_ci_95": summ["ttfb_mean_ms"]["mean_ci_95"],
                    "ttfb_std_ms": summ["ttfb_std_ms"]["mean"],
                    "wire_bytes_delta_mean": summ["wire_bytes_delta"]["mean"],
                    "wire_bytes_delta_ci_95": summ["wire_bytes_delta"]["mean_ci_95"],
                }
            )

        # Pre-set hypothesis evaluation on `attack_defence_vs_attack`
        h_metric = str(hyp_cfg.get("metric", tmpl["primary_metric"]))
        if h_metric not in pairwise_stats["attack_defence_vs_attack"]:
            h_metric = "failure_rate_pct"
        conclusion = evaluate_hypothesis(
            metric=h_metric,
            direction=str(hyp_cfg.get("direction", "decrease")),  # type: ignore[arg-type]
            min_effect_delta=float(hyp_cfg.get("min_effect_delta", 5.0)),
            alpha=float(hyp_cfg.get("alpha", 0.05)),
            repetitions=repetitions,
            comparison=pairwise_stats["attack_defence_vs_attack"][h_metric],
            statement=str(hyp_cfg.get("statement", "")),
        )

        limitations = [
            "Results reflect the private ONYX TestingTorNetwork laboratory only and cannot be "
            "extrapolated to the public Tor network.",
            "Phase summaries are derived from real lab measurements; effect-size conclusions are "
            "statistical inferences (`INFERRED`) evaluated strictly against pre-set thresholds.",
            "ONYX-implemented cover traffic and kernel tc shaping are not built-in Tor features.",
        ]

        ended_at = datetime.now(UTC)
        async with self.db.write_session() as session:
            # Record provenance-tagged inferred summary measurement for the primary delta
            obs_delta = conclusion.get("observed_delta_mean")
            if isinstance(obs_delta, (int, float)):
                await MeasurementRepository.record(
                    session,
                    writer=ANALYTICS_WRITER,
                    metric=f"s29_delta_{h_metric}",
                    value=float(obs_delta),
                    unit="%" if "pct" in h_metric else ("bytes" if "bytes" in h_metric else "ms"),
                    mode=Mode.INFERRED,
                    source="defenses.comparison",
                    method=f"s29:{template_kind}:R={repetitions}",
                    conditions_emulated=True,
                    deployment_id=state.deployment_id,
                    subject={"deployment_id": state.deployment_id, "node_id": resolved_target},
                )
            rec = await DefenceRepository.create_comparison(
                session,
                comparison_id=comparison_id,
                deployment_id=state.deployment_id,
                scenario_id="S29",
                template_kind=template_kind,
                name=tmpl["name"],
                hypothesis=hyp_cfg,
                repetitions=repetitions,
                seed=seed,
                include_defence_only=include_defence_only,
                config={
                    "target_node_id": resolved_target,
                    "client_node_id": resolved_client,
                    "trials_per_rep": trials_per_rep,
                    **cfg,
                },
                status="completed",
                mode="inferred",
                phase_samples=phase_samples,
                phase_summaries=phase_summaries,
                pairwise_stats=pairwise_stats,
                tradeoff_rows=tradeoff_rows,
                conclusion=conclusion,
                warnings=warnings,
                limitations=limitations,
                started_at=started_at,
                ended_at=ended_at,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="defence.run_comparison",
                target=f"{state.deployment_id}:{comparison_id}",
                outcome="ok",
                details={
                    "template_kind": template_kind,
                    "repetitions": repetitions,
                    "verdict": conclusion["verdict"],
                },
            )
            ev = await self.bus.stage_in_tx(
                session,
                event_type="defence.comparison_completed",
                payload={
                    "comparison_id": comparison_id,
                    "template_kind": template_kind,
                    "repetitions": repetitions,
                    "verdict": conclusion["verdict"],
                    "metric": h_metric,
                    "observed_delta_mean": conclusion.get("observed_delta_mean"),
                    "p_value": conclusion.get("p_value"),
                },
                source="defenses.comparison",
                mode=Mode.INFERRED,
                severity=EventSeverity.NOTICE,
                topology_id=state.topology.id,
                topology_version=state.revision,
                subject=SubjectRef(deployment_id=state.deployment_id, node_id=resolved_target),
            )
        self.bus.fanout(ev)
        return self._serialize_comparison(rec)

    def _select_active_relay_target(self, state: LiveDeploymentState, client_node_id: str) -> str | None:
        """Pick the guard relay currently carrying `client_node_id`'s active exit streams."""
        # 1. Prefer the guard of the most recently succeeded stream on this client
        recent_streams = sorted(
            (
                s
                for s in state.registry.streams.values()
                if s.controller_node_id == client_node_id and s.circuit_id
            ),
            key=lambda s: s.updated_at,
            reverse=True,
        )
        for st in recent_streams:
            circ = state.registry.circuits.get(st.circuit_id or "")
            if circ is not None and circ.status == "built" and circ.path:
                first_id = circ.path[0].get("node_id")
                if (
                    isinstance(first_id, str)
                    and first_id in state.plans
                    and state.plans[first_id].node.kind == NodeKind.GUARD
                ):
                    return first_id

        # 2. Fallback: most recently built GENERAL circuit's guard
        built_circs = sorted(
            (
                c
                for c in state.registry.circuits.values()
                if c.controller_node_id == client_node_id and c.status == "built" and c.path
            ),
            key=lambda c: (
                1 if (c.purpose or "").upper() == "GENERAL" else 0,
                c.built_at or c.created_at,
            ),
            reverse=True,
        )
        for circ in built_circs:
            first_id = circ.path[0].get("node_id")
            if (
                isinstance(first_id, str)
                and first_id in state.plans
                and state.plans[first_id].node.kind == NodeKind.GUARD
            ):
                return first_id

        for plan in state.plans.values():
            if plan.node.kind == NodeKind.GUARD:
                return plan.node.id
        for plan in state.plans.values():
            if plan.node.kind in (NodeKind.MIDDLE, NodeKind.EXIT):
                return plan.node.id
        return None

    async def _execute_comparison_phase(
        self,
        state: LiveDeploymentState,
        *,
        template_kind: ComparisonTemplateKind,
        phase_name: str,
        rep_index: int,
        rep_seed: int,
        client_node_id: str,
        target_node_id: str,
        trials: int,
        cfg: dict[str, Any],
        actor: str,
    ) -> dict[str, Any]:
        """Run one isolated repetition phase (baseline / attack / attack_defence / defence_only)."""
        attack_active = phase_name in ("attack", "attack_defence")
        defence_active = phase_name in ("attack_defence", "defence_only")

        drop_id = f"cmpdrop_{rep_index}_{phase_name[:3]}"
        iso_id = f"cmpiso_{rep_index}_{phase_name[:3]}"
        target_np = state.ns_plan.nodes.get(target_node_id) if state.ns_plan else None
        client_np = state.ns_plan.nodes.get(client_node_id) if state.ns_plan else None
        cplan = state.plans.get(client_node_id)
        srv_id = self._default_server_node_id(state)

        cover_proc_id: str | None = None
        cover_task: asyncio.Task[None] | None = None
        cover_stop = asyncio.Event()
        loadgen_proc_id: str | None = None
        applied_dos_prev: dict[str, list[str]] | None = None
        shaping_applied = False
        drop_applied = False
        iso_applied = False

        try:
            # --- Activate Attack component for this phase ---
            if attack_active:
                if template_kind == "s22_selective_drop_vs_isolation" and target_np is not None:
                    drop_prob = float(cfg.get("drop_probability", 0.70))
                    await self.labd_client.fw_selective_drop(
                        deployment_id=state.deployment_id,
                        ns=target_np.ns_name,
                        drop_id=drop_id,
                        drop_probability=drop_prob,
                        direction="both",
                    )
                    drop_applied = True
                elif (
                    template_kind == "s23_exhaustion_vs_dos_defense"
                    and target_np is not None
                    and client_np is not None
                ):
                    tplan = state.plans.get(target_node_id)
                    if tplan and tplan.or_port:
                        loadgen_proc_id = f"{state.deployment_id}:cmplg_{rep_index}_{phase_name[:3]}"
                        await self.labd_client.proc_spawn(
                            {
                                "deployment_id": state.deployment_id,
                                "proc_id": loadgen_proc_id,
                                "kind": "onyx-loadgen",
                                "ns": client_np.ns_name,
                                "loadgen_config": {
                                    "mode": "connection_exhaustion",
                                    "target_host": tplan.address,
                                    "target_port": tplan.or_port,
                                    "max_connections": min(60, int(cfg.get("load_connections", 40))),
                                    "rate_per_s": min(30.0, float(cfg.get("load_rate_per_s", 20.0))),
                                    "duration_s": 12.0,
                                },
                            }
                        )

            # --- Activate Defence component for this phase ---
            if defence_active:
                if template_kind == "s22_selective_drop_vs_isolation" and target_np is not None:
                    await self.labd_client.fw_isolate_node(
                        deployment_id=state.deployment_id,
                        ns=target_np.ns_name,
                        isolation_id=iso_id,
                    )
                    iso_applied = True
                    await self._close_client_circuits_using_node(state, target_node_id, send_newnym=True)
                    # Warm-up recovery probe so Tor completes circuit failover before steady-state trials
                    for _ in range(3):
                        warm = await self._run_tor_probe_once(
                            state,
                            client_node_id=client_node_id,
                            http_path="/payload?bytes=1024",
                            timeout_s=6.0,
                        )
                        if warm.get("ok"):
                            break
                        await asyncio.sleep(0.5)

                elif (
                    template_kind == "traffic_analysis_vs_cover_traffic"
                    and cplan is not None
                    and srv_id is not None
                ):
                    rate_rps = float(cfg.get("cover_rate_rps", 3.0))
                    payload_b = int(cfg.get("cover_payload_bytes", 16384))
                    if state.tor_backend == "namespaced" and client_np is not None:
                        cover_proc_id = f"{state.deployment_id}:cmpcov_{rep_index}_{phase_name[:3]}"
                        await self.labd_client.proc_spawn(
                            {
                                "deployment_id": state.deployment_id,
                                "proc_id": cover_proc_id,
                                "kind": "onyx-trafficgen",
                                "ns": client_np.ns_name,
                                "generator_config": {
                                    "generator_id": f"cmpcov_{rep_index}",
                                    "cover_mode": True,
                                    "transport": "http",
                                    "path": "tor_socks",
                                    "pattern": "constant_rate",
                                    "rate_rps": rate_rps,
                                    "payload_bytes": payload_b,
                                    "duration_s": 20.0,
                                    "seed": rep_seed,
                                    "target_host": state.server_hosts.get(srv_id, "127.0.0.1"),
                                    "target_port": state.server_ports[srv_id],
                                    "socks_host": cplan.address,
                                    "socks_port": cplan.socks_port,
                                },
                            }
                        )
                    else:
                        async def _cov_bg() -> None:
                            while not cover_stop.is_set():
                                await self._run_tor_probe_once(
                                    state,
                                    client_node_id=client_node_id,
                                    http_path=f"/payload?bytes={payload_b}",
                                    timeout_s=6.0,
                                )
                                try:
                                    await asyncio.wait_for(cover_stop.wait(), timeout=1.0 / rate_rps)
                                except TimeoutError:
                                    pass

                        cover_task = asyncio.create_task(_cov_bg())
                    await asyncio.sleep(0.4)

                elif template_kind == "traffic_analysis_vs_shaping" and client_np is not None:
                    delay_ms = float(cfg.get("shaping_delay_ms", 25.0))
                    jitter_ms = float(cfg.get("shaping_jitter_ms", 10.0))
                    rate_kbit = int(cfg.get("shaping_rate_kbit", 2000))
                    await self.labd_client.tc_apply(
                        client_np.ns_name,
                        client_np.veth_node,
                        NetemSpec(delay_ms=delay_ms, jitter_ms=jitter_ms, rate_kbit=rate_kbit),
                    )
                    shaping_applied = True

                elif template_kind == "s23_exhaustion_vs_dos_defense":
                    ctrl = state.controllers.get(target_node_id)
                    if ctrl is not None and ctrl.connected:
                        applied_dos_prev = await ctrl.get_conf(
                            ["DoSConnectionEnabled", "DoSCircuitCreationEnabled"]
                        )
                        await ctrl.set_conf(
                            {"DoSConnectionEnabled": "1", "DoSCircuitCreationEnabled": "1"}
                        )

            # --- Measure real phase observables ---
            w0, _ = await self._read_node_wire_bytes(state, client_node_id)
            is_s22_unprotected = (
                template_kind == "s22_selective_drop_vs_isolation"
                and attack_active
                and not defence_active
            )
            probe_timeout = 3.5 if is_s22_unprotected else 8.0
            batch = await self._run_tor_probe_batch(
                state,
                client_node_id=client_node_id,
                trials=trials,
                http_path="/payload?bytes=4096",
                timeout_s=probe_timeout,
            )
            if template_kind == "traffic_analysis_vs_cover_traffic":
                await asyncio.sleep(1.0)
            w1, _ = await self._read_node_wire_bytes(state, client_node_id)
            wire_delta = max(0, w1 - w0)

            return {
                "repetition": rep_index + 1,
                "seed": rep_seed,
                "phase": phase_name,
                "target_node_id": target_node_id,
                "trials": batch["trials"],
                "failures": batch["failures"],
                "failure_rate_pct": batch["failure_rate_pct"],
                "ttfb_mean_ms": batch["ttfb_mean_ms"],
                "ttfb_std_ms": batch["ttfb_std_ms"],
                "wire_bytes_delta": wire_delta,
                "mode": "real",
            }
        finally:
            # Strictly revert all phase-scoped actions before next phase/repetition
            if cover_task is not None:
                cover_stop.set()
                cover_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await cover_task
            if cover_proc_id is not None:
                with contextlib.suppress(Exception):
                    await self.labd_client.proc_stop(cover_proc_id, timeout_s=2.0)
            if loadgen_proc_id is not None:
                with contextlib.suppress(Exception):
                    await self.labd_client.proc_stop(loadgen_proc_id, timeout_s=2.0)
            if shaping_applied and client_np is not None:
                with contextlib.suppress(Exception):
                    await self.labd_client.tc_clear(client_np.ns_name, client_np.veth_node)
            if iso_applied and target_np is not None:
                with contextlib.suppress(Exception):
                    await self.labd_client.fw_unisolate_node(target_np.ns_name, iso_id)
            if drop_applied and target_np is not None:
                with contextlib.suppress(Exception):
                    await self.labd_client.fw_clear_selective_drop(target_np.ns_name, drop_id)
            if applied_dos_prev is not None:
                ctrl = state.controllers.get(target_node_id)
                if ctrl is not None and ctrl.connected:
                    with contextlib.suppress(Exception):
                        to_reset = [k for k, v in applied_dos_prev.items() if not v]
                        to_set = {k: v[-1] for k, v in applied_dos_prev.items() if v}
                        if to_set:
                            await ctrl.set_conf(to_set)
                        if to_reset:
                            await ctrl.reset_conf(to_reset)
            _ = actor
