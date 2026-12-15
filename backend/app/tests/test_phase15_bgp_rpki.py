"""Phase 15 verification tests: BGP Prefix Hijacking, Asymmetric RAPTOR, RPKI/ROV & Counter-RAPTOR."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from app.core.config import Settings
from app.geo.bgp import (
    RoaEntry,
    compute_counter_raptor_guard_weights,
    compute_detour_added_rtt_ms,
    derive_lab_prefixes,
    evaluate_roa_validation,
    resolve_rogue_as_profile,
)
from app.main import create_app
from labd.journal import ResourceJournal
from labd.ops.common import LabRuntimeState
from labd.server import dispatch_rpc_sync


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


def test_phase15_bgp_prefix_derivation_roa_and_counter_raptor_weights() -> None:
    """Verify RFC 6811 ROA validation, more-specific prefix math, detour RTT, and Counter-RAPTOR weights."""
    legit, hijack = derive_lab_prefixes(lab_cidr="10.66.1.0/24", target_ip="10.66.1.12")
    assert legit == "10.66.1.0/24"
    assert hijack == "10.66.1.0/25"

    roa = RoaEntry(
        node_id="guard-1",
        node_name="guard-01",
        node_kind="guard_relay",
        origin_as="AS3303",
        country_code="CH",
        prefix="10.66.1.0/24",
        max_length=24,
        roa_protected=True,
    )

    v_both, msg_both = evaluate_roa_validation(
        announced_prefix="10.66.1.0/25",
        rogue_as="AS12389",
        roa=roa,
    )
    assert v_both == "invalid_origin_and_length"
    assert "REJECTED" in msg_both

    v_len, _ = evaluate_roa_validation(
        announced_prefix="10.66.1.0/25",
        rogue_as="AS3303",
        roa=roa,
    )
    assert v_len == "invalid_length"

    v_orig, _ = evaluate_roa_validation(
        announced_prefix="10.66.1.0/24",
        rogue_as="AS4134",
        roa=roa,
    )
    assert v_orig == "invalid_origin"

    v_ok, _ = evaluate_roa_validation(
        announced_prefix="10.66.1.0/24",
        rogue_as="AS3303",
        roa=roa,
    )
    assert v_ok == "valid"

    # Detour via Moscow (RU) for US->DE path adds realistic fiber propagation RTT
    detour = compute_detour_added_rtt_ms(
        src_lat=39.04,
        src_lon=-77.48,
        dst_lat=50.11,
        dst_lon=8.68,
        rogue_lat=55.75,
        rogue_lon=37.61,
    )
    assert detour >= 10.0

    # Counter-RAPTOR guard weighting penalizes hijacked/same-AS guard and promotes resilient guard
    node_meta = {
        "g1": {
            "node_id": "g1",
            "name": "guard-01",
            "kind": "guard_relay",
            "as_number": "AS3356",
            "country_code": "US",
            "jurisdiction_bloc": "five_eyes",
            "lat": 39.04,
            "lon": -77.48,
        },
        "g2": {
            "node_id": "g2",
            "name": "guard-02",
            "kind": "guard_relay",
            "as_number": "AS3303",
            "country_code": "CH",
            "jurisdiction_bloc": "non_aligned",
            "lat": 47.37,
            "lon": 8.54,
        },
    }
    rogue = resolve_rogue_as_profile(rogue_country_code="RU")
    weights = compute_counter_raptor_guard_weights(
        node_meta=node_meta,
        rogue_as=rogue.as_number,
        rogue_country=rogue.code,
        rogue_lat=rogue.lat,
        rogue_lon=rogue.lon,
        rpki_enabled=True,
        compromised_guard_id="g1",
    )
    assert len(weights) == 2
    assert weights[0]["node_id"] == "g2"
    assert weights[0]["resilience_score"] > weights[1]["resilience_score"]
    assert abs(sum(float(w["selection_weight"]) for w in weights) - 1.0) < 0.01


def test_phase15_labd_bgp_route_rpc_validation(tmp_path: Path) -> None:
    """Verify labd rejects non-lab prefixes, invalid AS strings, and invalid namespace names."""
    journal = ResourceJournal(tmp_path / "journal.jsonl")
    state = LabRuntimeState(
        runtime_dir=tmp_path / "runtime",
        capture_dir=tmp_path / "captures",
        log_dir=tmp_path / "logs",
        journal=journal,
        lab_uid=1000,
        lab_gid=1000,
        lab_cidr="10.66.0.0/16",
        binaries={},
    )

    # Public prefix outside 10.66.0.0/16 must be rejected
    bad_prefix = dispatch_rpc_sync(
        state,
        json.dumps(
            {
                "id": "r1",
                "method": "route.apply_bgp_hijack",
                "params": {
                    "deployment_id": "dep_1234",
                    "ns": "onyx-abc123-n00",
                    "hijack_id": "bgp-ru-guard",
                    "announced_prefix": "8.8.8.0/24",
                    "rogue_as": "AS12389",
                    "asymmetric_raptor": True,
                },
            }
        ).encode(),
    )
    assert not bad_prefix.ok
    assert bad_prefix.error is not None
    assert bad_prefix.error.code == "INVALID_PARAMS"

    # Malformed AS number must be rejected
    bad_as = dispatch_rpc_sync(
        state,
        json.dumps(
            {
                "id": "r2",
                "method": "route.apply_bgp_hijack",
                "params": {
                    "deployment_id": "dep_1234",
                    "ns": "onyx-abc123-n00",
                    "hijack_id": "bgp-ru-guard",
                    "announced_prefix": "10.66.1.0/25",
                    "rogue_as": "ROGUE_INVALID",
                },
            }
        ).encode(),
    )
    assert not bad_as.ok
    assert bad_as.error is not None
    assert bad_as.error.code == "INVALID_PARAMS"

    # Non-onyx namespace must be rejected on clear
    bad_ns = dispatch_rpc_sync(
        state,
        json.dumps(
            {
                "id": "r3",
                "method": "route.clear_bgp_hijack",
                "params": {"ns": "host-root", "hijack_id": "bgp-ru-guard"},
            }
        ).encode(),
    )
    assert not bad_ns.ok
    assert bad_ns.error is not None
    assert bad_ns.error.code == "INVALID_PARAMS"


@pytest.mark.asyncio
async def test_phase15_bgp_raptor_and_rpki_counter_raptor_api_e2e(tmp_path: Path) -> None:
    """End-to-end API test for BGP Hijack, Asymmetric RAPTOR, RPKI ROV Deflection & Evacuation."""
    settings = _make_settings(tmp_path)
    app = create_app(settings)

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client,
    ):
        headers = await _auth_headers(client, settings.resolved_api_token_file)

        # 1. Build a multi-country topology with 2 Guards and 2 Exits
        built = await client.post(
            "/api/v1/geo/topologies/build",
            json={
                "name": "phase15-bgp-test",
                "tor_backend": "namespaced",
                "clients": 1,
                "bridges": 1,
                "guards": 2,
                "middles": 2,
                "exits": 2,
                "onion_services": 0,
                "authorities": 1,
                "country_codes": ["PK", "DE", "CH", "US", "GB", "SG", "JP"],
                "apply_physics": True,
            },
            headers=headers,
        )
        assert built.status_code == 201, built.text
        topo_id = built.json()["topology"]["id"]

        # 2. Verify /geo/state exposes bgp_hijack and rpki_defense (with ROAs & guard weights)
        st0 = await client.get(f"/api/v1/geo/state?topology_id={topo_id}")
        assert st0.status_code == 200
        d0 = st0.json()
        assert d0["bgp_hijack"]["status"] == "idle"
        assert d0["rpki_defense"]["enabled"] is False
        assert len(d0["rpki_defense"]["roa_entries"]) >= 4
        assert len(d0["rpki_defense"]["guard_weights"]) == 2

        # 3. Trigger BGP Prefix Hijack with Asymmetric AS Path (RAPTOR) enabled
        hj = await client.post(
            "/api/v1/geo/bgp/hijack",
            json={
                "rogue_country_code": "RU",
                "target_role": "guard",
                "asymmetric_raptor": True,
                "topology_id": topo_id,
            },
            headers=headers,
        )
        assert hj.status_code == 200, hj.text
        hj_data = hj.json()
        assert hj_data["deflected"] is False
        assert hj_data["bgp_hijack"]["active"] is True
        assert hj_data["bgp_hijack"]["status"] == "hijacked"
        assert hj_data["bgp_hijack"]["rogue_as"] == "AS12389"
        assert hj_data["bgp_hijack"]["asymmetric_raptor"] is True
        assert hj_data["bgp_hijack"]["detour_added_rtt_ms"] > 0
        alert = hj_data["correlation_risk_alert"]
        assert alert["severity"] == "critical"
        assert "reverse_tcp_ack" in alert["observed_directions"]
        compromised_guard_id = hj_data["bgp_hijack"]["target_node_id"]

        # Verify critical BGP hijack risk appears at the top of jurisdiction_risks
        st1 = await client.get(f"/api/v1/geo/state?topology_id={topo_id}")
        risks = st1.json()["jurisdiction_risks"]
        assert any(r["source_kind"] == "bgp_hijack" and r["risk_level"] == "critical" for r in risks)

        # 4. Enable RPKI / ROV + Counter-RAPTOR -> automates ONYX circuit evacuation!
        rpki_on = await client.post(
            "/api/v1/geo/rpki/toggle",
            json={"enabled": True, "topology_id": topo_id},
            headers=headers,
        )
        assert rpki_on.status_code == 200, rpki_on.text
        rpki_data = rpki_on.json()
        assert rpki_data["evacuated"] is True
        assert rpki_data["bgp_hijack"]["active"] is False
        assert rpki_data["bgp_hijack"]["status"] == "evacuated"
        evac = rpki_data["rpki_defense"]["evacuated_circuit"]
        assert evac is not None
        assert evac["new_guard_id"] != compromised_guard_id
        assert len(evac["evacuated_path_node_ids"]) >= 3
        assert len(rpki_data["rpki_defense"]["deflected_announcements"]) >= 1

        # 5. Attempt a new BGP Prefix Hijack while RPKI / ROV is enabled -> live deflection!
        deflected = await client.post(
            "/api/v1/geo/bgp/hijack",
            json={
                "rogue_country_code": "CN",
                "target_role": "exit",
                "asymmetric_raptor": False,
                "topology_id": topo_id,
            },
            headers=headers,
        )
        assert deflected.status_code == 200, deflected.text
        def_data = deflected.json()
        assert def_data["deflected"] is True
        assert def_data["bgp_hijack"]["active"] is False
        assert def_data["bgp_hijack"]["status"] == "deflected"
        assert def_data["bgp_hijack"]["rov_verdict"] == "invalid_origin_and_length"

        # 6. Toggle RPKI OFF, toggle Asymmetric RAPTOR, withdraw hijack, and clean reset
        await client.post(
            "/api/v1/geo/rpki/toggle",
            json={"enabled": False, "topology_id": topo_id},
            headers=headers,
        )
        rap = await client.post(
            "/api/v1/geo/bgp/raptor",
            json={"enabled": False, "topology_id": topo_id},
            headers=headers,
        )
        assert rap.status_code == 200
        assert rap.json()["bgp_hijack"]["asymmetric_raptor"] is False

        clr = await client.post(
            "/api/v1/geo/bgp/clear",
            json={"topology_id": topo_id},
            headers=headers,
        )
        assert clr.status_code == 200
        assert clr.json()["bgp_hijack"]["status"] == "idle"

        rst = await client.post("/api/v1/geo/reset", headers=headers)
        assert rst.status_code == 200
        assert rst.json()["bgp_hijack"]["status"] == "idle"
        assert rst.json()["rpki_defense"]["enabled"] is False
