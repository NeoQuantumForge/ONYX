"""Phase 18 unit & integration tests: Live World (Onionoo), 1..N Multi-Country Scaling & Agency Tradecraft."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.geo.live_world import (
    ONIONOO_CACHE_FILENAME,
    aggregate_onionoo_payloads,
    load_cached_onionoo_snapshot,
)
from app.main import create_app


@pytest.fixture
async def phase18_client(tmp_path: Path) -> AsyncIterator[tuple[AsyncClient, str]]:
    runtime = tmp_path / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        runtime_dir=runtime,
        db_path=tmp_path / "onyx_phase18.db",
        capture_dir=tmp_path / "captures",
        reports_dir=tmp_path / "reports",
        experiments_dir=tmp_path / "experiments",
        api_token_file=runtime / "api-token",
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        token = (runtime / "api-token").read_text(encoding="utf-8").strip()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
            ex = await client.post("/api/v1/auth/exchange", json={"token": token})
            assert ex.status_code == 200
            csrf = ex.json()["csrf_token"]
            yield client, csrf


@pytest.mark.asyncio
async def test_phase18_live_world_defaults_off_and_toggles_cleanly(
    phase18_client: tuple[AsyncClient, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Live World Mode must boot OFF (Default Demo), fetch/cache only when ON, and restore Demo when OFF."""
    client, csrf = phase18_client
    headers = {"X-ONYX-CSRF": csrf}

    # 1. Verify boot default is OFF (Default Demo) with zero external requests
    st0 = await client.get("/api/v1/geo/state")
    assert st0.status_code == 200
    lw0 = st0.json()["live_world"]
    assert lw0["enabled"] is False
    assert lw0["source"] == "demo"

    # 2. Mock Onionoo network fetch and switch ON explicitly
    mock_summary = {
        "relays": [{"n": f"R{i}"} for i in range(6000)],
        "bridges": [{"h": f"B{i}"} for i in range(1800)],
    }
    mock_details = {
        "relays": [
            {
                "country": "de",
                "as": "AS24940",
                "as_name": "Hetzner Online GmbH",
                "consensus_weight_fraction": 0.34,
                "flags": ["Fast", "Guard", "Running", "Exit"],
            },
            {
                "country": "us",
                "as": "AS14061",
                "as_name": "DigitalOcean",
                "consensus_weight_fraction": 0.22,
                "flags": ["Fast", "Guard", "Running"],
            },
            {
                "country": "br",
                "as": "AS26599",
                "as_name": "Telefonica Brasil",
                "consensus_weight_fraction": 0.08,
                "flags": ["Fast", "Running"],
            },
            {
                "country": "sg",
                "as": "AS7473",
                "as_name": "Singtel",
                "consensus_weight_fraction": 0.12,
                "flags": ["Fast", "Exit", "Running"],
            },
        ]
    }
    aggregated = aggregate_onionoo_payloads(mock_summary, mock_details)
    assert aggregated["total_relays"] == 6000
    assert aggregated["total_bridges"] == 1800
    assert "DE" in aggregated["country_weights"]
    assert aggregated["country_weights"]["DE"]["consensus_weight_pct"] > 40.0
    assert len(aggregated["asn_shares"]) >= 3

    async def _fake_fetch(
        cache_path: Path,
        *,
        force_refresh: bool = False,
        timeout_s: float = 10.0,
    ) -> tuple[dict[str, Any] | None, str, str | None]:
        from app.geo.live_world import save_cached_onionoo_snapshot

        save_cached_onionoo_snapshot(cache_path, aggregated)
        return aggregated, "onionoo_live", None

    monkeypatch.setattr("app.geo.service.fetch_live_onionoo_snapshot", _fake_fetch)

    on_res = await client.post(
        "/api/v1/geo/live-world/toggle",
        json={"enabled": True, "force_refresh": False},
        headers=headers,
    )
    assert on_res.status_code == 200
    lw_on = on_res.json()["live_world"]
    assert lw_on["enabled"] is True
    assert lw_on["source"] == "onionoo_live"
    assert lw_on["mode"] == "real"
    assert lw_on["total_relays"] == 6000
    assert "DE" in lw_on["country_weights"]
    assert "SG" in lw_on["country_weights"]
    assert Path(lw_on["cache_path"]).name == ONIONOO_CACHE_FILENAME
    assert load_cached_onionoo_snapshot(Path(lw_on["cache_path"])) is not None

    # 3. Switching back OFF immediately restores Default Demo topology mode
    off_res = await client.post(
        "/api/v1/geo/live-world/toggle",
        json={"enabled": False},
        headers=headers,
    )
    assert off_res.status_code == 200
    lw_off = off_res.json()["live_world"]
    assert lw_off["enabled"] is False
    assert lw_off["source"] == "demo"
    assert lw_off["total_relays"] == 0


@pytest.mark.asyncio
async def test_phase18_multi_country_1_to_n_scaling_all_continents(
    phase18_client: tuple[AsyncClient, str],
) -> None:
    """Verify 1..N multi-instance scaling across RU, CN, AU, BR, AR, DE, SG & US with fiber physics."""
    client, csrf = phase18_client
    headers = {"X-ONYX-CSRF": csrf}

    build_res = await client.post(
        "/api/v1/geo/topologies/build",
        json={
            "name": "phase18-8nation-scaling",
            "tor_backend": "namespaced",
            "clients": 2,
            "bridges": 2,
            "guards": 4,
            "middles": 4,
            "exits": 3,
            "onion_services": 2,
            "authorities": 2,
            "country_codes": ["RU", "CN", "AU", "BR", "AR", "DE", "SG", "US"],
            "role_countries": {
                "clients": ["CN", "RU"],
                "bridges": ["SG", "DE"],
                "guards": ["DE", "BR", "SG", "AU"],
                "middles": ["AR", "AU", "BR", "DE"],
                "exits": ["US", "AU", "DE"],
                "onion_services": ["BR", "AR"],
            },
            "apply_physics": True,
        },
        headers=headers,
    )
    assert build_res.status_code == 201
    body = build_res.json()
    topo_id = body["topology"]["id"]
    geo_nodes = body["geo_state"]["nodes"]
    represented_cc = {meta["country_code"] for meta in geo_nodes.values()}
    for required_cc in ("RU", "CN", "AU", "BR", "AR", "DE", "SG", "US"):
        assert required_cc in represented_cc, f"Missing nominated country {required_cc}"
    assert body["node_count"] >= 20
    assert len(body["geo_state"]["link_physics"]) > 0

    # Verify distance physics endpoint applies cleanly
    phys_res = await client.post(
        f"/api/v1/geo/topologies/{topo_id}/apply-physics",
        headers=headers,
    )
    assert phys_res.status_code == 200
    assert phys_res.json()["total_links_computed"] > 0


@pytest.mark.asyncio
async def test_phase18_intelligence_agency_profiles_and_five_operations(
    phase18_client: tuple[AsyncClient, str],
) -> None:
    """Verify Five/Nine/Fourteen Eyes, Sovereign DPI, Custom Coalition & all 5 agency operations."""
    client, csrf = phase18_client
    headers = {"X-ONYX-CSRF": csrf}

    # Build multi-country topology first
    built = await client.post(
        "/api/v1/geo/topologies/build",
        json={
            "name": "phase18-agency-lab",
            "tor_backend": "namespaced",
            "clients": 1,
            "bridges": 1,
            "guards": 2,
            "middles": 3,
            "exits": 2,
            "onion_services": 1,
            "authorities": 2,
            "country_codes": ["CN", "DE", "US", "GB", "SG", "BR", "AU", "RU"],
            "apply_physics": True,
        },
        headers=headers,
    )
    assert built.status_code == 201
    topo_id = built.json()["topology"]["id"]

    # 1. Switch profiles: Five Eyes -> Fourteen Eyes -> Sovereign DPI -> Custom
    for pid, custom in [
        ("five_eyes", None),
        ("nine_eyes", None),
        ("fourteen_eyes", None),
        ("sovereign_dpi", None),
        ("custom", ["US", "DE", "RU", "CN"]),
    ]:
        pr = await client.post(
            "/api/v1/geo/agency/profile",
            json={"profile_id": pid, "custom_countries": custom, "topology_id": topo_id},
            headers=headers,
        )
        assert pr.status_code == 200
        ag = pr.json()["agency_tradecraft"]
        assert ag["active_profile"] == pid
        if custom:
            assert set(ag["active_country_codes"]) == set(custom)

    # 2. Subsea Cable Passive Tapping vs Disjoint/Satellite Mitigation
    tap_atk = await client.post(
        "/api/v1/geo/agency/operation",
        json={"operation_id": "subsea_tap", "action": "attack", "cable_id": "marea", "topology_id": topo_id},
        headers=headers,
    )
    assert tap_atk.status_code == 200
    assert tap_atk.json()["operation"]["correlation_confidence_pct"] > 90.0

    tap_mit = await client.post(
        "/api/v1/geo/agency/operation",
        json={
            "operation_id": "subsea_tap",
            "action": "mitigate",
            "cable_id": "marea",
            "topology_id": topo_id,
        },
        headers=headers,
    )
    assert tap_mit.status_code == 200
    assert tap_mit.json()["operation"]["mitigated"] is True
    assert tap_mit.json()["operation"]["correlation_confidence_pct"] < 20.0

    # 3. Satellite Jamming/Spoofing vs Multi-Constellation/Subsea Failover
    sat_atk = await client.post(
        "/api/v1/geo/agency/operation",
        json={
            "operation_id": "satellite_jam_spoof",
            "action": "attack",
            "satellite_id": "leo-atlantic-1",
            "spoof_mode": "jamming",
            "topology_id": topo_id,
        },
        headers=headers,
    )
    assert sat_atk.status_code == 200
    assert sat_atk.json()["operation"]["packet_loss_pct"] >= 70.0

    sat_mit = await client.post(
        "/api/v1/geo/agency/operation",
        json={
            "operation_id": "satellite_jam_spoof",
            "action": "mitigate",
            "satellite_id": "leo-atlantic-1",
            "topology_id": topo_id,
        },
        headers=headers,
    )
    assert sat_mit.status_code == 200
    assert sat_mit.json()["operation"]["packet_loss_pct"] < 1.0

    # 4. Active Flow Watermarking vs S26 Kernel Shaping + CIRCPAD
    wm_atk = await client.post(
        "/api/v1/geo/agency/operation",
        json={"operation_id": "flow_watermark", "action": "attack", "topology_id": topo_id},
        headers=headers,
    )
    assert wm_atk.status_code == 200
    assert wm_atk.json()["operation"]["watermark_snr_db"] > 10.0

    wm_mit = await client.post(
        "/api/v1/geo/agency/operation",
        json={"operation_id": "flow_watermark", "action": "mitigate", "topology_id": topo_id},
        headers=headers,
    )
    assert wm_mit.status_code == 200
    assert wm_mit.json()["operation"]["watermark_snr_db"] < 0.0

    # 5. Onion Intro-Point Intersection & Guard Discovery vs Vanguards
    og_atk = await client.post(
        "/api/v1/geo/agency/operation",
        json={"operation_id": "onion_guard_discovery", "action": "attack", "topology_id": topo_id},
        headers=headers,
    )
    assert og_atk.status_code == 200
    assert og_atk.json()["operation"]["guard_discovery_prob_pct"] > 80.0

    og_mit = await client.post(
        "/api/v1/geo/agency/operation",
        json={"operation_id": "onion_guard_discovery", "action": "mitigate", "topology_id": topo_id},
        headers=headers,
    )
    assert og_mit.status_code == 200
    assert og_mit.json()["operation"]["guard_discovery_prob_pct"] < 10.0
    assert len(og_mit.json()["operation"]["vanguard_layer2_node_ids"]) >= 1

    # 6. Rogue Exit SSL-Stripping/DNS Tampering vs End-to-End .onion Isolation
    ex_atk = await client.post(
        "/api/v1/geo/agency/operation",
        json={"operation_id": "rogue_exit_tamper", "action": "attack", "topology_id": topo_id},
        headers=headers,
    )
    assert ex_atk.status_code == 200
    assert ex_atk.json()["operation"]["cleartext_leak_alerts"] > 0

    ex_mit = await client.post(
        "/api/v1/geo/agency/operation",
        json={"operation_id": "rogue_exit_tamper", "action": "mitigate", "topology_id": topo_id},
        headers=headers,
    )
    assert ex_mit.status_code == 200
    assert ex_mit.json()["operation"]["cleartext_leak_alerts"] == 0

    # 7. Reset returns clean baseline
    rst = await client.post("/api/v1/geo/reset", json={}, headers=headers)
    assert rst.status_code == 200
    assert rst.json()["agency_tradecraft"]["active_attack_count"] == 0
    assert rst.json()["live_world"]["enabled"] is False
