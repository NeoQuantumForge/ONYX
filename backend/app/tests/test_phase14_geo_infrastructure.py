"""Phase 14 verification tests: Geo-Infrastructure, Subsea Cables, Satellites, DPI & Conflux."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from app.core.config import Settings
from app.geo.cables import build_default_cables, export_submarine_cables_geojson
from app.geo.countries import (
    COUNTRIES_BY_CODE,
    COUNTRIES_CATALOGUE,
    evaluate_path_jurisdiction_risk,
)
from app.geo.physics import compute_link_physics, haversine_km
from app.geo.satellites import build_default_satellites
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


def test_phase14_countries_as_and_jurisdiction_risk() -> None:
    """Verify offline country catalog, AS metadata, and 5/9/14-Eyes risk evaluation."""
    assert len(COUNTRIES_CATALOGUE) >= 45
    assert COUNTRIES_BY_CODE["US"].jurisdiction_bloc == "five_eyes"
    assert COUNTRIES_BY_CODE["GB"].jurisdiction_bloc == "five_eyes"
    assert COUNTRIES_BY_CODE["FR"].jurisdiction_bloc == "nine_eyes"
    assert COUNTRIES_BY_CODE["DE"].jurisdiction_bloc == "fourteen_eyes"
    assert COUNTRIES_BY_CODE["CH"].jurisdiction_bloc == "non_aligned"
    assert COUNTRIES_BY_CODE["PK"].as_number.startswith("AS")

    # Same country / same AS -> CRITICAL
    crit = evaluate_path_jurisdiction_risk(
        guard_country="DE",
        guard_as="AS24940",
        guard_bloc="fourteen_eyes",
        exit_country="DE",
        exit_as="AS24940",
        exit_bloc="fourteen_eyes",
    )
    assert crit["risk_level"] == "critical"

    # Both Five Eyes (different countries) -> HIGH
    high = evaluate_path_jurisdiction_risk(
        guard_country="US",
        guard_as="AS3356",
        guard_bloc="five_eyes",
        exit_country="GB",
        exit_as="AS5089",
        exit_bloc="five_eyes",
    )
    assert high["risk_level"] == "high"

    # Disjoint Non-Aligned -> LOW
    low = evaluate_path_jurisdiction_risk(
        guard_country="CH",
        guard_as="AS3303",
        guard_bloc="non_aligned",
        exit_country="SG",
        exit_as="AS7473",
        exit_bloc="non_aligned",
    )
    assert low["risk_level"] == "low"


def test_phase14_distance_physics_cable_cut_and_orbital_failover() -> None:
    """Verify ~200 km/ms fiber RTT physics, subsea cable failover, and LEO/MEO/GEO orbital failover."""
    cables = {c.id: c for c in build_default_cables()}
    satellites = {s.id: s for s in build_default_satellites()}

    # US (Ashburn) -> ES (Madrid) transatlantic corridor
    us = COUNTRIES_BY_CODE["US"]
    es = COUNTRIES_BY_CODE["ES"]
    gc_km = haversine_km(us.lat, us.lon, es.lat, es.lon)
    assert 5500.0 <= gc_km <= 6500.0

    # Baseline uses operational transatlantic subsea cable (~60-90 ms fiber RTT at ~200 km/ms)
    base = compute_link_physics(
        lat_a=us.lat,
        lon_a=us.lon,
        lat_b=es.lat,
        lon_b=es.lon,
        cables=cables,
        satellites=satellites,
    )
    assert base.transport_medium == "subsea_fiber"
    assert base.cable_id in ("marea", "dunant", "grace-hopper", "tat-14")
    assert 50.0 <= base.rtt_ms <= 120.0
    assert base.jitter_ms >= 0.8
    assert base.loss_pct == 0.0

    # Sever primary cable -> reroutes over alternate transatlantic subsea cable
    primary_id = base.cable_id
    assert primary_id is not None
    cables[primary_id].status = "severed"
    alt = compute_link_physics(
        lat_a=us.lat,
        lon_a=us.lon,
        lat_b=es.lat,
        lon_b=es.lon,
        cables=cables,
        satellites=satellites,
    )
    assert alt.transport_medium == "subsea_fiber"
    assert alt.cable_id is not None and alt.cable_id != primary_id
    assert alt.failover_active is True

    # Sever ALL transatlantic cables -> automatic failover to LEO satellite (25-45 ms + ISL)
    for cid in ("marea", "dunant", "grace-hopper", "tat-14"):
        cables[cid].status = "severed"
    leo_fo = compute_link_physics(
        lat_a=us.lat,
        lon_a=us.lon,
        lat_b=es.lat,
        lon_b=es.lon,
        cables=cables,
        satellites=satellites,
    )
    assert leo_fo.transport_medium == "leo_satellite"
    assert leo_fo.satellite_shell == "LEO"
    assert 25.0 <= leo_fo.rtt_ms <= 90.0
    assert 4.0 <= leo_fo.jitter_ms <= 9.0

    # Disable entire LEO shell -> failover to MEO (120-150 ms)
    for s in satellites.values():
        if s.shell == "LEO":
            s.status = "offline"
    meo_fo = compute_link_physics(
        lat_a=us.lat,
        lon_a=us.lon,
        lat_b=es.lat,
        lon_b=es.lon,
        cables=cables,
        satellites=satellites,
    )
    assert meo_fo.transport_medium == "meo_satellite"
    assert meo_fo.satellite_shell == "MEO"
    assert 120.0 <= meo_fo.rtt_ms <= 155.0

    # Disable MEO shell -> failover to GEO (550-600 ms)
    for s in satellites.values():
        if s.shell == "MEO":
            s.status = "offline"
    geo_fo = compute_link_physics(
        lat_a=us.lat,
        lon_a=us.lon,
        lat_b=es.lat,
        lon_b=es.lon,
        cables=cables,
        satellites=satellites,
    )
    assert geo_fo.transport_medium == "geo_satellite"
    assert geo_fo.satellite_shell == "GEO"
    assert 550.0 <= geo_fo.rtt_ms <= 605.0

    # Disable GEO shell as well -> 100% packet loss (severed)
    for s in satellites.values():
        if s.shell == "GEO":
            s.status = "offline"
    dead = compute_link_physics(
        lat_a=us.lat,
        lon_a=us.lon,
        lat_b=es.lat,
        lon_b=es.lon,
        cables=cables,
        satellites=satellites,
    )
    assert dead.transport_medium == "severed"
    assert dead.loss_pct == 100.0


def test_phase14_labd_country_dpi_rpc_schema_validation(tmp_path: Path) -> None:
    """Verify onyx-labd strictly validates fw.apply_country_dpi and fw.clear_country_dpi params."""
    journal = ResourceJournal(tmp_path / "journal.jsonl")
    state = LabRuntimeState(
        runtime_dir=tmp_path,
        log_dir=tmp_path,
        journal=journal,
        lab_cidr="10.66.0.0/16",
        lab_uid=1000,
        lab_gid=1000,
    )

    # Reject invalid country code (shell injection attempt)
    bad_cc = dispatch_rpc_sync(
        state,
        json.dumps(
            {
                "id": "dpi-bad-1",
                "method": "fw.apply_country_dpi",
                "params": {
                    "deployment_id": "dep_abc12345",
                    "ns": "onyx-dep1-n1",
                    "country_code": "US;rm -rf /",
                    "mode": "full_blackout",
                },
            }
        ).encode(),
    )
    assert bad_cc.ok is False
    assert bad_cc.error is not None
    assert bad_cc.error.code == "INVALID_PARAMS"

    # Reject non-ONYX namespace
    bad_ns = dispatch_rpc_sync(
        state,
        json.dumps(
            {
                "id": "dpi-bad-2",
                "method": "fw.clear_country_dpi",
                "params": {
                    "ns": "host-default-ns",
                    "country_code": "PK",
                },
            }
        ).encode(),
    )
    assert bad_ns.ok is False
    assert bad_ns.error is not None
    assert bad_ns.error.code == "INVALID_PARAMS"


def test_phase14_submarine_cables_geojson_export() -> None:
    """Verify offline submarine cables GeoJSON contains all cables and landing stations."""
    fc = export_submarine_cables_geojson()
    assert fc["type"] == "FeatureCollection"
    cables = [f for f in fc["features"] if f["properties"]["feature_kind"] == "submarine_cable"]
    stations = [f for f in fc["features"] if f["properties"]["feature_kind"] == "landing_station"]
    assert len(cables) == 14
    assert len(stations) >= 35


@pytest.mark.asyncio
async def test_phase14_geo_api_end_to_end_lifecycle(tmp_path: Path) -> None:
    """E2E API test: multi-country builder, cables, satellites, DPI+WebTunnel, Conflux & Command Dock."""
    cfg = _make_settings(tmp_path)
    app = create_app(cfg)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
            headers = await _auth_headers(client, cfg.resolved_api_token_file)

            # 1. Countries & GeoJSON endpoints
            countries_res = await client.get("/api/v1/geo/countries")
            assert countries_res.status_code == 200
            assert countries_res.json()["count"] >= 45

            geojson_res = await client.get("/api/v1/geo/cables/geojson")
            assert geojson_res.status_code == 200
            assert geojson_res.json()["type"] == "FeatureCollection"

            # 2. Build Multi-Country Topology with exact node counts & fiber physics
            build_res = await client.post(
                "/api/v1/geo/topologies/build",
                json={
                    "name": "phase14-e2e-global",
                    "tor_backend": "namespaced",
                    "clients": 1,
                    "bridges": 1,
                    "guards": 2,
                    "middles": 2,
                    "exits": 2,
                    "onion_services": 1,
                    "authorities": 2,
                    "country_codes": ["PK", "DE", "US", "GB", "CH", "SG", "JP", "FR"],
                    "apply_physics": True,
                },
                headers=headers,
            )
            assert build_res.status_code == 201, build_res.text
            built = build_res.json()
            topo_id = built["topology"]["id"]
            # 1 client + 1 bridge + 2 guards + 2 middles + 2 exits + 1 HS + 2 auth + router + server = 13
            assert built["node_count"] == 13
            assert built["link_count"] >= 15
            nodes = built["topology"]["nodes"]
            client_node = next(n for n in nodes if n["kind"] == "tor_client")
            guard_node = next(n for n in nodes if n["kind"] == "guard_relay")

            # Verify country_code & AS number persisted in node config
            assert client_node["config"]["country_code"] == "PK"
            assert client_node["config"]["as_number"].startswith("AS")

            # 3. Pin individual node to Switzerland (CH)
            pin_res = await client.patch(
                f"/api/v1/geo/topologies/{topo_id}/nodes/{guard_node['id']}/country",
                json={"country_code": "CH", "apply_physics": True},
                headers=headers,
            )
            assert pin_res.status_code == 200, pin_res.text
            assert pin_res.json()["node"]["config"]["country_code"] == "CH"
            assert pin_res.json()["country"]["jurisdiction_bloc"] == "non_aligned"

            # 4. Toggle Submarine Cable OFF (Severed) -> ON (Operational)
            cut_res = await client.post(
                "/api/v1/geo/cables/marea/toggle",
                json={"status": "severed", "topology_id": topo_id},
                headers=headers,
            )
            assert cut_res.status_code == 200, cut_res.text
            assert cut_res.json()["status"] == "severed"
            assert "focus" in cut_res.json()

            restore_res = await client.post(
                "/api/v1/geo/cables/marea/toggle",
                json={"status": "operational", "topology_id": topo_id},
                headers=headers,
            )
            assert restore_res.status_code == 200
            assert restore_res.json()["status"] == "operational"

            # 5. Switch node transport to LEO -> MEO -> GEO & toggle LEO shell
            leo_res = await client.post(
                f"/api/v1/geo/nodes/{client_node['id']}/transport",
                json={"transport": "leo_satellite", "topology_id": topo_id},
                headers=headers,
            )
            assert leo_res.status_code == 200
            inc = list(leo_res.json()["incident_links"].values())
            assert inc and inc[0]["transport_medium"] == "leo_satellite"

            shell_off = await client.post(
                "/api/v1/geo/satellites/shell/LEO/toggle",
                json={"status": "offline", "topology_id": topo_id},
                headers=headers,
            )
            assert shell_off.status_code == 200
            assert shell_off.json()["status"] == "offline"
            # Incident links should now have failed over from LEO to MEO
            state_after_leo = (await client.get(f"/api/v1/geo/state?topology_id={topo_id}")).json()
            assert state_after_leo["satellite_shells"]["LEO"]["status"] == "offline"
            client_links = [
                lp
                for lp in state_after_leo["link_physics"].values()
                if lp["a"] == client_node["id"] or lp["b"] == client_node["id"]
            ]
            assert any(lp["transport_medium"] == "meo_satellite" for lp in client_links)

            await client.post(
                "/api/v1/geo/satellites/shell/LEO/toggle",
                json={"status": "operational", "topology_id": topo_id},
                headers=headers,
            )

            # 6. Countrywide Censorship (National DPI) & WebTunnel / Satellite Bypass
            dpi_res = await client.post(
                "/api/v1/geo/censorship/PK",
                json={"mode": "active_probing_obfs4_block", "topology_id": topo_id},
                headers=headers,
            )
            assert dpi_res.status_code == 200, dpi_res.text
            assert dpi_res.json()["censorship"]["effective_blocked"] is True

            wt_res = await client.post(
                "/api/v1/geo/censorship/PK/bypass",
                json={"method": "webtunnel", "topology_id": topo_id},
                headers=headers,
            )
            assert wt_res.status_code == 200, wt_res.text
            assert wt_res.json()["censorship"]["effective_blocked"] is False
            assert wt_res.json()["censorship"]["webtunnel_bridge_url"].startswith("https://")

            # Full Blackout still blocks WebTunnel until Satellite Bridge bypass is activated
            blk_res = await client.post(
                "/api/v1/geo/censorship/PK",
                json={"mode": "full_blackout", "topology_id": topo_id},
                headers=headers,
            )
            assert blk_res.status_code == 200
            assert blk_res.json()["censorship"]["effective_blocked"] is True

            sat_bp = await client.post(
                "/api/v1/geo/censorship/PK/bypass",
                json={"method": "satellite_bridge", "topology_id": topo_id},
                headers=headers,
            )
            assert sat_bp.status_code == 200
            assert sat_bp.json()["censorship"]["effective_blocked"] is False

            # 7. Conflux Dual-Leg Multipath (Proposal 329) + Performance Lab measurements
            cf_res = await client.post(
                "/api/v1/geo/conflux/enable",
                json={"topology_id": topo_id},
                headers=headers,
            )
            assert cf_res.status_code == 200, cf_res.text
            cf = cf_res.json()
            assert cf["enabled"] is True
            assert len(cf["leg_a_node_ids"]) >= 3
            assert len(cf["leg_b_node_ids"]) >= 3
            assert cf["leg_a_node_ids"][-1] == cf["leg_b_node_ids"][-1]  # Shared Exit
            assert cf["leg_a_node_ids"][1] != cf["leg_b_node_ids"][1]  # Disjoint Guards
            assert cf["combined_throughput_mbps"] > max(
                cf["leg_a_throughput_mbps"], cf["leg_b_throughput_mbps"]
            )

            # Verify Conflux measurements persisted for Performance Lab
            msr_res = await client.get("/api/v1/traffic/measurements?metric=conflux_combined_mbps")
            assert msr_res.status_code == 200
            assert len(msr_res.json()["measurements"]) >= 1

            # 8. Live Attack & Defence Command Dock (Timing Correlation, S24 Isolation, S25 Cover)
            for cmd_id in ("timing_correlation", "s24_node_isolation", "s25_cover_traffic", "tor_padding"):
                c_res = await client.post(
                    "/api/v1/geo/command",
                    json={"command_id": cmd_id, "topology_id": topo_id},
                    headers=headers,
                )
                assert c_res.status_code == 200, c_res.text
                assert c_res.json()["command"]["command_id"] == cmd_id

            # Verify EventBus persisted Phase 14 geo.* events
            ev_res = await client.get("/api/v1/events?limit=100")
            assert ev_res.status_code == 200
            ev_types = {e["event_type"] for e in ev_res.json()["events"]}
            assert "geo.cable_toggled" in ev_types
            assert "geo.satellite_toggled" in ev_types
            assert "geo.censorship_updated" in ev_types
            assert "geo.conflux_updated" in ev_types
            assert "geo.command_visual" in ev_types

            # 9. Clean reset
            reset_res = await client.post("/api/v1/geo/reset", headers=headers)
            assert reset_res.status_code == 200
            rst = reset_res.json()
            assert rst["conflux"]["enabled"] is False
            assert rst["active_commands"] == []
            assert rst["censorship"] == {}
