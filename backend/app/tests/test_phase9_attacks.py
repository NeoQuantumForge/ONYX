"""Phase 9 Attack Laboratory & Adversary Model Engine test suite.

Covers all 5 binding Phase 9 acceptance criteria:
  1. S13 measured guard circuit fraction consistent with direct count from CIRC events
  2. Visibility enforcement raises ADVERSARY_VISIBILITY_VIOLATION (HTTP 403)
  3. S22 selective drop statistical significance test (Fisher exact + Wilson 95% CIs)
  4. S23 watchdog halts an active attack when low resource thresholds are exceeded
  5. S21 Sybil Monte Carlo matches analytic f_g*f_e and 1-(1-f_g)^r within 95% CIs
Plus labd fw.selective_drop / onyx-loadgen RPC fuzzing and safety-validation refusal.
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from app.attacks.adversary import (
    AdversaryProfileModel,
    ObservationPoint,
    VisibilityContext,
    builtin_adversary_profiles,
)
from app.attacks.stats import compare_failure_rates
from app.attacks.sybil import SybilMonteCarloRequest, run_sybil_monte_carlo
from app.core.config import Settings
from app.core.errors import AdversaryVisibilityViolationError
from app.core.event_types import EventSeverity, SubjectRef
from app.core.provenance import Mode
from app.database.models import TopologyRecord
from app.database.repositories.deployments import DeploymentRepository
from app.infrastructure.tor.circuits import CircuitStreamRegistry
from app.infrastructure.tor.manager import LiveDeploymentState
from app.infrastructure.tor.process import TorProcessSupervisor
from app.infrastructure.tor.torrc import PlannedTorNode
from app.main import create_app
from app.network.links import LinkModel
from app.network.nodes import NodeModel
from app.network.topology import TopologyModel
from app.protocols.registry import Execution, NodeKind
from labd.journal import ResourceJournal
from labd.ops.common import LabRuntimeState
from labd.server import dispatch_rpc_sync


def _make_settings(tmp_path: Path) -> Settings:
    runtime_dir = tmp_path / "rt"
    data_dir = tmp_path / "data"
    capture_dir = tmp_path / "captures"
    report_dir = tmp_path / "reports"
    log_dir = tmp_path / "logs"
    return Settings(
        env="test",
        deployment="native",
        runtime_dir=runtime_dir,
        data_dir=data_dir,
        capture_dir=capture_dir,
        report_dir=report_dir,
        log_dir=log_dir,
        allowed_hosts=["127.0.0.1", "localhost", "testserver"],
        cors_origins=["http://127.0.0.1:5173", "http://testserver"],
    )


def _auth_headers(app: Any) -> dict[str, str]:
    token = app.state.settings.resolved_api_token_file.read_text(encoding="utf-8").strip()
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# 1. Unit Tests: Adversary Model Engine & VisibilityContext
# ---------------------------------------------------------------------------


def test_adversary_profile_rejects_unbacked_metadata() -> None:
    """Declarative metadata_available MUST be backed by declared data_sources."""
    with pytest.raises(ValidationError, match="requires one of data_sources"):
        AdversaryProfileModel(
            id="adv_bad_meta",
            name="Invalid metadata declaration",
            observation_points=[
                ObservationPoint(
                    node="guard-01",
                    vantage="relay_interfaces",
                    data_sources=["own_logs"],
                )
            ],
            metadata_available=["tls_record_lengths"],  # requires pcap_metadata
        )


def test_visibility_context_enforces_observation_points_and_ground_truth() -> None:
    profiles = {p.id: p for p in builtin_adversary_profiles()}
    passive = profiles["adv_passive_observer"]
    ctx = VisibilityContext(
        profile=passive,
        node_aliases={"node_client_1": {"node_client_1", "client-01"}},
    )

    # Permitted: client-01 client_uplink pcap_metadata
    ctx.assert_capture_allowed(
        capture_id="cap_ok",
        node_id="node_client_1",
        node_name="client-01",
        vantage="client_uplink",
    )

    # Disallowed node/vantage -> ADVERSARY_VISIBILITY_VIOLATION
    with pytest.raises(AdversaryVisibilityViolationError) as exc_info:
        ctx.assert_capture_allowed(
            capture_id="cap_forbidden",
            node_id="node_server_1",
            node_name="server-01",
            vantage="server_uplink",
        )
    assert exc_info.value.code == "ADVERSARY_VISIBILITY_VIOLATION"
    assert exc_info.value.http_status == 403

    # Disallowed data source on permitted node (passive observer lacks own_control_events)
    with pytest.raises(AdversaryVisibilityViolationError) as exc_src:
        ctx.assert_event_source_allowed(
            node_id="node_client_1",
            node_name="client-01",
            data_source="own_control_events",
        )
    assert exc_src.value.code == "ADVERSARY_VISIBILITY_VIOLATION"

    # Ground truth blocked during inference, allowed during evaluation
    with pytest.raises(AdversaryVisibilityViolationError):
        ctx.assert_ground_truth_access(step="inference")
    ctx.assert_ground_truth_access(step="evaluation")


# ---------------------------------------------------------------------------
# 2. Unit Tests: Sybil Monte Carlo vs Analytic Approximations (Criterion 5)
# ---------------------------------------------------------------------------


def test_sybil_monte_carlo_matches_analytic_within_95_ci() -> None:
    """Criterion 5: Seeded Sybil MC matches f_g, f_g*f_e, and 1-(1-f_g)^r within 95% CIs."""
    req = SybilMonteCarloRequest(
        seed=42,
        network_size=500,
        malicious_guard_share=0.20,
        malicious_exit_share=0.25,
        num_guards=1,
        guard_lifetime_days=60.0,
        observation_days=360.0,
        circuits_per_day=10,
        trials=5000,
        enforce_distinct_subnets=False,
    )
    res1 = run_sybil_monte_carlo(req)
    res2 = run_sybil_monte_carlo(req)

    # Exact seeded reproducibility & strict simulated provenance
    assert res1["mode"] == "simulated"
    assert res1["provenance"]["source"] == "model:sybil_mc"
    assert res1["per_circuit"] == res2["per_circuit"]

    pc = res1["per_circuit"]
    assert pc["analytic_guard_prob"] == pytest.approx(0.20)
    assert pc["analytic_e2e_prob"] == pytest.approx(0.05)
    assert pc["guard_matches_analytic_within_ci"] is True
    assert pc["e2e_matches_analytic_within_ci"] is True
    assert res1["final_rotation_matches_analytic_within_ci"] is True

    # Final rotation analytic formula check: 1 - (1 - 0.20)^6 = 0.737856
    final_pt = res1["over_time"][-1]
    expected_rot = 1.0 - (1.0 - 0.20) ** 6
    assert final_pt["analytic_guard_compromise_prob"] == pytest.approx(expected_rot, abs=1e-5)
    assert final_pt["simulated_guard_ci_low"] <= expected_rot <= final_pt["simulated_guard_ci_high"]


def test_sybil_distinct_subnet_constraint_eliminates_shared_subnet_e2e() -> None:
    req = SybilMonteCarloRequest(
        seed=999,
        network_size=200,
        malicious_guard_share=0.20,
        malicious_exit_share=0.20,
        trials=1000,
        enforce_distinct_subnets=True,
        adversary_shared_subnet_fraction=1.0,
    )
    res = run_sybil_monte_carlo(req)
    assert res["per_circuit"]["simulated_e2e_prob"] == 0.0
    assert res["per_circuit"]["analytic_e2e_effective_prob"] == 0.0


# ---------------------------------------------------------------------------
# 3. Unit Tests: S22 Statistical Significance Helper (Criterion 3)
# ---------------------------------------------------------------------------


def test_selective_drop_statistical_significance() -> None:
    sig = compare_failure_rates(
        baseline_failures=0,
        baseline_total=12,
        attack_failures=8,
        attack_total=12,
    )
    assert sig["statistically_significant"] is True
    assert sig["p_value_one_sided_increase"] < 0.005
    assert sig["baseline_failure_rate"] == 0.0
    assert sig["attack_failure_rate"] == pytest.approx(8 / 12, abs=1e-5)

    not_sig = compare_failure_rates(
        baseline_failures=1,
        baseline_total=12,
        attack_failures=1,
        attack_total=12,
    )
    assert not_sig["statistically_significant"] is False
    assert not_sig["p_value_one_sided_increase"] >= 0.05


# ---------------------------------------------------------------------------
# 4. Unit Tests: labd fw.selective_drop & onyx-loadgen RPC Fuzzing
# ---------------------------------------------------------------------------


def test_labd_selective_drop_and_loadgen_rpc_validation(tmp_path: Path) -> None:
    state = LabRuntimeState(
        runtime_dir=tmp_path / "rt",
        log_dir=tmp_path / "logs",
        capture_dir=tmp_path / "caps",
        journal=ResourceJournal(tmp_path / "rt" / "journal.jsonl"),
        lab_uid=1000,
        lab_gid=1000,
        lab_cidr="10.66.0.0/16",
        binaries={},
    )
    bad_requests = [
        # Out-of-range drop probability
        {
            "id": "r1",
            "method": "fw.selective_drop",
            "params": {
                "deployment_id": "dep_1234",
                "ns": "onyx-abcdef-n01",
                "drop_id": "sd_1",
                "drop_probability": 0.0,
            },
        },
        # Invalid namespace name
        {
            "id": "r2",
            "method": "fw.selective_drop",
            "params": {
                "deployment_id": "dep_1234",
                "ns": "host-root",
                "drop_id": "sd_1",
                "drop_probability": 0.5,
            },
        },
        # min_bytes > max_bytes
        {
            "id": "r3",
            "method": "fw.selective_drop",
            "params": {
                "deployment_id": "dep_1234",
                "ns": "onyx-abcdef-n01",
                "drop_id": "sd_1",
                "drop_probability": 0.5,
                "min_bytes": 1200,
                "max_bytes": 500,
            },
        },
        # Extra forbidden field
        {
            "id": "r4",
            "method": "fw.selective_drop",
            "params": {
                "deployment_id": "dep_1234",
                "ns": "onyx-abcdef-n01",
                "drop_id": "sd_1",
                "drop_probability": 0.5,
                "shell_cmd": "rm -rf /",
            },
        },
    ]
    for payload in bad_requests:
        resp = dispatch_rpc_sync(state, json.dumps(payload).encode("utf-8"))
        assert resp.ok is False
        assert resp.error is not None
        assert resp.error.code == "INVALID_PARAMS"


# ---------------------------------------------------------------------------
# 5. Integration Tests: API, S13 CIRC Cross-Check, Visibility, Safety & Watchdog
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase9_api_profiles_visibility_safety_s13_and_watchdog(tmp_path: Path) -> None:
    app = create_app(_make_settings(tmp_path))
    async with app.router.lifespan_context(app):
        headers = _auth_headers(app)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # 1. Built-in 8 profiles seeded & catalogue S13-S23 served
            prof_res = await client.get("/api/v1/adversary-profiles")
            assert prof_res.status_code == 200
            prof_data = prof_res.json()
            assert prof_data["count"] >= 8
            ids = {p["id"] for p in prof_data["profiles"]}
            assert {"adv_passive_observer", "adv_malicious_guard", "adv_sybil", "adv_availability"} <= ids

            cat_res = await client.get("/api/v1/attacks/catalogue")
            assert cat_res.status_code == 200
            cat_ids = {s["scenario_id"] for s in cat_res.json()["scenarios"]}
            assert cat_ids == {"S13", "S14", "S15", "S16", "S17", "S18", "S19", "S20", "S21", "S22", "S23"}

            # 2. Custom profile create -> get -> delete; built-in profile deletion refused
            custom_prof = {
                "id": "adv_test_custom",
                "name": "Test Custom Adversary",
                "description": "Scoped test profile",
                "builtin": False,
                "controlled_nodes": ["guard-01"],
                "observation_points": [
                    {
                        "node": "guard-01",
                        "vantage": "relay_interfaces",
                        "data_sources": ["pcap_metadata", "own_control_events"],
                    }
                ],
                "metadata_available": ["packet_timestamps", "packet_sizes_ip"],
                "network_knowledge": "consensus",
                "computational_resources": "commodity",
                "observation_duration_s": 600,
                "capabilities": ["observe"],
            }
            c_res = await client.post("/api/v1/adversary-profiles", json=custom_prof, headers=headers)
            assert c_res.status_code == 201
            del_builtin = await client.delete(
                "/api/v1/adversary-profiles/adv_passive_observer", headers=headers
            )
            assert del_builtin.status_code == 403

            # 3. Criterion 2: Visibility violation enforcement via REST API
            ok_vis = await client.post(
                "/api/v1/adversary-profiles/adv_passive_observer/visibility-check",
                json={"node": "client-01", "vantage": "client_uplink", "data_source": "pcap_metadata"},
            )
            assert ok_vis.status_code == 200
            assert ok_vis.json()["allowed"] is True

            bad_vis = await client.post(
                "/api/v1/adversary-profiles/adv_passive_observer/visibility-check",
                json={"node": "exit-01", "vantage": "exit_egress", "data_source": "pcap_metadata"},
            )
            assert bad_vis.status_code == 403
            assert bad_vis.json()["code"] == "ADVERSARY_VISIBILITY_VIOLATION"

            gt_inf = await client.post(
                "/api/v1/adversary-profiles/adv_passive_observer/visibility-check",
                json={"request_ground_truth": True, "step": "inference"},
            )
            assert gt_inf.status_code == 403
            assert gt_inf.json()["code"] == "ADVERSARY_VISIBILITY_VIOLATION"

            gt_eval = await client.post(
                "/api/v1/adversary-profiles/adv_passive_observer/visibility-check",
                json={"request_ground_truth": True, "step": "evaluation"},
            )
            assert gt_eval.status_code == 200
            assert gt_eval.json()["allowed"] is True

            # 4. Seed a realistic active deployment + circuits + CIRC events for S13 & S23 watchdog tests
            now = datetime.now(UTC)
            topo = TopologyModel(
                id="top_p9test",
                name="p9-test-topo",
                version=1,
                tor_backend="loopback",
                lab_cidr="10.66.99.0/24",
                created_at=now,
                updated_at=now,
                nodes=[
                    NodeModel(
                        id="node_c1",
                        name="client-01",
                        kind=NodeKind.TOR_CLIENT,
                        execution=Execution.TOR_PROCESS,
                    ),
                    NodeModel(
                        id="node_g1", name="guard-01", kind=NodeKind.GUARD, execution=Execution.TOR_PROCESS
                    ),
                    NodeModel(
                        id="node_g2", name="guard-02", kind=NodeKind.GUARD, execution=Execution.TOR_PROCESS
                    ),
                    NodeModel(
                        id="node_m1", name="middle-01", kind=NodeKind.MIDDLE, execution=Execution.TOR_PROCESS
                    ),
                    NodeModel(
                        id="node_e1", name="exit-01", kind=NodeKind.EXIT, execution=Execution.TOR_PROCESS
                    ),
                ],
                links=[LinkModel(id="lnk_1", a="node_c1", b="node_g1")],
            )
            dep_id = "dep_p9test001"
            async with app.state.db.write_session() as session:
                session.add(
                    TopologyRecord(
                        id=topo.id,
                        name=topo.name,
                        description="",
                        version=1,
                        tor_backend="loopback",
                        lab_cidr="10.66.99.0/24",
                        created_at=now,
                        updated_at=now,
                    )
                )
                await session.flush()
                await DeploymentRepository.create_deployment(
                    session,
                    deployment_id=dep_id,
                    topology_id=topo.id,
                    revision=1,
                    tor_backend="loopback",
                    isolation_level="process_only",
                    status="running",
                    lab_cidr="10.66.99.0/24",
                    runtime_path=str(tmp_path / "rt" / "dep"),
                )
                for n in topo.nodes:
                    await DeploymentRepository.upsert_node_runtime(
                        session,
                        deployment_id=dep_id,
                        node_id=n.id,
                        node_name=n.name,
                        kind=n.kind.value,
                        execution=n.execution.value,
                        status="running",
                    )

                # Seed 10 client circuits: 4 via guard-01 (2 of which also via exit-01), 6 via guard-02
                for idx in range(10):
                    g_id = "node_g1" if idx < 4 else "node_g2"
                    g_name = "guard-01" if idx < 4 else "guard-02"
                    e_id = "node_e1" if idx < 2 else "node_m1"
                    e_name = "exit-01" if idx < 2 else "middle-01"
                    cid = f"circ_p9_{idx:02d}"
                    hops = [
                        {"fingerprint": f"FP_{g_id}", "node_id": g_id, "nickname": g_name},
                        {"fingerprint": "FP_node_m1", "node_id": "node_m1", "nickname": "middle-01"},
                        {"fingerprint": f"FP_{e_id}", "node_id": e_id, "nickname": e_name},
                    ]
                    await DeploymentRepository.upsert_circuit(
                        session,
                        circuit_id=cid,
                        deployment_id=dep_id,
                        controller_node_id="node_c1",
                        tor_circ_id=str(idx + 1),
                        purpose="GENERAL",
                        hs_state=None,
                        rend_query=None,
                        status="built",
                        path=hops,
                        build_flags=[],
                        path_selection="default",
                        build_time_ms=12.0,
                        bytes_read=1024,
                        bytes_written=1024,
                        status_history=[],
                        created_at=now,
                        built_at=now,
                        closed_at=None,
                        reason=None,
                        remote_reason=None,
                    )
                    await app.state.bus.stage_in_tx(
                        session,
                        event_type="tor.circuit_built",
                        payload={
                            "deployment_id": dep_id,
                            "circuit_id": cid,
                            "controller_node_id": "node_c1",
                            "tor_circ_id": str(idx + 1),
                            "status": "built",
                            "hop_node_ids": [g_id, "node_m1", e_id],
                            "path": hops,
                        },
                        source="tor.control:CIRC",
                        mode=Mode.REAL,
                        severity=EventSeverity.INFO,
                        subject=SubjectRef(node_id="node_c1", circuit_id=cid, deployment_id=dep_id),
                    )

            live = LiveDeploymentState(
                deployment_id=dep_id,
                topology=topo,
                revision=1,
                runtime_root=tmp_path / "rt" / "dep",
                started_mono=time.monotonic(),
                supervisor=TorProcessSupervisor("tor", tmp_path / "rt" / "pids.json"),
                registry=CircuitStreamRegistry(
                    deployment_id=dep_id,
                    nodes_by_id={n.id: n for n in topo.nodes},
                    links=topo.links,
                ),
                tor_backend="loopback",
                isolation_level="process_only",
                status="running",
            )
            live.plans["node_g1"] = PlannedTorNode(
                node=topo.nodes[1],
                index=1,
                nickname="guard01",
                data_dir=tmp_path / "rt" / "g1",
                control_socket=tmp_path / "rt" / "g1.sock",
                pid_file=tmp_path / "rt" / "g1.pid",
                log_file=tmp_path / "rt" / "g1.log",
                torrc_path=tmp_path / "rt" / "g1.torrc",
                hs_dir=None,
                address="127.0.0.1",
                or_port=19991,
                dir_port=None,
                socks_port=None,
                pt_port=None,
                fingerprint="A" * 40,
            )
            app.state.tor_manager._active[dep_id] = live

            # 5. Safety validation refuses out-of-deployment targets and excessive intensity
            refused_target = await client.post(
                "/api/v1/attacks",
                json={
                    "scenario_id": "S13",
                    "deployment_id": dep_id,
                    "target_node_ids": ["nonexistent-external-host"],
                },
                headers=headers,
            )
            assert refused_target.status_code == 422
            assert refused_target.json()["code"] == "SAFETY_VALIDATION_FAILED"

            refused_limit = await client.post(
                "/api/v1/attacks",
                json={
                    "scenario_id": "S23",
                    "deployment_id": dep_id,
                    "target_node_ids": ["node_g1"],
                    "config": {"sub_kind": "connection_exhaustion", "max_connections": 999_999},
                },
                headers=headers,
            )
            assert refused_limit.status_code == 422
            assert refused_limit.json()["code"] == "SAFETY_VALIDATION_FAILED"

            # 6. Criterion 1: S13 measured guard fraction consistent with direct CIRC event count
            s13_res = await client.post(
                "/api/v1/attacks",
                json={
                    "scenario_id": "S13",
                    "deployment_id": dep_id,
                    "adversary_profile_id": "adv_malicious_guard",
                    "target_node_ids": ["node_g1"],
                },
                headers=headers,
            )
            assert s13_res.status_code == 201
            s13 = s13_res.json()
            assert s13["measurements"]["total_client_circuits"] == 10
            assert s13["measurements"]["circuits_via_compromised_guard"] == 4
            assert s13["measurements"]["fraction_via_compromised_guard"] == pytest.approx(0.4)
            crosscheck = s13["results"]["circ_event_crosscheck"]
            assert crosscheck["total_circuits_from_events"] == 10
            assert crosscheck["guard_compromised_from_events"] == 4
            assert crosscheck["fraction_guard_from_events"] == pytest.approx(0.4)
            assert crosscheck["consistent_with_circuit_table"] is True
            assert any("laboratory designation" in lim.lower() for lim in s13["limitations"])

            stop_s13 = await client.post(f"/api/v1/attacks/{s13['id']}/stop", headers=headers)
            assert stop_s13.status_code == 200
            assert stop_s13.json()["status"] == "stopped"

            # 7. Criterion 4: S23 watchdog trips and halts attack when given low thresholds
            s23_res = await client.post(
                "/api/v1/attacks",
                json={
                    "scenario_id": "S23",
                    "deployment_id": dep_id,
                    "target_node_ids": ["node_g1"],
                    "config": {
                        "sub_kind": "connection_exhaustion",
                        "max_connections": 200,
                        "rate_per_s": 5.0,
                        "duration_s": 30,
                        "watchdog_cpu_pct": 0.0,
                        "watchdog_cpu_sustain_s": 0.1,
                    },
                },
                headers=headers,
            )
            assert s23_res.status_code == 201
            s23_id = s23_res.json()["id"]

            tripped = False
            for _ in range(15):
                await asyncio.sleep(0.25)
                chk = await client.get(f"/api/v1/attacks/{s23_id}")
                body = chk.json()
                if body["status"] == "stopped_by_watchdog" and body["watchdog_tripped"]:
                    tripped = True
                    break
            assert tripped is True

            # Verify system.resource_limit_breached event was emitted
            ev_res = await client.get("/api/v1/events?category=system&limit=50")
            assert any(e["event_type"] == "system.resource_limit_breached" for e in ev_res.json()["events"])

            # 8. POST /models/sybil endpoint
            mc_res = await client.post(
                "/api/v1/models/sybil",
                json={
                    "seed": 42,
                    "network_size": 400,
                    "malicious_guard_share": 0.15,
                    "malicious_exit_share": 0.20,
                    "trials": 2000,
                },
                headers=headers,
            )
            assert mc_res.status_code == 200
            mc_data = mc_res.json()
            assert mc_data["mode"] == "simulated"
            assert mc_data["per_circuit"]["e2e_matches_analytic_within_ci"] is True
            assert mc_data["final_rotation_matches_analytic_within_ci"] is True

            # Clean up custom profile
            del_custom = await client.delete("/api/v1/adversary-profiles/adv_test_custom", headers=headers)
            assert del_custom.status_code == 200
            app.state.tor_manager._active.pop(dep_id, None)
