"""Phase 6 tests: torrc audit, control parsers, protocol validation, and live Tor loopback E2E."""

from __future__ import annotations

import asyncio
import base64
import shutil
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psutil
import pytest
from fastapi.testclient import TestClient

from app.core.config import ResourceProfile, Settings
from app.infrastructure.capabilities import inspect_capabilities
from app.infrastructure.chutney.adapter import (
    detect_chutney_installation,
    postprocess_chutney_torrc,
    render_chutney_network_file,
)
from app.infrastructure.tor.circuits import CircuitStreamRegistry
from app.infrastructure.tor.controller import (
    ParsedCircuit,
    ParsedHop,
    parse_bootstrap_status,
    parse_circ_bw_line,
    parse_circ_line,
    parse_hs_desc_line,
    parse_ns_all,
    parse_orconn_line,
    parse_stream_line,
)
from app.infrastructure.tor.presets import build_loopback_preset_payload
from app.infrastructure.tor.torrc import audit_torrc, redact_torrc
from app.main import create_app
from app.network.nodes import NodeModel
from app.network.topology import TopologyModel
from app.network.validation import validate_topology
from app.protocols.registry import Execution, NodeKind
from app.protocols.validation import validate_bridge_line, validate_tor_options

AUTH_FP = "A" * 40
GUARD_FP = "B" * 40
MID_FP = "C" * 40
EXIT_FP = "D" * 40


def _make_settings(tmp_path: Path, profile: ResourceProfile = ResourceProfile.LIGHTWEIGHT) -> Settings:
    runtime_dir = Path("/tmp") / f"onyx-t6-{tmp_path.name[-10:]}"
    runtime_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    return Settings(
        env="test",
        runtime_dir=runtime_dir,
        data_dir=tmp_path / "data",
        capture_dir=tmp_path / "captures",
        report_dir=tmp_path / "reports",
        log_dir=tmp_path / "logs",
        profile=profile,
        tor_bootstrap_timeout_s=150,
    )


def _auth_headers(client: TestClient) -> dict[str, str]:
    token_file = client.app.state.settings.resolved_api_token_file  # type: ignore[union-attr]
    token = token_file.read_text(encoding="utf-8").strip()
    return {"Authorization": f"Bearer {token}", "Host": "127.0.0.1"}


# ---------------------------------------------------------------------------
# 1. Unit tests: torrc audit, control parsers, circuit registry, protocol lab
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_torrc_audit_rejects_public_dir_authority_and_unsafe_directives() -> None:
    """Binding Phase 6 acceptance: torrc audit MUST reject a config with a public DirAuthority."""
    public_da_torrc = f"""
TestingTorNetwork 1
DataDirectory /tmp/onyx-test/d
ControlSocket /tmp/onyx-test/c.sock
DirAuthority moria1 orport=9101 no-v2 v3ident={AUTH_FP} 128.31.0.39:9131 {AUTH_FP}
ExitPolicy reject *:*
"""
    report = audit_torrc(public_da_torrc, allowed_authority_fps={AUTH_FP}, lab_cidr="10.66.0.0/16")
    assert report.passed is False
    rule_ids = {issue.rule_id for issue in report.errors}
    assert "PUBLIC_DIR_AUTHORITY_FORBIDDEN" in rule_ids

    # Also rejects FallbackDir, public Bridge, open ExitPolicy, and missing TestingTorNetwork
    unsafe_torrc = f"""
DirAuthority lab1 orport=19000 no-v2 v3ident={AUTH_FP} 127.0.0.1:22000 {AUTH_FP}
FallbackDir 198.51.100.10:9030 orport=9001 id={GUARD_FP}
Bridge obfs4 203.0.113.5:443 {MID_FP} cert=AAAA iat-mode=0
ExitPolicy accept *:*
"""
    unsafe_report = audit_torrc(unsafe_torrc, allowed_authority_fps={AUTH_FP}, lab_cidr="10.66.0.0/16")
    assert unsafe_report.passed is False
    unsafe_rules = {issue.rule_id for issue in unsafe_report.errors}
    assert "TESTING_TOR_NETWORK_REQUIRED" in unsafe_rules
    assert "FALLBACK_DIR_FORBIDDEN" in unsafe_rules
    assert "PUBLIC_BRIDGE_FORBIDDEN" in unsafe_rules
    assert "OPEN_EXIT_POLICY_FORBIDDEN" in unsafe_rules

    # Valid isolated lab torrc passes & records public-network deviations
    safe_torrc = f"""
TestingTorNetwork 1
DataDirectory /tmp/onyx/d
ControlSocket /tmp/onyx/c.sock
CookieAuthentication 1
SafeLogging 1
UseDefaultFallbackDirs 0
DirAuthority lab1 orport=19000 no-v2 v3ident={AUTH_FP} 127.0.0.1:22000 {AUTH_FP}
ExitPolicyRejectPrivate 0
ExitPolicyRejectLocalInterfaces 0
ExitPolicy accept 127.0.0.1:18080
ExitPolicy reject *:*
"""
    safe_report = audit_torrc(safe_torrc, allowed_authority_fps={AUTH_FP}, lab_cidr="10.66.0.0/16")
    assert safe_report.passed is True
    assert any(d.directive == "TestingTorNetwork" for d in safe_report.deviations)
    assert any(d.directive == "ExitPolicyRejectPrivate" for d in safe_report.deviations)

    # Redaction strips sensitive cert values
    redacted = redact_torrc(f"Bridge obfs4 127.0.0.1:25001 {GUARD_FP} cert=SUPERSECRET123 iat-mode=0\n")
    assert "SUPERSECRET123" not in redacted
    assert "cert=<REDACTED_LAB_CERT>" in redacted


@pytest.mark.unit
def test_tor_control_protocol_parsers() -> None:
    # CIRC with named (=) and unnamed (~) relays + HS_STATE + REND_QUERY
    c = parse_circ_line(
        f"14 BUILT ${GUARD_FP}~Guard01,${MID_FP}=Mid01,${EXIT_FP}~Exit01 "
        "BUILD_FLAGS=IS_INTERNAL,NEED_CAPACITY PURPOSE=HS_CLIENT_REND "
        "HS_STATE=HSCR_JOINED REND_QUERY=abcd1234"
    )
    assert c is not None
    assert c.tor_circ_id == "14"
    assert c.status == "BUILT"
    assert len(c.hops) == 3
    assert c.hops[0].fingerprint == GUARD_FP
    assert c.hops[1].fingerprint == MID_FP
    assert c.hops[1].nickname == "Mid01"
    assert c.purpose == "HS_CLIENT_REND"
    assert c.hs_state == "HSCR_JOINED"
    assert c.rend_query == "abcd1234"

    # LAUNCHED without path
    c_launch = parse_circ_line("15 LAUNCHED BUILD_FLAGS=NEED_CAPACITY PURPOSE=GENERAL")
    assert c_launch is not None
    assert c_launch.status == "LAUNCHED"
    assert c_launch.hops == []
    assert c_launch.purpose == "GENERAL"

    # STREAM
    s = parse_stream_line("9 SUCCEEDED 14 127.0.0.1:18080 PURPOSE=USER")
    assert s is not None
    assert s.tor_stream_id == "9"
    assert s.tor_circ_id == "14"
    assert s.status == "SUCCEEDED"

    # ORCONN
    o = parse_orconn_line(f"${GUARD_FP}~Guard01 CONNECTED NCIRCS=4 ID=12")
    assert o is not None
    assert o.fingerprint == GUARD_FP
    assert o.status == "CONNECTED"
    assert o.ncircs == 4

    # ns/all base64 -> exact hex fingerprint decoding
    fp_bytes = bytes.fromhex(GUARD_FP)
    fp_b64 = base64.b64encode(fp_bytes).decode("ascii").rstrip("=")
    ns_text = (
        f"r OnyxGuard01 {fp_b64} AAAAAAAAAAAAAAAAAAAAAAAAAAA 2026-12-09 03:00:00 127.0.0.1 19001 22001\n"
        "s Fast Guard HSDir Running Stable V2Dir Valid\n"
        "w Bandwidth=500\n"
    )
    routers = parse_ns_all(ns_text)
    assert len(routers) == 1
    assert routers[0].fingerprint == GUARD_FP
    assert "Guard" in routers[0].flags
    assert routers[0].bandwidth == 500

    bs = parse_bootstrap_status('NOTICE BOOTSTRAP PROGRESS=100 TAG=done SUMMARY="Done"')
    assert bs is not None and bs.progress == 100 and bs.tag == "done"

    assert parse_circ_bw_line("ID=14 READ=512 WRITTEN=1024") == ("14", 512, 1024)
    hs = parse_hs_desc_line(f"UPLOADED abcd1234 NO_AUTH ${MID_FP}~Mid01")
    assert hs is not None and hs.action == "UPLOADED" and hs.hsdir_fingerprint == MID_FP


@pytest.mark.unit
def test_circuit_registry_unknown_relay_and_inferred_rendezvous_join() -> None:
    nodes = {
        "n_c1": NodeModel(
            id="n_c1", name="client-01", kind=NodeKind.TOR_CLIENT, execution=Execution.TOR_PROCESS
        ),
        "n_hs1": NodeModel(
            id="n_hs1", name="onion-01", kind=NodeKind.ONION_SERVICE, execution=Execution.TOR_PROCESS
        ),
        "n_g1": NodeModel(
            id="n_g1", name="guard-01", kind=NodeKind.GUARD, execution=Execution.TOR_PROCESS
        ),
        "n_m1": NodeModel(
            id="n_m1", name="middle-01", kind=NodeKind.MIDDLE, execution=Execution.TOR_PROCESS
        ),
    }
    reg = CircuitStreamRegistry(deployment_id="dep_test", nodes_by_id=nodes, links=[])
    reg.register_fingerprint(GUARD_FP, "n_g1")
    reg.register_fingerprint(MID_FP, "n_m1")

    t0 = datetime.now(UTC)
    # Unknown fingerprint must NOT be guessed
    circ_unk, _, _ = reg.upsert_circuit(
        "n_c1",
        ParsedCircuit(
            tor_circ_id="1",
            status="BUILT",
            hops=[ParsedHop(fingerprint=GUARD_FP, nickname="Guard01"), ParsedHop(fingerprint="F" * 40)],
            build_flags=[],
            purpose="GENERAL",
        ),
        now=t0,
    )
    assert circ_unk.path[0]["node_id"] == "n_g1"
    assert circ_unk.path[1]["node_id"] is None
    assert circ_unk.path[1]["unknown_relay"] is True
    assert circ_unk.path[1]["node_name"] == "unknown relay"

    # Service intro circuit identifies intro point
    _, intro_found, _ = reg.upsert_circuit(
        "n_hs1",
        ParsedCircuit(
            tor_circ_id="2",
            status="BUILT",
            hops=[ParsedHop(fingerprint=GUARD_FP)],
            build_flags=[],
            purpose="HS_SERVICE_INTRO",
            hs_state="HSSI_ESTABLISHED",
        ),
        now=t0,
    )
    assert intro_found is True
    assert "n_g1" in reg.intro_relay_node_ids

    # Client & Service rendezvous circuits sharing MID_FP produce an INFERRED join
    reg.upsert_circuit(
        "n_c1",
        ParsedCircuit(
            tor_circ_id="3",
            status="BUILT",
            hops=[ParsedHop(fingerprint=GUARD_FP), ParsedHop(fingerprint=MID_FP)],
            build_flags=[],
            purpose="HS_CLIENT_REND",
            hs_state="HSCR_JOINED",
            rend_query="testonion",
        ),
        now=t0,
    )
    reg.upsert_circuit(
        "n_hs1",
        ParsedCircuit(
            tor_circ_id="4",
            status="BUILT",
            hops=[ParsedHop(fingerprint=GUARD_FP), ParsedHop(fingerprint=MID_FP)],
            build_flags=[],
            purpose="HS_SERVICE_REND",
            hs_state="HSSR_JOINED",
        ),
        now=t0 + timedelta(milliseconds=250),
    )
    joins = reg.infer_rendezvous_joins()
    assert len(joins) == 1
    assert joins[0].mode == "inferred"
    assert joins[0].rendezvous_node_id == "n_m1"
    assert joins[0].timestamp_delta_ms == pytest.approx(250.0, abs=1.0)


@pytest.mark.unit
def test_protocol_lab_validation_and_chutney_adapter(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path)
    caps = inspect_capabilities(cfg)

    opt_ok = validate_tor_options({"ConnectionPadding": "auto", "EnforceDistinctSubnets": "0"})
    assert opt_ok.valid is True
    assert len(opt_ok.deviations) == 1

    opt_bad = validate_tor_options({"DirAuthority": "1.2.3.4:9001", "UnknownFakeDirective": "1"})
    assert opt_bad.valid is False
    assert all(f.status == "rejected" for f in opt_bad.findings)

    good_bridge = validate_bridge_line(
        f"Bridge obfs4 127.0.0.1:25001 {GUARD_FP} cert={'A' * 43} iat-mode=0",
        capabilities=caps,
        lab_cidr="10.66.0.0/16",
    )
    assert good_bridge.lab_address_safe is True
    if caps.tools["obfs4proxy"].found or caps.tools["lyrebird"].found:
        assert good_bridge.valid is True

    bad_bridge = validate_bridge_line(
        f"Bridge obfs4 198.51.100.42:443 {GUARD_FP} cert={'A' * 43} iat-mode=0",
        capabilities=caps,
        lab_cidr="10.66.0.0/16",
    )
    assert bad_bridge.valid is False
    assert bad_bridge.lab_address_safe is False

    # Chutney detection & postprocessing
    ch_status = detect_chutney_installation(cfg)
    assert ch_status.pinned_commit
    post_text, post_audit = postprocess_chutney_torrc(
        (
            f"TestingTorNetwork 1\nExitRelay 1\n"
            f"DirAuthority a1 orport=19000 no-v2 v3ident={AUTH_FP} 127.0.0.1:22000 {AUTH_FP}\n"
        ),
        control_socket=Path("/tmp/onyx/c.sock"),
        allowed_authority_fps={AUTH_FP},
        lab_server_ports=[18080],
        lab_cidr="10.66.0.0/16",
    )
    assert post_audit.passed is True
    assert "ControlSocket /tmp/onyx/c.sock" in post_text

    # Presets validate cleanly against their target profiles
    for preset_id, prof in (
        ("lab-min", ResourceProfile.LIGHTWEIGHT),
        ("lab-small", ResourceProfile.RESEARCH),
    ):
        payload = build_loopback_preset_payload(preset_id)
        now = datetime.now(UTC)
        topo = TopologyModel(
            id=f"top_{preset_id}",
            name=payload["name"],
            description=payload["description"],
            version=1,
            tor_backend=payload["tor_backend"],
            lab_cidr=payload["lab_cidr"],
            nodes=[NodeModel.model_validate(n) for n in payload["nodes"]],
            links=[],
            created_at=now,
            updated_at=now,
        )
        rep = validate_topology(topo, profile=prof, capabilities=caps, host_lab_cidr=cfg.lab_cidr)
        assert rep.valid is True, f"{preset_id} failed validation: {rep.issues}"
        ch_net = render_chutney_network_file(topo)
        assert "ConfigureNodes(NODES)" in ch_net


# ---------------------------------------------------------------------------
# 2. Integration test: Phase 6 REST contracts (fast)
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_phase6_api_contracts(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path)
    app = create_app(cfg)
    with TestClient(app) as client:
        hdrs = _auth_headers(client)

        inst = client.get("/api/v1/tor/installation")
        assert inst.status_code == 200
        assert "chutney" in inst.json()
        assert inst.json()["chutney"]["pinned_commit"]

        transports = client.get("/api/v1/protocols/transports")
        assert transports.status_code == 200
        ids = {t["id"] for t in transports.json()["transports"]}
        assert {"none", "obfs4", "webtunnel", "snowflake", "meek"} == ids

        opts = client.get("/api/v1/protocols/options")
        assert opts.status_code == 200
        assert opts.json()["count"] >= 10

        audit_res = client.post(
            "/api/v1/protocols/audit-torrc",
            headers=hdrs,
            json={
                "torrc": (
                    f"TestingTorNetwork 1\n"
                    f"DirAuthority pub orport=9001 no-v2 v3ident={AUTH_FP} 128.31.0.39:9030 {AUTH_FP}\n"
                )
            },
        )
        assert audit_res.status_code == 200
        assert audit_res.json()["passed"] is False

        preset_res = client.post("/api/v1/tor/presets/lab-min", headers=hdrs)
        assert preset_res.status_code == 201
        assert preset_res.json()["topology"]["tor_backend"] == "loopback"

        tunnels = client.get("/api/v1/tor/tunnels")
        assert tunnels.status_code == 200
        caps = inspect_capabilities(cfg)
        expected_capture_avail = bool(
            caps.features.get("live_capture") and caps.features["live_capture"].available
        ) or bool(caps.tools.get("tshark") and caps.tools["tshark"].found)
        assert tunnels.json()["packet_capture_available"] is expected_capture_avail


# ---------------------------------------------------------------------------
# 3. Live Real-Tor E2E integration test (runs real Tor 0.4.9.11 daemons!)
# ---------------------------------------------------------------------------


@pytest.mark.tor
@pytest.mark.skipif(shutil.which("tor") is None, reason="tor binary not installed")
def test_phase6_live_loopback_tor_bootstrap_exit_onion_directed_and_cleanup(tmp_path: Path) -> None:
    """Binding Phase 6 live E2E acceptance test against real Tor daemons on loopback:
    1. Deploy lab-min (loopback) -> consensus ready & all daemons reach bootstrap 100%.
    2. Observe >= 10 circuits with full hop mapping to topology nodes (incl. directed circuit).
    3. Verify circuit data equals live `GETINFO circuit-status`.
    4. Succeed on a real stream through an exit relay to the lab HTTP server.
    5. Succeed on a real v3 onion-service request and identify intro + rendezvous relays.
    6. Stop deployment -> verify zero orphan tor PIDs remain.
    """
    cfg = _make_settings(tmp_path, profile=ResourceProfile.LIGHTWEIGHT)
    app = create_app(cfg)
    launched_pids: list[int] = []

    with TestClient(app) as client:
        hdrs = _auth_headers(client)

        # Create lab-min preset topology
        preset_res = client.post("/api/v1/tor/presets/lab-min", headers=hdrs)
        assert preset_res.status_code == 201
        topo = preset_res.json()["topology"]
        topo_id = topo["id"]

        # Deploy loopback network
        dep_res = client.post("/api/v1/deployments", headers=hdrs, json={"topology_id": topo_id})
        assert dep_res.status_code == 202, dep_res.text
        dep = dep_res.json()
        dep_id = dep["id"]

        try:
            # 1. Wait for consensus & 100% client bootstrap
            deadline = time.monotonic() + 140.0
            ready = False
            while time.monotonic() < deadline:
                cur = client.get(f"/api/v1/deployments/{dep_id}").json()
                launched_pids = [
                    int(n["pid"]) for n in cur["nodes"] if isinstance(n.get("pid"), int)
                ]
                clients = [n for n in cur["nodes"] if n["kind"] == "tor_client"]
                onions = [n for n in cur["nodes"] if n["kind"] == "onion_service"]
                if (
                    cur["consensus_ready"]
                    and clients
                    and all(c["bootstrap_pct"] >= 100 for c in clients)
                    and all(o.get("onion_address") for o in onions)
                ):
                    ready = True
                    break
                time.sleep(2.0)

            assert ready, f"Tor loopback deployment did not reach 100% bootstrap in time: {cur}"

            cur = client.get(f"/api/v1/deployments/{dep_id}").json()
            client_node = next(n for n in cur["nodes"] if n["kind"] == "tor_client")
            guard_node = next(n for n in cur["nodes"] if n["kind"] == "guard_relay")
            middle_node = next(n for n in cur["nodes"] if n["kind"] == "middle_relay")
            exit_node = next(n for n in cur["nodes"] if n["kind"] == "exit_relay")
            client_id = client_node["node_id"]

            # Inspect generated redacted torrc + audit pass
            torrc_res = client.get(f"/api/v1/tor/nodes/{exit_node['node_id']}/torrc?deployment_id={dep_id}")
            assert torrc_res.status_code == 200
            assert torrc_res.json()["audit"]["passed"] is True
            assert "TestingTorNetwork 1" in torrc_res.json()["torrc_redacted"]

            # 2. Stream through exit relay to lab HTTP server succeeds
            #    (retry briefly while exit descriptors settle)
            exit_ok = False
            last_exit_resp: dict[str, object] = {}
            for _ in range(4):
                exit_probe = client.post(
                    "/api/v1/tor/probes/socks",
                    headers=hdrs,
                    json={
                        "deployment_id": dep_id,
                        "client_node_id": client_id,
                        "target_kind": "exit_http",
                        "path": "/",
                    },
                )
                assert exit_probe.status_code == 200, exit_probe.text
                last_exit_resp = exit_probe.json()
                if last_exit_resp.get("ok") is True:
                    exit_ok = True
                    break
                time.sleep(3.0)
            assert exit_ok, f"Exit HTTP SOCKS5h probe failed: {last_exit_resp}"
            assert last_exit_resp["http_status"] == 200

            # 3. Onion-service request succeeds (retry briefly while v3 HS descriptor propagates)
            onion_ok = False
            last_onion_resp = {}
            for _ in range(15):
                onion_probe = client.post(
                    "/api/v1/tor/probes/socks",
                    headers=hdrs,
                    json={
                        "deployment_id": dep_id,
                        "client_node_id": client_id,
                        "target_kind": "onion_service",
                        "path": "/",
                    },
                )
                last_onion_resp = onion_probe.json()
                if onion_probe.status_code == 200 and last_onion_resp.get("ok") is True:
                    onion_ok = True
                    break
                time.sleep(3.0)
            assert onion_ok, f"Onion service SOCKS5h probe failed: {last_onion_resp}"
            assert last_onion_resp["http_status"] == 200

            # 4. Build controller-directed circuit(s) & ensure >= 10 circuits observed
            directed_res = None
            for _ in range(3):
                directed_res = client.post(
                    "/api/v1/tor/circuits",
                    headers=hdrs,
                    json={
                        "deployment_id": dep_id,
                        "controller_node_id": client_id,
                        "hop_node_ids": [
                            guard_node["node_id"],
                            middle_node["node_id"],
                            exit_node["node_id"],
                        ],
                    },
                )
                if directed_res.status_code == 201:
                    break
                time.sleep(2.0)
            assert directed_res is not None and directed_res.status_code == 201, (
                directed_res.text if directed_res else "no response"
            )
            assert directed_res.json()["path_selection"] == "directed"

            # Ensure at least 10 total circuits observed across client + onion service
            circ_res = client.get(f"/api/v1/tor/circuits?deployment_id={dep_id}").json()
            while circ_res["count"] < 10:
                extra = client.post(
                    "/api/v1/tor/circuits",
                    headers=hdrs,
                    json={
                        "deployment_id": dep_id,
                        "controller_node_id": client_id,
                        "hop_node_ids": [
                            guard_node["node_id"],
                            middle_node["node_id"],
                            exit_node["node_id"],
                        ],
                    },
                )
                assert extra.status_code == 201, extra.text
                circ_res = client.get(f"/api/v1/tor/circuits?deployment_id={dep_id}").json()

            assert circ_res["count"] >= 10
            # Verify full hop mapping to topology nodes on built circuits
            built_circs = [c for c in circ_res["circuits"] if c["status"] == "BUILT" and c["path"]]
            assert len(built_circs) >= 3
            for c in built_circs:
                for hop in c["path"]:
                    assert hop["node_id"] is not None, f"Unmapped hop in circuit {c}"
                    assert hop["unknown_relay"] is False

            # Intro & rendezvous relays identified from onion-service circuits
            assert len(circ_res["intro_relays"]) >= 1, circ_res
            assert len(circ_res["rend_relays"]) >= 1, circ_res

            # 5. Circuit data shown equals live `GETINFO circuit-status`
            raw_res = client.get(
                f"/api/v1/tor/nodes/{client_id}/raw-circuit-status?deployment_id={dep_id}"
            )
            assert raw_res.status_code == 200
            raw_parsed = raw_res.json()["parsed"]
            assert len(raw_parsed) >= 1

            circ_after = client.get(
                f"/api/v1/tor/circuits?deployment_id={dep_id}&controller_node_id={client_id}"
            ).json()["circuits"]
            by_tor_id = {c["tor_circ_id"]: c for c in circ_after}
            for raw_c in raw_parsed:
                tid = raw_c["tor_circ_id"]
                assert tid in by_tor_id, f"Circuit #{tid} from GETINFO missing in registry"
                assert by_tor_id[tid]["status"] == raw_c["status"]
                reg_fps = [h["fingerprint"] for h in by_tor_id[tid]["path"]]
                assert reg_fps == raw_c["fingerprints"]

            # Tunnel Observatory reports live ORCONN channels & probes
            tunnels = client.get(f"/api/v1/tor/tunnels?deployment_id={dep_id}").json()
            assert len(tunnels["orconn_channels"]) >= 1
            assert len(tunnels["recent_probes"]) >= 2

        finally:
            # 6. Stop deployment -> zero orphan tor PIDs remain
            stop_res = client.post(f"/api/v1/deployments/{dep_id}/stop", headers=hdrs)
            assert stop_res.status_code == 200
            assert stop_res.json()["status"] == "stopped"

            # Give kernel a brief moment to reap processes
            asyncio.run(asyncio.sleep(0.5))
            alive_orphans = [
                pid
                for pid in launched_pids
                if psutil.pid_exists(pid) and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
            ]
            assert alive_orphans == [], f"Orphan tor PIDs remained after cleanup: {alive_orphans}"
