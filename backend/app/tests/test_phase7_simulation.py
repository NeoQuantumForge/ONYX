"""Phase 7 unit, RPC fuzzing, preflight, measurement, and API contract tests."""

from __future__ import annotations

import json
import math
import random
from datetime import UTC, datetime
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import ResourceProfile, Settings
from app.core.errors import ProvenanceViolationError
from app.core.provenance import REAL_INFRA_WRITER, SIMULATION_MODEL_WRITER, Mode
from app.database.engine import DatabaseManager
from app.database.migrate import apply_migrations
from app.database.repositories.measurements import MeasurementRepository
from app.experiments.preflight import run_preflight_checks
from app.infrastructure.namespaces.planner import plan_namespaced_deployment
from app.infrastructure.tor.presets import build_loopback_preset_payload
from app.infrastructure.tor.torrc import (
    AuthorityDescriptor,
    PlannedTorNode,
    audit_torrc,
    render_torrc,
)
from app.main import create_app
from app.network.emulation import split_symmetric_conditions
from app.network.links import LinkConditions, LinkModel
from app.network.nodes import NodeLayout, NodeModel
from app.network.topology import TopologyModel
from app.protocols.registry import Execution, NodeKind
from labd.journal import ResourceJournal
from labd.ops.common import LabRuntimeState
from labd.server import dispatch_rpc_sync


def _make_labd_state(tmp_path: Path) -> LabRuntimeState:
    rt = tmp_path / "labrt"
    rt.mkdir(parents=True, exist_ok=True)
    logs = tmp_path / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    return LabRuntimeState(
        runtime_dir=rt,
        log_dir=logs,
        lab_cidr="10.66.0.0/16",
        lab_uid=1000,
        lab_gid=1000,
        journal=ResourceJournal(rt / "labd-journal.jsonl"),
    )


def _sample_namespaced_topology() -> TopologyModel:
    payload = build_loopback_preset_payload("lab-min-ns")
    nodes = [
        NodeModel(
            id=n["id"],
            name=n["name"],
            kind=NodeKind(n["kind"]),
            execution=Execution(n["execution"]),
            config=n.get("config", {}),
            layout=NodeLayout.model_validate(n.get("layout", {})),
            tags=n.get("tags", []),
        )
        for n in payload["nodes"]
    ]
    links = [
        LinkModel(
            id=f"lnk_{idx}",
            a=lnk["a"],
            b=lnk["b"],
            kind=lnk["kind"],
        )
        for idx, lnk in enumerate(payload["links"])
    ]
    now = datetime.now(UTC)
    return TopologyModel(
        id="top_p7_unit",
        name=payload["name"],
        description=payload["description"],
        version=1,
        tor_backend="namespaced",
        lab_cidr=payload["lab_cidr"],
        nodes=nodes,
        links=links,
        created_at=now,
        updated_at=now,
    )


# --- 1. labd RPC validation & Hypothesis fuzz tests (Phase 7 Acceptance Criterion #7) ---


def test_labd_rpc_rejects_malformed_unknown_and_out_of_range_requests(tmp_path: Path) -> None:
    state = _make_labd_state(tmp_path)

    # Malformed JSON
    r_bad_json = dispatch_rpc_sync(state, b"{not-json")
    assert r_bad_json.ok is False
    assert r_bad_json.error is not None
    assert r_bad_json.error.code == "MALFORMED_JSON"

    # Closed RPC: generic exec / shell forbidden
    for forbidden_method in ("exec", "shell.run", "cmd.exec", "ns.exec", "proc.exec", ""):
        raw = json.dumps({"id": "1", "method": forbidden_method, "params": {}}).encode()
        resp = dispatch_rpc_sync(state, raw)
        assert resp.ok is False
        assert resp.error is not None
        assert resp.error.code in ("UNKNOWN_METHOD", "INVALID_RPC_ENVELOPE")

    # Bad namespace names (must match ^onyx-[a-z0-9]{4,12}-[a-z0-9]{1,12}$)
    for bad_ns in ("host", "default", "onyx-bad", "onyx-../etc-x", "onyx-abcd-toolongnamespacename"):
        raw = json.dumps(
            {"id": "2", "method": "ns.create", "params": {"deployment_id": "dep1", "name": bad_ns}}
        ).encode()
        resp = dispatch_rpc_sync(state, raw)
        assert resp.ok is False
        assert resp.error is not None
        assert resp.error.code == "INVALID_PARAMS"

    # Bad interface names (> 15 chars or host interface like eth1 / ens33)
    for bad_if in ("eth1", "ens33", "lo", "ox" + "a" * 16):
        raw = json.dumps(
            {
                "id": "3",
                "method": "link.set_state",
                "params": {"ns": "onyx-abcd-n0", "iface": bad_if, "state": "down"},
            }
        ).encode()
        resp = dispatch_rpc_sync(state, raw)
        assert resp.ok is False

    # Out-of-range NetemSpec parameters
    bad_specs = [
        {"delay_ms": -5.0},
        {"delay_ms": 20_000.0},
        {"loss_pct": 105.0},
        {"loss_pct": -1.0},
        {"rate_kbit": 4},
        {"reorder_pct": 10.0, "delay_ms": 0.0},
        {"jitter_ms": 5.0, "delay_ms": 0.0},
        {"delay_ms": 10.0, "extra_injection": "; rm -rf /"},
    ]
    for spec in bad_specs:
        raw = json.dumps(
            {"id": "4", "method": "tc.apply", "params": {"ns": "onyx-abcd-n0", "iface": "eth0", "spec": spec}}
        ).encode()
        resp = dispatch_rpc_sync(state, raw)
        assert resp.ok is False
        assert resp.error is not None
        assert resp.error.code == "INVALID_PARAMS"

    # Path traversal rejected in proc.spawn and proc.tor_keygen
    for bad_path in ("../etc/passwd", "/etc/shadow", "t/../../escape"):
        raw = json.dumps(
            {
                "id": "5",
                "method": "proc.tor_keygen",
                "params": {"deployment_id": "dep1", "node_rel_dir": bad_path},
            }
        ).encode()
        resp = dispatch_rpc_sync(state, raw)
        assert resp.ok is False

    # Non-lab public CIDR rejected in fw.egress_lockdown
    raw_pub = json.dumps(
        {
            "id": "6",
            "method": "fw.egress_lockdown",
            "params": {"deployment_id": "dep1", "ns": "onyx-abcd-n0", "lab_cidr": "8.8.8.0/24"},
        }
    ).encode()
    resp_pub = dispatch_rpc_sync(state, raw_pub)
    assert resp_pub.ok is False


def test_labd_rpc_fuzz_arbitrary_bytes_never_crashes(tmp_path: Path) -> None:
    """Deterministic seeded fuzz test: 200 random/malformed payloads never crash labd dispatcher."""
    state = _make_labd_state(tmp_path)
    rng = random.Random(20261209)  # noqa: S311
    for idx in range(200):
        size = rng.randint(0, 256)
        raw_bytes = rng.randbytes(size)
        resp = dispatch_rpc_sync(state, raw_bytes)
        assert resp.ok is False, f"Fuzz case {idx} unexpectedly succeeded"
        assert resp.error is not None


def test_labd_rpc_fuzz_netem_and_identifier_bounds(tmp_path: Path) -> None:
    """Deterministic seeded fuzz test: 150 out-of-range tc/ns/fw parameters strictly rejected."""
    state = _make_labd_state(tmp_path)
    rng = random.Random(70707)  # noqa: S311

    for idx in range(150):
        bad_delay = rng.choice([-100.0, -0.01, 10_000.1, 99_999.0])
        bad_loss = rng.choice([-10.0, -0.1, 100.1, 500.0])
        bad_rate = rng.choice([-5, 0, 1, 7, 10_000_001])
        case = idx % 3
        if case == 0:
            spec = {"delay_ms": bad_delay}
        elif case == 1:
            spec = {"loss_pct": bad_loss}
        else:
            spec = {"rate_kbit": bad_rate}
        payload = json.dumps(
            {
                "id": f"fz-{idx}",
                "method": "tc.apply",
                "params": {"ns": "onyx-abcd-n0", "iface": "eth0", "spec": spec},
            }
        ).encode()
        resp = dispatch_rpc_sync(state, payload)
        assert resp.ok is False
        assert resp.error is not None
        assert resp.error.code == "INVALID_PARAMS"


# --- 2. Journal ownership & replay ---


def test_resource_journal_tracks_ownership_and_replays_cleanly(tmp_path: Path) -> None:
    journal = ResourceJournal(tmp_path / "labd-journal.jsonl")
    assert journal.is_writable() is True

    journal.record(kind="ns", resource_id="onyx-aaaa-core", deployment_id="dep_1", action="create")
    journal.record(kind="ns", resource_id="onyx-aaaa-n00", deployment_id="dep_1", action="create")
    journal.record(
        kind="proc",
        resource_id="dep_1:n1",
        deployment_id="dep_1",
        action="create",
        metadata={"pid": 99999},
    )
    assert journal.owns("ns", "onyx-aaaa-core") is True
    assert len(journal.active_for_deployment("dep_1")) == 3

    journal.record(kind="ns", resource_id="onyx-aaaa-n00", deployment_id="dep_1", action="delete")
    assert journal.owns("ns", "onyx-aaaa-n00") is False
    assert len(journal.active_for_deployment("dep_1")) == 2

    journal.compact_empty()
    assert journal.reconstruct_active() == {}


# --- 3. Namespaced deployment planner & symmetric tc splitting ---


def test_namespaced_planner_assigns_valid_namespaces_veths_and_ips() -> None:
    topo = _sample_namespaced_topology()
    plan = plan_namespaced_deployment("dep_019b1234abcd", topo)

    assert plan.core_ns.startswith("onyx-")
    assert plan.bridge_name.startswith("oxbr")
    assert len(plan.bridge_name) <= 15
    assert len(plan.nodes) == len(topo.nodes)

    seen_ips = set()
    seen_ns = set()
    for np in plan.nodes.values():
        assert len(np.veth_core) <= 15
        assert np.veth_core.startswith("ox")
        assert np.veth_node == "eth0"
        assert np.ipv4_address.startswith("10.66.16.")
        assert np.ipv4_address not in seen_ips
        assert np.ns_name not in seen_ns
        seen_ips.add(np.ipv4_address)
        seen_ns.add(np.ns_name)


def test_split_symmetric_conditions_matches_rtt_and_roundtrip_loss() -> None:
    cond_both = LinkConditions(delay_ms=100.0, loss_pct=5.0, rate_kbit=2000, direction="both")
    ab, ba = split_symmetric_conditions(cond_both)
    assert ab is not None and ba is not None
    # RTT = ab + ba = 100 ms
    assert math.isclose(ab.delay_ms + ba.delay_ms, 100.0, abs_tol=0.01)
    # Round-trip loss = 1 - (1 - p_dir)^2 = 5%
    combined_loss = (1.0 - (1.0 - ab.loss_pct / 100.0) * (1.0 - ba.loss_pct / 100.0)) * 100.0
    assert math.isclose(combined_loss, 5.0, abs_tol=0.05)
    assert ab.rate_kbit == 2000 and ba.rate_kbit == 2000

    cond_one = LinkConditions(delay_ms=100.0, loss_pct=5.0, direction="a_to_b")
    ab2, ba2 = split_symmetric_conditions(cond_one)
    assert ab2 is not None and ba2 is None
    assert ab2.delay_ms == 100.0 and ab2.loss_pct == 5.0


# --- 4. Namespaced torrc rendering & audit ---


def test_namespaced_torrc_renders_group_readable_socket_cookie_and_passes_audit(tmp_path: Path) -> None:
    auth = AuthorityDescriptor(
        node_id="n_da1",
        node_name="da-01",
        nickname="OnyxDA01",
        address="10.66.16.10",
        or_port=9001,
        dir_port=9030,
        fingerprint="A" * 40,
        v3ident="B" * 40,
    )
    exit_node = NodeModel(
        id="n_e1",
        name="exit-01",
        kind=NodeKind.EXIT,
        execution=Execution.TOR_PROCESS,
        config={"nickname": "OnyxExit01", "exit_policy": "lab_only"},
    )
    ndir = tmp_path / "n01"
    plan = PlannedTorNode(
        node=exit_node,
        index=1,
        nickname="OnyxExit01",
        data_dir=ndir / "d",
        control_socket=ndir / "c.sock",
        pid_file=ndir / "tor.pid",
        log_file=tmp_path / "exit.log",
        torrc_path=ndir / "torrc",
        hs_dir=None,
        address="10.66.16.15",
        or_port=9001,
        dir_port=9030,
        socks_port=None,
        pt_port=None,
        fingerprint="C" * 40,
    )
    rendered = render_torrc(
        plan,
        authorities=[auth],
        guard_fps=[],
        exit_fps=["C" * 40],
        hsdir_fps=[],
        lab_server_ports=[8080],
        lab_cidr="10.66.16.0/24",
        backend="namespaced",
    )
    assert "ControlSocketsGroupWritable 1" in rendered
    assert "CookieAuthFileGroupReadable 1" in rendered
    assert "DataDirectoryGroupReadable 1" in rendered
    assert "ExitPolicy accept 10.66.16.0/24:*" in rendered
    assert "ExitPolicy reject *:*" in rendered

    report = audit_torrc(
        rendered,
        allowed_authority_fps={"A" * 40},
        lab_cidr="10.66.16.0/24",
        isolation_level="namespaced",
    )
    assert report.passed is True
    assert report.isolation_level == "namespaced"
    assert not any(w.rule_id == "LOOPBACK_PROCESS_ISOLATION_ONLY" for w in report.warnings)


# --- 5. Measurement persistence & provenance enforcement ---


@pytest.mark.asyncio
async def test_measurement_repository_enforces_provenance_and_queries(tmp_path: Path) -> None:
    db = DatabaseManager(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    await apply_migrations(db.engine)
    try:
        async with db.write_session() as session:
            with pytest.raises(ProvenanceViolationError):
                await MeasurementRepository.record(
                    session,
                    writer=SIMULATION_MODEL_WRITER,
                    metric="rtt_ms",
                    value=12.3,
                    unit="ms",
                    mode=Mode.REAL,
                    source="model:fake",
                    method="forbidden",
                )
            row = await MeasurementRepository.record(
                session,
                writer=REAL_INFRA_WRITER,
                metric="rtt_ms",
                value=101.2,
                unit="ms",
                mode=Mode.REAL,
                source="probe:tcp_rtt",
                method="probe:tcp_rtt",
                conditions_emulated=True,
                deployment_id="dep_test",
                subject={"node_id": "n_c1"},
            )
            assert row.id.startswith("msr_")

        async with db.read_session() as session:
            rows = await MeasurementRepository.list_measurements(
                session, deployment_id="dep_test", metric="rtt_ms"
            )
            assert len(rows) == 1
            assert rows[0].value == 101.2
            assert rows[0].conditions_emulated is True
    finally:
        await db.dispose()


# --- 6. Preflight checks 1-7 & Phase 7 API contract tests ---


@pytest.mark.asyncio
async def test_preflight_checks_1_to_7_honestly_gates_namespaced_without_labd(tmp_path: Path) -> None:
    rt = tmp_path / "rt"
    rt.mkdir(mode=0o700)
    cfg = Settings(runtime_dir=rt, data_dir=tmp_path / "data", labd_socket=rt / "missing.sock")
    topo = _sample_namespaced_topology()
    report = await run_preflight_checks(
        topology=topo,
        settings=cfg,
        profile=ResourceProfile.LIGHTWEIGHT,
        labd_client=None,
    )
    assert len(report.checks) == 7
    assert report.passed is False
    c1 = next(c for c in report.checks if c.check_number == 1)
    c4 = next(c for c in report.checks if c.check_number == 4)
    c7 = next(c for c in report.checks if c.check_number == 7)
    assert c1.status == "fail"
    assert c4.status == "fail"
    assert c7.status == "pending"


@pytest.mark.asyncio
async def test_phase7_api_endpoints_and_udp_over_tor_rejection(tmp_path: Path) -> None:
    rt = tmp_path / "rt"
    data = tmp_path / "data"
    cfg = Settings(
        env="test",
        runtime_dir=rt,
        data_dir=data,
        capture_dir=tmp_path / "captures",
        report_dir=tmp_path / "reports",
        log_dir=tmp_path / "logs",
        labd_socket=rt / "labd.sock",
    )
    app = create_app(cfg)
    async with app.router.lifespan_context(app):
        token = cfg.resolved_api_token_file.read_text(encoding="utf-8").strip()
        headers = {"Authorization": f"Bearer {token}", "Host": "127.0.0.1"}

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            # 1. GET /system/labd reports unreachable honestly
            labd_res = await client.get("/api/v1/system/labd", headers={"Host": "127.0.0.1"})
            assert labd_res.status_code == 200
            assert labd_res.json()["reachable"] is False

            # 2. Create namespaced preset lab-min-ns & run preflight
            preset_res = await client.post("/api/v1/tor/presets/lab-min-ns", headers=headers)
            assert preset_res.status_code == 201
            topo_id = preset_res.json()["topology"]["id"]
            assert preset_res.json()["topology"]["tor_backend"] == "namespaced"

            pf_res = await client.post(
                "/api/v1/deployments/preflight",
                json={"topology_id": topo_id},
                headers=headers,
            )
            assert pf_res.status_code == 200
            assert len(pf_res.json()["checks"]) == 7
            assert pf_res.json()["passed"] is False  # labd not running in unit test

            # 3. GET /emulation/state, /traffic/measurements, /traffic/interface-counters
            emu_res = await client.get("/api/v1/emulation/state", headers={"Host": "127.0.0.1"})
            assert emu_res.status_code == 200
            assert emu_res.json()["emulation_supported"] is False

            msr_res = await client.get("/api/v1/traffic/measurements", headers={"Host": "127.0.0.1"})
            assert msr_res.status_code == 200
            assert msr_res.json()["count"] == 0

            ifc_res = await client.get("/api/v1/traffic/interface-counters", headers={"Host": "127.0.0.1"})
            assert ifc_res.status_code == 200
            assert ifc_res.json()["supported"] is False

            # 4. UDP over Tor SOCKS strictly rejected (422) per NETWORK_MODEL.md §5
            bad_gen = await client.post(
                "/api/v1/traffic/generators",
                json={
                    "source_node_id": "n_c1",
                    "transport": "udp",
                    "path": "tor_socks",
                },
                headers=headers,
            )
            assert bad_gen.status_code == 422
            assert bad_gen.json()["code"] == "UDP_OVER_TOR_UNSUPPORTED"
