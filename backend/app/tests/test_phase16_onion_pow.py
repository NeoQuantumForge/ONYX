"""Phase 16 verification tests: Tor v3 Onion Service Equi-X Proof-of-Work & Intro-Point DoS Defense."""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

import httpx
import pytest

from app.core.config import Settings
from app.geo.onion_pow import (
    OnionPowConfig,
    build_flood_sources,
    compute_onion_pow_telemetry,
    rewrite_torrc_with_onion_pow,
    verify_onion_pow_directives_standalone,
)
from app.infrastructure.capabilities import detect_tor_pow_support
from app.infrastructure.tor.torrc import PlannedTorNode, render_torrc
from app.main import create_app
from app.network.nodes import NodeModel
from app.protocols.registry import Execution, NodeKind


def _make_settings(tmp_path: Path) -> Settings:
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    return Settings(
        env="test",
        deployment="native",
        data_dir=tmp_path / "data",
        runtime_dir=runtime_dir,
        capture_dir=tmp_path / "captures",
        report_dir=tmp_path / "reports",
        log_dir=tmp_path / "logs",
        allowed_hosts=["127.0.0.1", "localhost", "testserver"],
        cors_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    )


async def _auth_headers(client: httpx.AsyncClient, token_file: Path) -> dict[str, str]:
    token = await asyncio.to_thread(lambda: token_file.read_text(encoding="utf-8").strip())
    ex = await client.post(
        "/api/v1/auth/exchange",
        json={"token": token},
        headers={"Origin": "http://127.0.0.1:5173"},
    )
    assert ex.status_code == 200, ex.text
    csrf = ex.json()["csrf_token"]
    return {
        "Origin": "http://127.0.0.1:5173",
        "X-ONYX-CSRF": csrf,
    }


def test_phase16_equix_pow_effort_scaling_pqueue_and_survival_physics() -> None:
    """Verify Equi-X PoW scales effort dynamically, throttles flood, and restores legitimate survival."""
    # 1. Baseline idle (no flood, no PoW)
    idle_pts, idle_status = compute_onion_pow_telemetry(
        flood_active=False,
        config=OnionPowConfig(),
    )
    assert idle_status == "idle"
    assert len(idle_pts) == 20
    assert idle_pts[-1].suggested_effort == 0
    assert idle_pts[-1].legit_survival_pct == 100.0

    # 2. Unprotected Onion Intro-Point Flood -> severe survival collapse & latency spike
    flood_pts, flood_status = compute_onion_pow_telemetry(
        flood_active=True,
        config=OnionPowConfig(pow_enabled=False, intro_dos_enabled=False),
        flood_rate_rps=1500,
        legit_client_rate_rps=15,
    )
    assert flood_status == "under_flood"
    assert flood_pts[-1].suggested_effort == 0
    assert flood_pts[-1].legit_survival_pct < 25.0
    assert flood_pts[-1].legit_latency_ms > 2500.0

    # 3. Proposal 305 Intro-DoS alone sheds flood volume at intro points blindly
    intro_pts, intro_status = compute_onion_pow_telemetry(
        flood_active=True,
        config=OnionPowConfig(
            pow_enabled=False,
            intro_dos_enabled=True,
            intro_dos_rate_per_sec=25,
            intro_dos_burst_per_sec=200,
        ),
        flood_rate_rps=1500,
        legit_client_rate_rps=15,
    )
    assert intro_status == "intro_dos_mitigating"
    assert intro_pts[-1].flood_intro_dropped_rps > 1000.0

    # 4. Proposal 327 Equi-X PoW Defense enabled -> effort ramps up, flood throttled, legit clients survive
    pow_pts, pow_status = compute_onion_pow_telemetry(
        flood_active=True,
        config=OnionPowConfig(
            pow_enabled=True,
            pow_queue_rate=250,
            pow_queue_burst=2500,
            intro_dos_enabled=False,
        ),
        flood_rate_rps=1500,
        legit_client_rate_rps=15,
    )
    assert pow_status == "pow_mitigating"
    assert pow_pts[-1].suggested_effort > pow_pts[0].suggested_effort
    assert pow_pts[-1].suggested_effort >= 100
    assert pow_pts[-1].flood_pqueue_throttled_rps > 1000.0
    assert pow_pts[-1].legit_survival_pct >= 95.0
    assert pow_pts[-1].legit_latency_ms < flood_pts[-1].legit_latency_ms * 0.5

    # 5. Botnet flood sources exclude onion service country cleanly
    sources = build_flood_sources(count=6, exclude_country="RU")
    assert len(sources) == 6
    assert all(s["country_code"] != "RU" for s in sources)


def test_phase16_torrc_pow_rendering_rewrite_and_real_tor_verify(tmp_path: Path) -> None:
    """Verify Tor v3 torrc generation, idempotent rewrite, and genuine `tor --verify-config` validation."""
    cfg = OnionPowConfig(
        pow_enabled=True,
        pow_queue_rate=300,
        pow_queue_burst=1500,
        intro_dos_enabled=True,
        intro_dos_rate_per_sec=30,
        intro_dos_burst_per_sec=180,
    ).normalized()

    base_torrc = (
        "ORPort 0\n"
        "SocksPort 0\n"
        "ClientOnly 1\n"
        "HiddenServiceDir /tmp/hs\n"
        "HiddenServiceVersion 3\n"
        "HiddenServicePort 80 127.0.0.1:8080\n"
        "HiddenServicePoWDefensesEnabled 0\n"
    )
    rewritten_1 = rewrite_torrc_with_onion_pow(base_torrc, cfg)
    rewritten_2 = rewrite_torrc_with_onion_pow(rewritten_1, cfg)
    assert rewritten_1 == rewritten_2
    assert "HiddenServicePoWDefensesEnabled 1" in rewritten_1
    assert "HiddenServicePoWQueueRate 300" in rewritten_1
    assert "HiddenServicePoWQueueBurst 1500" in rewritten_1
    assert "HiddenServiceEnableIntroDoSDefense 1" in rewritten_1
    assert "HiddenServiceEnableIntroDoSRatePerSec 30" in rewritten_1
    assert "HiddenServiceEnableIntroDoSBurstPerSec 180" in rewritten_1
    assert rewritten_1.count("HiddenServicePoWDefensesEnabled") == 1

    # Also test render_torrc directly for NodeKind.ONION_SERVICE
    node = NodeModel(
        id="onion-01",
        name="onion-01",
        kind=NodeKind.ONION_SERVICE,
        execution=Execution.TOR_PROCESS,
        config={
            "pow_defense_enabled": True,
            "pow_queue_rate": 250,
            "pow_queue_burst": 2500,
            "intro_dos_enabled": True,
            "intro_dos_rate_per_sec": 25,
            "intro_dos_burst_per_sec": 200,
        },
    )
    plan = PlannedTorNode(
        node=node,
        index=1,
        nickname="onion01",
        data_dir=tmp_path / "onion01" / "data",
        control_socket=tmp_path / "onion01" / "control.sock",
        pid_file=tmp_path / "onion01" / "tor.pid",
        log_file=tmp_path / "onion01" / "notice.log",
        torrc_path=tmp_path / "onion01" / "torrc",
        hs_dir=tmp_path / "onion01" / "hs",
        address="127.0.0.1",
        or_port=None,
        dir_port=None,
        socks_port=None,
        pt_port=None,
    )
    rendered = render_torrc(
        plan,
        authorities=[],
        guard_fps=[],
        exit_fps=[],
        hsdir_fps=[],
        lab_server_ports=[],
        lab_cidr="10.66.0.0/16",
    )
    assert "HiddenServicePoWDefensesEnabled 1" in rendered
    assert "HiddenServicePoWQueueRate 250" in rendered
    assert "HiddenServicePoWQueueBurst 2500" in rendered
    assert "HiddenServiceEnableIntroDoSDefense 1" in rendered
    assert "HiddenServiceEnableIntroDoSRatePerSec 25" in rendered
    assert "HiddenServiceEnableIntroDoSBurstPerSec 200" in rendered

    # Real `tor --verify-config` validation on host if tor binary is present
    if shutil.which("tor"):
        pow_ok, _reason = detect_tor_pow_support("tor")
        assert pow_ok is True
        ok, msg = verify_onion_pow_directives_standalone("tor", cfg)
        assert ok is True, f"tor --verify-config rejected valid PoW config: {msg}"


@pytest.mark.asyncio
async def test_phase16_onion_pow_e2e_api_lifecycle(tmp_path: Path) -> None:
    """E2E API lifecycle: build multi-country topology -> Intro Flood -> Equi-X PoW -> IntroDoS -> reset."""
    settings = _make_settings(tmp_path)
    app = create_app(settings)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            headers = await _auth_headers(client, settings.resolved_api_token_file)

            # 1. Build multi-country topology including an Onion Service
            build_res = await client.post(
                "/api/v1/geo/topologies/build",
                json={
                    "name": "phase16-onion-pow-lab",
                    "tor_backend": "loopback",
                    "clients": 1,
                    "bridges": 0,
                    "guards": 2,
                    "middles": 3,
                    "exits": 1,
                    "onion_services": 1,
                    "authorities": 2,
                    "country_codes": ["US", "DE", "CH", "NL", "FR", "SG", "JP"],
                    "apply_physics": True,
                },
                headers=headers,
            )
            assert build_res.status_code == 201, build_res.text
            topo_id = build_res.json()["topology"]["id"]

            # 2. Inspect baseline /geo/state
            st0 = await client.get(f"/api/v1/geo/state?topology_id={topo_id}")
            assert st0.status_code == 200
            pow0 = st0.json()["onion_pow"]
            assert pow0["status"] == "idle"
            assert pow0["flood_active"] is False
            assert pow0["target_onion_node_id"] is not None
            assert len(pow0["intro_point_node_ids"]) == 3
            assert len(pow0["legit_client_node_ids"]) >= 1
            assert len(pow0["telemetry_series"]) == 20

            # 3. Launch Onion Intro-Point Flood
            flood_res = await client.post(
                "/api/v1/geo/onion-pow/flood",
                json={
                    "active": True,
                    "flood_rate_rps": 1800,
                    "legit_client_rate_rps": 15,
                    "botnet_sources": 6,
                    "topology_id": topo_id,
                },
                headers=headers,
            )
            assert flood_res.status_code == 200, flood_res.text
            flood_pow = flood_res.json()["onion_pow"]
            assert flood_pow["flood_active"] is True
            assert flood_pow["status"] == "under_flood"
            assert flood_pow["legit_survival_pct"] < 25.0
            unprotected_latency = flood_pow["legit_survival_latency_ms"]
            assert unprotected_latency > 2500.0

            # 4. Toggle Equi-X PoW Defense ON (HiddenServicePoWDefensesEnabled 1 + Rate/Burst)
            def_res = await client.post(
                "/api/v1/geo/onion-pow/defense",
                json={
                    "pow_enabled": True,
                    "pow_queue_rate": 250,
                    "pow_queue_burst": 2500,
                    "intro_dos_enabled": False,
                    "topology_id": topo_id,
                },
                headers=headers,
            )
            assert def_res.status_code == 200, def_res.text
            pow_on = def_res.json()["onion_pow"]
            assert pow_on["pow_enabled"] is True
            assert pow_on["status"] == "pow_mitigating"
            assert pow_on["suggested_effort"] >= 100
            assert pow_on["flood_throttled_pct"] >= 80.0
            assert pow_on["legit_survival_pct"] >= 95.0
            assert pow_on["legit_survival_latency_ms"] < unprotected_latency * 0.5
            assert "HiddenServicePoWDefensesEnabled 1" in pow_on["torrc_directives"]
            assert "HiddenServicePoWQueueRate 250" in pow_on["torrc_directives"]
            assert "HiddenServicePoWQueueBurst 2500" in pow_on["torrc_directives"]
            if shutil.which("tor"):
                assert pow_on["tor_verify_config_ok"] is True

            # 5. Also enable HiddenServiceEnableIntroDoSDefense alongside Equi-X PoW
            combo_res = await client.post(
                "/api/v1/geo/onion-pow/defense",
                json={
                    "intro_dos_enabled": True,
                    "intro_dos_rate_per_sec": 30,
                    "intro_dos_burst_per_sec": 240,
                    "topology_id": topo_id,
                },
                headers=headers,
            )
            assert combo_res.status_code == 200, combo_res.text
            combo_pow = combo_res.json()["onion_pow"]
            assert combo_pow["pow_enabled"] is True
            assert combo_pow["intro_dos_enabled"] is True
            assert "HiddenServiceEnableIntroDoSDefense 1" in combo_pow["torrc_directives"]
            assert "HiddenServiceEnableIntroDoSRatePerSec 30" in combo_pow["torrc_directives"]
            assert "HiddenServiceEnableIntroDoSBurstPerSec 240" in combo_pow["torrc_directives"]

            # 6. Verify events were recorded on the EventBus
            ev_res = await client.get("/api/v1/events?limit=30")
            assert ev_res.status_code == 200
            ev_types = {e["event_type"] for e in ev_res.json()["events"]}
            assert "geo.onion_flood_updated" in ev_types
            assert "geo.onion_pow_updated" in ev_types

            # 7. Reset geo infrastructure cleanly
            rst = await client.post("/api/v1/geo/reset", json={}, headers=headers)
            assert rst.status_code == 200
            rst_pow = rst.json()["onion_pow"]
            assert rst_pow["flood_active"] is False
            assert rst_pow["pow_enabled"] is False
            assert rst_pow["intro_dos_enabled"] is False
            assert rst_pow["status"] == "idle"
