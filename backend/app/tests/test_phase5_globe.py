"""Phase 5 (Globe Mode) backend projection math, runtime status events, and layout isolation tests."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.event_types import EventSeverity, SubjectRef
from app.core.provenance import Mode
from app.main import create_app
from app.network.links import LinkModel
from app.network.nodes import GeoPosition, NodeLayout, NodeModel
from app.network.topology import TopologyModel
from app.protocols.registry import Execution, NodeKind
from app.visualization.globe import (
    GLOBE_RADIUS,
    cartesian_to_lat_lon,
    compute_arc_apex_altitude,
    deterministic_illustrative_geo,
    great_circle_distance_rad,
    lat_lon_to_cartesian,
    project_topology_for_globe,
    resolve_node_geo,
)


def _make_settings(tmp_path: Path) -> Settings:
    runtime = tmp_path / "runtime"
    data = tmp_path / "data"
    return Settings(
        env="development",
        runtime_dir=runtime,
        data_dir=data,
        capture_dir=tmp_path / "captures",
        report_dir=tmp_path / "reports",
        log_dir=tmp_path / "logs",
        database_url=f"sqlite+aiosqlite:///{data / 'onyx_p5_test.db'}",
        resource_sample_interval_s=60.0,
    )


def test_lat_lon_to_cartesian_cardinal_points_and_round_trip() -> None:
    # North Pole
    nx, ny, nz = lat_lon_to_cartesian(90.0, 0.0, radius=2.0)
    assert math.isclose(nx, 0.0, abs_tol=1e-9)
    assert math.isclose(ny, 2.0, abs_tol=1e-9)
    assert math.isclose(nz, 0.0, abs_tol=1e-9)

    # South Pole
    sx, sy, sz = lat_lon_to_cartesian(-90.0, 0.0, radius=2.0)
    assert math.isclose(sx, 0.0, abs_tol=1e-9)
    assert math.isclose(sy, -2.0, abs_tol=1e-9)
    assert math.isclose(sz, 0.0, abs_tol=1e-9)

    # Prime Meridian / Equator -> (+r, 0, 0)
    ex, ey, ez = lat_lon_to_cartesian(0.0, 0.0, radius=1.5)
    assert math.isclose(ex, 1.5, abs_tol=1e-9)
    assert math.isclose(ey, 0.0, abs_tol=1e-9)
    assert math.isclose(ez, 0.0, abs_tol=1e-9)

    # 90° East -> (0, 0, -r) and 90° West -> (0, 0, +r)
    east = lat_lon_to_cartesian(0.0, 90.0, radius=1.0)
    assert math.isclose(east[0], 0.0, abs_tol=1e-9)
    assert math.isclose(east[1], 0.0, abs_tol=1e-9)
    assert math.isclose(east[2], -1.0, abs_tol=1e-9)

    west = lat_lon_to_cartesian(0.0, -90.0, radius=1.0)
    assert math.isclose(west[0], 0.0, abs_tol=1e-9)
    assert math.isclose(west[1], 0.0, abs_tol=1e-9)
    assert math.isclose(west[2], 1.0, abs_tol=1e-9)

    # Round-trip inversion across representative global cities
    samples = [
        (50.1109, 8.6821),   # Frankfurt
        (37.7749, -122.4194),  # San Francisco
        (-33.8688, 151.2093),  # Sydney
        (35.6762, 139.6503),   # Tokyo
        (-23.5505, -46.6333),  # Sao Paulo
        (0.0, 0.0),
    ]
    for lat, lon in samples:
        x, y, z = lat_lon_to_cartesian(lat, lon, radius=2.0)
        assert math.isclose(math.sqrt(x * x + y * y + z * z), 2.0, abs_tol=1e-9)
        r_lat, r_lon = cartesian_to_lat_lon(x, y, z)
        assert math.isclose(r_lat, lat, abs_tol=1e-6)
        assert math.isclose(r_lon, lon, abs_tol=1e-6)


def test_great_circle_distance_and_arc_altitude_monotonicity() -> None:
    d_zero = great_circle_distance_rad(40.0, -74.0, 40.0, -74.0)
    d_short = great_circle_distance_rad(50.1, 8.6, 48.8, 2.3)
    d_transatlantic = great_circle_distance_rad(40.7, -74.0, 51.5, -0.1)
    d_antipodal = great_circle_distance_rad(0.0, 0.0, 0.0, 180.0)

    assert math.isclose(d_zero, 0.0, abs_tol=1e-9)
    assert math.isclose(d_antipodal, math.pi, abs_tol=1e-9)
    assert d_zero < d_short < d_transatlantic < d_antipodal

    a_zero = compute_arc_apex_altitude(d_zero, radius=GLOBE_RADIUS)
    a_short = compute_arc_apex_altitude(d_short, radius=GLOBE_RADIUS)
    a_long = compute_arc_apex_altitude(d_transatlantic, radius=GLOBE_RADIUS)
    a_max = compute_arc_apex_altitude(d_antipodal, radius=GLOBE_RADIUS)
    assert a_zero < a_short < a_long < a_max


def test_deterministic_illustrative_geo_and_topology_projection() -> None:
    g1 = deterministic_illustrative_geo("node_abc", NodeKind.GUARD)
    g2 = deterministic_illustrative_geo("node_abc", NodeKind.GUARD)
    assert g1 == g2
    assert g1.basis == "illustrative"
    assert -90.0 <= g1.lat <= 90.0
    assert -180.0 <= g1.lon <= 180.0

    now = datetime.now(UTC)
    declared_topo = TopologyModel(
        id="top_decl",
        name="declared-demo",
        version=1,
        nodes=[
            NodeModel(
                id="n1",
                name="guard-01",
                kind=NodeKind.GUARD,
                execution=Execution.TOR_PROCESS,
                layout=NodeLayout(
                    architect=(100.0, 100.0),
                    globe=GeoPosition(lat=50.1, lon=8.6, basis="declared"),
                ),
            ),
            NodeModel(
                id="n2",
                name="exit-01",
                kind=NodeKind.EXIT,
                execution=Execution.TOR_PROCESS,
                layout=NodeLayout(
                    architect=(300.0, 100.0),
                    globe=GeoPosition(lat=40.7, lon=-74.0, basis="declared"),
                ),
            ),
        ],
        links=[LinkModel(id="l1", a="n1", b="n2", kind="wan")],
        created_at=now,
        updated_at=now,
    )
    proj_decl = project_topology_for_globe(declared_topo)
    assert proj_decl.has_illustrative_geo is False
    assert len(proj_decl.nodes) == 2
    assert len(proj_decl.arcs) == 1
    assert proj_decl.arcs[0].apex_altitude > 0.04

    # Adding a node without explicit globe layout triggers fallback illustrative placement
    unset_node = NodeModel(
        id="n3",
        name="client-01",
        kind=NodeKind.TOR_CLIENT,
        execution=Execution.TOR_PROCESS,
        layout=NodeLayout(architect=(50.0, 200.0)),
    )
    geo, is_fallback = resolve_node_geo(unset_node)
    assert is_fallback is True
    assert geo.basis == "illustrative"

    mixed_topo = declared_topo.model_copy(update={"nodes": [*declared_topo.nodes, unset_node]})
    proj_mixed = project_topology_for_globe(mixed_topo)
    assert proj_mixed.has_illustrative_geo is True


def test_globe_layout_update_preserves_architect_and_status_event_streams_over_ws(
    tmp_path: Path,
) -> None:
    settings = _make_settings(tmp_path)
    app = create_app(settings)

    with TestClient(app) as client:
        token = settings.resolved_api_token_file.read_text(encoding="utf-8").strip()
        auth = {"Authorization": f"Bearer {token}"}

        # Create topology with explicit Architect coordinates
        res = client.post(
            "/api/v1/topologies",
            headers=auth,
            json={
                "name": "p5-sync-test",
                "tor_backend": "namespaced",
                "nodes": [
                    {
                        "id": "node_g1",
                        "name": "guard-01",
                        "kind": "guard_relay",
                        "layout": {
                            "architect": [125.0, 240.0],
                            "globe": {"lat": 50.1, "lon": 8.6, "basis": "illustrative"},
                        },
                    }
                ],
                "links": [],
            },
        )
        assert res.status_code == 201, res.text
        topo = res.json()["topology"]
        topo_id = topo["id"]
        node_id = topo["nodes"][0]["id"]

        # Update ONLY globe coordinates; architect position must stay identical
        patch_res = client.patch(
            f"/api/v1/topologies/{topo_id}/nodes/{node_id}",
            headers={**auth, "If-Match": "1"},
            json={
                "layout": {
                    "architect": [125.0, 240.0],
                    "globe": {"lat": 35.68, "lon": 139.65, "basis": "declared"},
                }
            },
        )
        assert patch_res.status_code == 200, patch_res.text
        updated_node = patch_res.json()["node"]
        assert updated_node["layout"]["architect"] == [125.0, 240.0]
        assert updated_node["layout"]["globe"] == {
            "lat": 35.68,
            "lon": 139.65,
            "basis": "declared",
        }

        # Verify injected infra.node_status_changed event streams over /ws cleanly
        with client.websocket_connect("/ws", subprotocols=["onyx.v1"]) as ws:
            ws.send_json({"op": "subscribe", "topics": ["events"]})
            subscribed = ws.receive_json()
            assert subscribed["op"] == "subscribed"

            import asyncio

            # Publish a runtime status change directly through the app's EventBus
            portal = client.portal
            assert portal is not None
            envelope = portal.call(
                lambda: asyncio.create_task(
                    app.state.bus.publish(
                        event_type="infra.node_status_changed",
                        payload={
                            "node_id": node_id,
                            "status": "degraded",
                            "previous_status": "running",
                            "reason": "test-injected status transition",
                        },
                        source="test.phase5",
                        mode=Mode.REAL,
                        severity=EventSeverity.WARNING,
                        topology_id=topo_id,
                        subject=SubjectRef(node_id=node_id),
                    )
                )
            )
            assert envelope.seq >= 1

            frame = ws.receive_json()
            assert frame["op"] == "event"
            assert frame["event"]["event_type"] == "infra.node_status_changed"
            assert frame["event"]["subject"]["node_id"] == node_id
            assert frame["event"]["payload"]["status"] == "degraded"


def test_200_node_topology_creation_and_globe_projection(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    app = create_app(settings)

    nodes_payload = []
    links_payload = []
    for i in range(200):
        nid = f"node_perf_{i:03d}"
        kind = "guard_relay" if i % 3 == 0 else ("middle_relay" if i % 3 == 1 else "exit_relay")
        lat = -50.0 + ((i * 37) % 100)
        lon = -160.0 + ((i * 73) % 320)
        nodes_payload.append(
            {
                "id": nid,
                "name": f"sim-node-{i:03d}",
                "kind": kind,
                "execution": "simulated",
                "layout": {
                    "architect": [(i % 20) * 120.0, (i // 20) * 90.0],
                    "globe": {"lat": lat, "lon": lon, "basis": "illustrative"},
                },
            }
        )
        if i > 0:
            links_payload.append(
                {
                    "a": f"node_perf_{i - 1:03d}",
                    "b": nid,
                    "kind": "wan",
                }
            )

    with TestClient(app) as client:
        token = settings.resolved_api_token_file.read_text(encoding="utf-8").strip()
        res = client.post(
            "/api/v1/topologies",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "name": "perf-200-globe",
                "tor_backend": "namespaced",
                "nodes": nodes_payload,
                "links": links_payload,
            },
        )
        assert res.status_code == 201, res.text
        topo = TopologyModel.model_validate(res.json()["topology"])
        proj = project_topology_for_globe(topo)
        assert len(proj.nodes) == 200
        assert len(proj.arcs) == 199
        assert proj.has_illustrative_geo is True
        with pytest.raises(ValueError):
            lat_lon_to_cartesian(0.0, 0.0, radius=0.0)
