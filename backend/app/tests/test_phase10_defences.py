"""Unit & integration tests for Phase 10 Defence Laboratory (S24-S30, audit/drift, S29 stats)."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.database.models import DeploymentRecord, TopologyRecord
from app.defenses.audit import compute_relay_health_scores, run_deployment_config_audit
from app.defenses.stats import (
    bootstrap_ci,
    cliffs_delta,
    cohens_d,
    compare_phase_samples,
    evaluate_hypothesis,
    summarize_series,
)
from app.infrastructure.capabilities import detect_tor_pow_support
from app.infrastructure.tor.circuits import CircuitStreamRegistry
from app.infrastructure.tor.manager import LiveDeploymentState
from app.infrastructure.tor.process import TorProcessSupervisor
from app.infrastructure.tor.torrc import PlannedTorNode
from app.main import create_app
from app.network.nodes import NodeLayout, NodeModel
from app.network.topology import TopologyModel
from app.protocols.registry import Execution, NodeKind
from labd.journal import ResourceJournal
from labd.ops.common import LabRuntimeState
from labd.server import dispatch_rpc_sync


def _make_settings(tmp_path: Path) -> Settings:
    runtime = tmp_path / "runtime"
    data = tmp_path / "data"
    captures = tmp_path / "captures"
    reports = tmp_path / "reports"
    logs = tmp_path / "logs"
    for p in (runtime, data, captures, reports, logs):
        p.mkdir(parents=True, exist_ok=True)
    return Settings(
        data_dir=data,
        runtime_dir=runtime,
        capture_dir=captures,
        report_dir=reports,
        log_dir=logs,
        database_url=f"sqlite+aiosqlite:///{data / 'onyx_phase10_test.db'}",
        api_token_file=runtime / "api-token",
    )


def _auth_client(client: TestClient) -> dict[str, str]:
    token_path: Path = client.app.state.settings.resolved_api_token_file  # type: ignore[attr-defined]
    token = token_path.read_text(encoding="utf-8").strip()
    resp = client.post(
        "/api/v1/auth/exchange",
        json={"token": token},
        headers={"Origin": "http://127.0.0.1:5173"},
    )
    assert resp.status_code == 200, resp.text
    csrf = resp.json()["csrf_token"]
    return {"X-ONYX-CSRF": csrf, "Origin": "http://127.0.0.1:5173"}


# --- 1. Statistical Primitives & Hypothesis Evaluation Tests ---


def test_s29_stats_bootstrap_effect_sizes_and_reproducibility() -> None:
    baseline = [2.0, 3.0, 2.5, 3.5, 2.8, 3.1]
    attack = [82.0, 88.0, 91.0, 85.0, 95.0, 89.0]
    attack_def = [4.0, 2.0, 3.5, 5.0, 2.5, 3.0]

    s1 = summarize_series(attack, seed=42, n_resamples=1000)
    s2 = summarize_series(attack, seed=42, n_resamples=1000)
    assert s1 == s2  # exact seed reproducibility
    assert s1["n"] == 6
    assert s1["mean_ci_95"][0] <= s1["mean"] <= s1["mean_ci_95"][1]
    assert bootstrap_ci([5.0, 5.0, 5.0], seed=7) == (5.0, 5.0)

    c_delta, c_mag = cliffs_delta(attack, attack_def)
    assert c_delta == -1.0
    assert c_mag == "large"

    d = cohens_d(attack, attack_def)
    assert d is not None and d < -10.0

    cmp = compare_phase_samples(attack, attack_def, seed=42, n_resamples=1000, alpha=0.05)
    assert cmp["delta_mean"] < -80.0
    assert cmp["cliffs_delta"] == -1.0
    assert cmp["mann_whitney_p"] is not None and cmp["mann_whitney_p"] < 0.01
    assert cmp["welch_p"] is not None and cmp["welch_p"] < 0.001
    assert cmp["statistically_significant"] is True

    # Pre-set hypothesis supported when R >= 5
    verdict_ok = evaluate_hypothesis(
        metric="failure_rate_pct",
        direction="decrease",
        min_effect_delta=15.0,
        alpha=0.05,
        repetitions=6,
        comparison=cmp,
    )
    assert verdict_ok["verdict"] == "hypothesis_supported"

    # Forced inconclusive when R < 5 even if p < 0.05
    verdict_small_r = evaluate_hypothesis(
        metric="failure_rate_pct",
        direction="decrease",
        min_effect_delta=15.0,
        alpha=0.05,
        repetitions=3,
        comparison=cmp,
    )
    assert verdict_small_r["verdict"] == "inconclusive"
    assert "R=3" in verdict_small_r["summary"]

    # Opposite direction yields regression
    cmp_up = compare_phase_samples(baseline, attack, seed=42, n_resamples=1000, alpha=0.05)
    verdict_reg = evaluate_hypothesis(
        metric="failure_rate_pct",
        direction="decrease",
        min_effect_delta=15.0,
        alpha=0.05,
        repetitions=6,
        comparison=cmp_up,
    )
    assert verdict_reg["verdict"] == "regression"


# --- 2. labd Isolation RPC Schema Fuzz Tests ---


def test_labd_fw_isolation_rpc_rejects_malformed_params(tmp_path: Path) -> None:
    state = LabRuntimeState(
        runtime_dir=tmp_path / "rt",
        capture_dir=tmp_path / "cap",
        log_dir=tmp_path / "log",
        journal=ResourceJournal(tmp_path / "rt" / "journal.jsonl"),
        lab_uid=1000,
        lab_gid=1000,
        lab_cidr="10.66.0.0/16",
        binaries={},
    )
    bad_requests = [
        {
            "id": "1",
            "method": "fw.isolate_node",
            "params": {"deployment_id": "dep_1", "ns": "host-ns", "isolation_id": "iso_1"},
        },
        {
            "id": "2",
            "method": "fw.isolate_node",
            "params": {"deployment_id": "dep_1", "ns": "onyx-abcd12-n1", "isolation_id": "bad id!"},
        },
        {
            "id": "3",
            "method": "fw.isolate_node",
            "params": {
                "deployment_id": "dep_1",
                "ns": "onyx-abcd12-n1",
                "isolation_id": "iso_1",
                "extra": 1,
            },
        },
        {"id": "4", "method": "fw.unisolate_node", "params": {"ns": "../etc", "isolation_id": "iso_1"}},
        {"id": "5", "method": "fw.isolation_stats", "params": {"ns": "onyx-abcd12-n1", "isolation_id": "x"}},
        {
            "id": "6",
            "method": "proc.set_auth_approved_routers",
            "params": {"node_rel_dir": "../escape", "action": "reject", "fingerprint": "A" * 40},
        },
        {
            "id": "7",
            "method": "proc.set_auth_approved_routers",
            "params": {"node_rel_dir": "t/abc/n00", "action": "reject", "fingerprint": "NOTHEX"},
        },
    ]
    for req in bad_requests:
        resp = dispatch_rpc_sync(state, json.dumps(req).encode("utf-8"))
        assert resp.ok is False
        assert resp.error is not None
        assert resp.error.code == "INVALID_PARAMS"


# --- 3. Tor PoW Runtime Detection ---


def test_tor_pow_runtime_detection() -> None:
    supported, reason = detect_tor_pow_support("tor")
    assert isinstance(supported, bool)
    assert len(reason) > 0
    bad_supported, bad_reason = detect_tor_pow_support("nonexistent-tor-binary-xyz")
    assert bad_supported is False
    assert "not found" in bad_reason.lower()


# --- 4. Config Audit, Live GETCONF Drift Detection & Transparent Health ---


def _build_mock_deployment_state(tmp_path: Path) -> LiveDeploymentState:
    now = datetime.now(UTC)
    rt_root = tmp_path / "dep_rt"
    rt_root.mkdir(parents=True, exist_ok=True)
    da_fp = "A" * 40
    g1_fp = "B" * 40
    g2_fp = "C" * 40

    nodes = [
        NodeModel(
            id="n_da1",
            name="da-01",
            kind=NodeKind.DIR_AUTH,
            execution=Execution.TOR_PROCESS,
            config={},
            layout=NodeLayout(),
        ),
        NodeModel(
            id="n_g1",
            name="guard-01",
            kind=NodeKind.GUARD,
            execution=Execution.TOR_PROCESS,
            config={"requested_role": "guard"},
            layout=NodeLayout(),
        ),
        NodeModel(
            id="n_g2",
            name="guard-02",
            kind=NodeKind.GUARD,
            execution=Execution.TOR_PROCESS,
            config={"requested_role": "guard"},
            layout=NodeLayout(),
        ),
        NodeModel(
            id="n_c1",
            name="client-01",
            kind=NodeKind.TOR_CLIENT,
            execution=Execution.TOR_PROCESS,
            config={},
            layout=NodeLayout(),
        ),
    ]
    topo = TopologyModel(
        id="top_test",
        name="test-topo",
        description="",
        version=1,
        tor_backend="loopback",
        lab_cidr="10.66.16.0/24",
        nodes=nodes,
        links=[],
        created_at=now,
        updated_at=now,
    )
    supervisor = TorProcessSupervisor("tor", rt_root / "pids.json")
    registry = CircuitStreamRegistry(
        deployment_id="dep_test10",
        nodes_by_id={n.id: n for n in nodes},
        links=[],
    )
    state = LiveDeploymentState(
        deployment_id="dep_test10",
        topology=topo,
        revision=1,
        runtime_root=rt_root,
        started_mono=0.0,
        supervisor=supervisor,
        registry=registry,
        tor_backend="loopback",
        isolation_level="process_only",
        authority_fps={da_fp},
        status="running",
        consensus_ready=True,
    )

    sample_torrc = (
        "TestingTorNetwork 1\n"
        f"DirAuthority OnyxDA01 orport=5000 no-v2 v3ident={'1'*40} 127.0.0.1:7000 {da_fp}\n"
        "SafeLogging 1\n"
        "EnforceDistinctSubnets 0\n"
        "ClientRejectInternalAddresses 0\n"
        "UseDefaultFallbackDirs 0\n"
        "ExitPolicy reject *:*\n"
    )
    fps = {"n_da1": da_fp, "n_g1": g1_fp, "n_g2": g2_fp, "n_c1": None}
    for idx, n in enumerate(nodes):
        ndir = rt_root / f"n{idx:02d}"
        ndir.mkdir(parents=True, exist_ok=True)
        (ndir / "data").mkdir(exist_ok=True)
        torrc_path = ndir / "torrc"
        torrc_path.write_text(sample_torrc, encoding="utf-8")
        plan = PlannedTorNode(
            node=n,
            index=idx,
            nickname=f"Onyx{idx}",
            data_dir=ndir / "data",
            control_socket=ndir / "control.sock",
            pid_file=ndir / "tor.pid",
            log_file=ndir / "tor.log",
            torrc_path=torrc_path,
            hs_dir=None,
            address="127.0.0.1",
            or_port=9000 + idx if n.kind != NodeKind.TOR_CLIENT else None,
            dir_port=7000 if n.kind == NodeKind.DIR_AUTH else None,
            socks_port=9050 if n.kind == NodeKind.TOR_CLIENT else None,
            pt_port=None,
            fingerprint=fps[n.id],
        )
        state.plans[n.id] = plan
        state.torrc_texts[n.id] = sample_torrc
        state.torrc_sha256[n.id] = hashlib.sha256(sample_torrc.encode("utf-8")).hexdigest()
        state.node_status[n.id] = "running"
        state.node_bootstrap_pct[n.id] = 100
        state.node_alive[n.id] = True

    state.server_ports["n_srv1"] = 18080
    state.server_hosts["n_srv1"] = "127.0.0.1"
    return state


class _FakeTorCtrl:
    def __init__(self, conf: dict[str, list[str]]) -> None:
        self.connected = True
        self.conf = dict(conf)
        self.signals: list[str] = []
        self.closed_circuits: list[str] = []

    async def get_conf(self, keys: list[str], *, timeout_s: float = 10.0) -> dict[str, list[str]]:
        _ = timeout_s
        return {k: list(self.conf.get(k, [])) for k in keys}

    async def set_conf(self, options: dict[str, str]) -> None:
        for k, v in options.items():
            self.conf[k] = [str(v)]

    async def reset_conf(self, keys: list[str], *, timeout_s: float = 10.0) -> None:
        _ = timeout_s
        for k in keys:
            self.conf.pop(k, None)

    async def get_info(self, key: str, *, timeout_s: float = 10.0) -> str:
        _ = timeout_s
        if key == "version":
            return "0.4.9.11"
        if key == "traffic/read":
            return "4096"
        if key == "traffic/written":
            return "8192"
        if key == "ns/all":
            return ""
        return ""

    async def signal(self, sig: str) -> None:
        self.signals.append(sig)

    async def close_circuit(self, circ_id: str) -> None:
        self.closed_circuits.append(circ_id)

    async def close(self) -> None:
        self.connected = False


@pytest.mark.asyncio
async def test_config_audit_detects_live_getconf_drift_and_torrc_tampering(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path)
    state = _build_mock_deployment_state(tmp_path)
    ctrl_client = _FakeTorCtrl(
        {
            "TestingTorNetwork": ["1"],
            "SafeLogging": ["1"],
            "ConnectionPadding": ["auto"],
            "ReducedConnectionPadding": ["0"],
            "CircuitPadding": ["1"],
            "EnforceDistinctSubnets": ["0"],
            "ClientRejectInternalAddresses": ["0"],
        }
    )
    state.controllers["n_c1"] = ctrl_client  # type: ignore[assignment]

    # Clean audit passes with 0 drift
    clean = await run_deployment_config_audit(state, settings=cfg)
    assert clean["passed"] is True
    assert clean["drift_detected"] is False
    assert clean["drift_count"] == 0

    # Simulate external ControlPort SETCONF mutating ConnectionPadding -> 0
    await ctrl_client.set_conf({"ConnectionPadding": "0"})
    drifted = await run_deployment_config_audit(state, settings=cfg)
    assert drifted["passed"] is False
    assert drifted["drift_detected"] is True
    assert any(
        f["node_id"] == "n_c1" and f["option"] == "ConnectionPadding" and f["actual"] == "0"
        for f in drifted["drift_findings"]
    )

    # Intentional active defence override suppresses false-positive drift
    suppressed = await run_deployment_config_audit(
        state,
        settings=cfg,
        active_defence_overrides={"n_c1": {"ConnectionPadding": "0"}},
    )
    assert suppressed["drift_detected"] is False

    # Transparent relay health score formula check
    health = await compute_relay_health_scores(state)
    assert health["count"] == 4
    assert "40 * alive" in health["formula"]["expression"]
    c1_entry = next(n for n in health["nodes"] if n["node_id"] == "n_c1")
    assert c1_entry["inputs"]["control_responsive"] is True
    assert c1_entry["inputs"]["bootstrap_pct"] == 100


# --- 5. Full REST API Integration Tests (Catalogue, Drift Event, Isolation, Cover Traffic, S29) ---


def test_phase10_rest_api_lifecycle_drift_and_s29_comparison(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = _make_settings(tmp_path)
    app = create_app(cfg)

    with TestClient(app) as client:
        headers = _auth_client(client)

        # 1. Catalogue endpoint
        cat_resp = client.get("/api/v1/defences/catalogue")
        assert cat_resp.status_code == 200
        cat = cat_resp.json()
        assert cat["count"] == 7
        assert len(cat["comparison_templates"]) == 4
        assert isinstance(cat["tor_pow_supported"], bool)

        # Register mock active deployment on tor_manager
        state = _build_mock_deployment_state(tmp_path)
        ctrl_c1 = _FakeTorCtrl(
            {
                "TestingTorNetwork": ["1"],
                "SafeLogging": ["1"],
                "ConnectionPadding": ["auto"],
                "ReducedConnectionPadding": ["0"],
                "CircuitPadding": ["1"],
                "EnforceDistinctSubnets": ["0"],
                "ClientRejectInternalAddresses": ["0"],
            }
        )
        ctrl_da1 = _FakeTorCtrl({"TestingTorNetwork": ["1"], "SafeLogging": ["1"]})
        ctrl_g1 = _FakeTorCtrl(
            {
                "TestingTorNetwork": ["1"],
                "SafeLogging": ["1"],
                "DoSConnectionEnabled": ["auto"],
                "DoSCircuitCreationEnabled": ["auto"],
                "ExitPolicyRejectPrivate": ["0"],
            }
        )
        state.controllers["n_c1"] = ctrl_c1  # type: ignore[assignment]
        state.controllers["n_da1"] = ctrl_da1  # type: ignore[assignment]
        state.controllers["n_g1"] = ctrl_g1  # type: ignore[assignment]
        app.state.tor_manager._active[state.deployment_id] = state

        # Persist matching Topology + Deployment rows for FK integrity on node_runtime
        import asyncio

        async def _seed_db() -> None:
            now = datetime.now(UTC)
            async with app.state.db.write_session() as sess:
                sess.add(
                    TopologyRecord(
                        id=state.topology.id,
                        name=state.topology.name,
                        description="",
                        version=1,
                        tor_backend="loopback",
                        lab_cidr="10.66.16.0/24",
                        created_at=now,
                        updated_at=now,
                    )
                )
                await sess.flush()
                sess.add(
                    DeploymentRecord(
                        id=state.deployment_id,
                        topology_id=state.topology.id,
                        revision=1,
                        tor_backend="loopback",
                        isolation_level="process_only",
                        status="running",
                        lab_cidr="10.66.16.0/24",
                        runtime_path=str(state.runtime_root),
                        consensus_ready=True,
                        bootstrap_progress_pct=100,
                        started_at=now,
                        metadata_json={},
                    )
                )

        asyncio.run(_seed_db())

        # Seed mock probe responses and wire byte progression
        probe_counter = {"n": 0}
        wire_counter = {"bytes": 10000}

        async def _fake_probe_once(*args: Any, **kwargs: Any) -> dict[str, Any]:
            _ = args, kwargs
            probe_counter["n"] += 1
            wire_counter["bytes"] += 4096
            return {"ok": True, "status_code": 200, "bytes_received": 4096, "ttfb_ms": 22.5}

        async def _fake_wire_bytes(*args: Any, **kwargs: Any) -> tuple[int, str]:
            _ = args, kwargs
            return wire_counter["bytes"], "tor.control:traffic"

        monkeypatch.setattr(app.state.defence_service, "_run_tor_probe_once", _fake_probe_once)
        monkeypatch.setattr(app.state.defence_service, "_read_node_wire_bytes", _fake_wire_bytes)

        # 2. Drift detection via REST emits `defence.config_drift_detected`
        ctrl_c1.conf["SafeLogging"] = ["0"]  # Simulate unauthorized live SETCONF drift
        audit_resp = client.post(
            "/api/v1/defences/config-audit",
            json={"deployment_id": state.deployment_id},
            headers=headers,
        )
        assert audit_resp.status_code == 200, audit_resp.text
        audit = audit_resp.json()
        assert audit["drift_detected"] is True
        assert audit["drift_count"] >= 1

        ev_resp = client.get("/api/v1/events?category=defence&limit=50")
        assert ev_resp.status_code == 200
        ev_types = [e["event_type"] for e in ev_resp.json()["events"]]
        assert "defence.config_drift_detected" in ev_types
        ctrl_c1.conf["SafeLogging"] = ["1"]

        # 3. S24 Authority isolation activation & verified reversal
        iso_resp = client.post(
            "/api/v1/defences",
            json={
                "kind": "node_isolation",
                "deployment_id": state.deployment_id,
                "target_node_ids": ["n_g1"],
                "config": {"method": "authority", "consensus_timeout_s": 5.0, "recovery_window_s": 5.0},
            },
            headers=headers,
        )
        assert iso_resp.status_code == 201, iso_resp.text
        iso = iso_resp.json()
        assert iso["origin"] == "tor_native"
        assert iso["status"] == "active"
        assert iso["results"]["removed_from_new_circuits"] is True
        assert iso["measurements"]["recovery_time_ms"] is not None
        assert state.node_status["n_g1"] == "isolated"

        deact_resp = client.post(
            f"/api/v1/defences/{iso['id']}/deactivate",
            json={"reason": "test_cleanup"},
            headers=headers,
        )
        assert deact_resp.status_code == 200, deact_resp.text
        assert deact_resp.json()["status"] == "deactivated"
        assert deact_resp.json()["reversal_verified"] is True
        assert state.node_status["n_g1"] == "running"

        # 4. S25 ONYX Cover traffic produces measured positive overhead and mandatory caveat
        cov_resp = client.post(
            "/api/v1/defences",
            json={
                "kind": "cover_traffic",
                "deployment_id": state.deployment_id,
                "target_node_ids": ["n_c1"],
                "config": {
                    "pattern": "constant_rate",
                    "rate_rps": 5.0,
                    "payload_bytes": 4096,
                    "measure_window_s": 1.0,
                },
            },
            headers=headers,
        )
        assert cov_resp.status_code == 201, cov_resp.text
        cov = cov_resp.json()
        assert cov["origin"] == "onyx_implemented"
        assert cov["results"]["not_a_tor_feature"] is True
        assert cov["measurements"]["overhead_bytes"] > 0
        assert any("NOT a built-in Tor feature" in item for item in cov["limitations"])
        client.post(f"/api/v1/defences/{cov['id']}/deactivate", json={}, headers=headers)

        # 5. S29 Attack-vs-Defence Comparison (R=5) with CIs and effect sizes
        async def _fake_phase(
            _st: Any,
            *,
            template_kind: str,
            phase_name: str,
            rep_index: int,
            rep_seed: int,
            **kwargs: Any,
        ) -> dict[str, Any]:
            _ = template_kind, kwargs
            if phase_name == "baseline":
                return {
                    "repetition": rep_index + 1,
                    "seed": rep_seed,
                    "phase": phase_name,
                    "trials": 4,
                    "failures": 0,
                    "failure_rate_pct": 0.0,
                    "ttfb_mean_ms": 20.0 + rep_index,
                    "ttfb_std_ms": 2.0,
                    "wire_bytes_delta": 12000 + rep_index * 100,
                    "mode": "real",
                }
            if phase_name == "attack":
                return {
                    "repetition": rep_index + 1,
                    "seed": rep_seed,
                    "phase": phase_name,
                    "trials": 4,
                    "failures": 0,
                    "failure_rate_pct": 0.0,
                    "ttfb_mean_ms": 21.0 + rep_index,
                    "ttfb_std_ms": 2.2,
                    "wire_bytes_delta": 12500 + rep_index * 100,
                    "mode": "real",
                }
            return {
                "repetition": rep_index + 1,
                "seed": rep_seed,
                "phase": phase_name,
                "trials": 4,
                "failures": 0,
                "failure_rate_pct": 0.0,
                "ttfb_mean_ms": 26.0 + rep_index,
                "ttfb_std_ms": 1.1,
                "wire_bytes_delta": 42000 + rep_index * 200,
                "mode": "real",
            }

        monkeypatch.setattr(app.state.defence_service, "_execute_comparison_phase", _fake_phase)
        cmp_resp = client.post(
            "/api/v1/defences/comparisons",
            json={
                "template_kind": "traffic_analysis_vs_cover_traffic",
                "deployment_id": state.deployment_id,
                "repetitions": 5,
                "seed": 42,
                "include_defence_only": True,
            },
            headers=headers,
        )
        assert cmp_resp.status_code == 201, cmp_resp.text
        cmp_data = cmp_resp.json()
        assert cmp_data["repetitions"] == 5
        assert len(cmp_data["tradeoff_rows"]) == 4
        assert cmp_data["conclusion"]["verdict"] == "hypothesis_supported"
        pw = cmp_data["pairwise_stats"]["attack_defence_vs_attack"]["wire_bytes_delta"]
        assert pw["cliffs_delta"] == 1.0
        assert pw["delta_mean"] > 20000
        assert pw["delta_mean_ci_95"][0] > 0

        # Small R=2 warns & forces inconclusive
        cmp_small = client.post(
            "/api/v1/defences/comparisons",
            json={
                "template_kind": "traffic_analysis_vs_cover_traffic",
                "deployment_id": state.deployment_id,
                "repetitions": 2,
                "seed": 42,
            },
            headers=headers,
        )
        assert cmp_small.status_code == 201
        assert cmp_small.json()["conclusion"]["verdict"] == "inconclusive"
        assert len(cmp_small.json()["warnings"]) >= 1
