"""Phase 4 Network Architect unit and integration tests.

Covers:
- Protocol registry & execution constraints (NETWORK_MODEL.md §2.2-2.3)
- Every single topology validation rule (NETWORK_MODEL.md §2.4)
- CRUD REST API, optimistic concurrency (If-Match -> 409 TOPOLOGY_VERSION_CONFLICT),
  immutable revisions, duplicate, lossless JSON/YAML export->import hash equality,
  WebSocket event fan-out, and OpenAPI schema parity.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import ResourceProfile, Settings
from app.core.errors import OnyxError
from app.core.provenance import Mode
from app.infrastructure.capabilities import CapabilityReport, FeatureCapability, ToolProbe
from app.main import create_app
from app.network.links import LinkConditions, LinkModel
from app.network.nodes import GeoPosition, NodeLayout, NodeModel
from app.network.topology import TopologyModel, build_export_document
from app.network.validation import validate_topology
from app.protocols.registry import (
    Execution,
    NodeKind,
    validate_execution_for_kind,
    validate_node_config,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
GENERATED_TS = REPO_ROOT / "frontend" / "src" / "types" / "openapi.generated.ts"


def _make_capabilities(
    *,
    obfs4: bool = True,
    lyrebird: bool = False,
    webtunnel: bool = False,
    snowflake: bool = False,
) -> CapabilityReport:
    def _probe(name: str, found: bool) -> ToolProbe:
        return ToolProbe(name=name, binary=name, found=found, path=f"/usr/bin/{name}" if found else None)

    return CapabilityReport(
        deployment="native",
        runtime_dir="/tmp/onyx-rt",
        runtime_fstype="ext4",
        runtime_posix_ok=True,
        data_dir="/tmp/onyx-data",
        data_fstype="ext4",
        labd_reachable=False,
        labd_socket="/tmp/onyx-rt/labd.sock",
        unprivileged_userns_restricted=True,
        kernel_modules_present={"sch_netem": True},
        tools={
            "tor": _probe("tor", True),
            "tor_gencert": _probe("tor-gencert", True),
            "tshark": _probe("tshark", True),
            "dumpcap": _probe("dumpcap", True),
            "tcpdump": _probe("tcpdump", True),
            "ip": _probe("ip", True),
            "tc": _probe("tc", True),
            "nft": _probe("nft", True),
            "ethtool": _probe("ethtool", True),
            "obfs4proxy": _probe("obfs4proxy", obfs4),
            "lyrebird": _probe("lyrebird", lyrebird),
            "webtunnel": _probe("webtunnel", webtunnel),
            "snowflake_client": _probe("snowflake-client", snowflake),
            "docker": _probe("docker", True),
        },
        features={
            "topology_architect": FeatureCapability(
                capability="topology_architect",
                available=True,
                mode_scope=Mode.REAL,
                reason="ready",
            ),
        },
    )


def _valid_baseline_topology(
    *,
    tor_backend: str = "namespaced",
    lab_cidr: str = "10.66.1.0/24",
) -> TopologyModel:
    """Build a valid 14-node private Tor research topology (3 DAs, 7 relays, 2 clients, router, server)."""
    now = datetime.now(UTC)
    nodes: list[NodeModel] = [
        NodeModel(
            id="node_router",
            name="core-router",
            kind=NodeKind.ROUTER,
            execution=Execution.LAB_HOST,
            config=validate_node_config(NodeKind.ROUTER, {"address": "10.66.1.1"}),
            layout=NodeLayout(architect=(400.0, 260.0), globe=GeoPosition(lat=50.1, lon=8.6)),
        ),
        NodeModel(
            id="node_da1",
            name="da-01",
            kind=NodeKind.DIR_AUTH,
            execution=Execution.TOR_PROCESS,
            config=validate_node_config(NodeKind.DIR_AUTH, {"address": "10.66.1.11"}),
            layout=NodeLayout(architect=(100.0, 60.0), globe=GeoPosition(lat=52.5, lon=13.4)),
        ),
        NodeModel(
            id="node_da2",
            name="da-02",
            kind=NodeKind.DIR_AUTH,
            execution=Execution.TOR_PROCESS,
            config=validate_node_config(NodeKind.DIR_AUTH, {"address": "10.66.1.12"}),
            layout=NodeLayout(architect=(300.0, 60.0), globe=GeoPosition(lat=48.8, lon=2.3)),
        ),
        NodeModel(
            id="node_da3",
            name="da-03",
            kind=NodeKind.DIR_AUTH,
            execution=Execution.TOR_PROCESS,
            config=validate_node_config(NodeKind.DIR_AUTH, {"address": "10.66.1.13"}),
            layout=NodeLayout(architect=(500.0, 60.0), globe=GeoPosition(lat=47.3, lon=8.5)),
        ),
        NodeModel(
            id="node_g1",
            name="guard-01",
            kind=NodeKind.GUARD,
            execution=Execution.TOR_PROCESS,
            config=validate_node_config(NodeKind.GUARD, {"hsdir": True, "address": "10.66.1.21"}),
            layout=NodeLayout(architect=(100.0, 200.0), globe=GeoPosition(lat=51.5, lon=-0.1)),
        ),
        NodeModel(
            id="node_g2",
            name="guard-02",
            kind=NodeKind.GUARD,
            execution=Execution.TOR_PROCESS,
            config=validate_node_config(NodeKind.GUARD, {"address": "10.66.1.22"}),
            layout=NodeLayout(architect=(100.0, 320.0), globe=GeoPosition(lat=40.7, lon=-74.0)),
        ),
        NodeModel(
            id="node_g3",
            name="guard-03",
            kind=NodeKind.GUARD,
            execution=Execution.TOR_PROCESS,
            config=validate_node_config(NodeKind.GUARD, {"address": "10.66.1.23"}),
            layout=NodeLayout(architect=(100.0, 440.0), globe=GeoPosition(lat=59.3, lon=18.0)),
        ),
        NodeModel(
            id="node_m1",
            name="middle-01",
            kind=NodeKind.MIDDLE,
            execution=Execution.TOR_PROCESS,
            config=validate_node_config(NodeKind.MIDDLE, {"hsdir": True, "address": "10.66.1.31"}),
            layout=NodeLayout(architect=(320.0, 200.0), globe=GeoPosition(lat=52.3, lon=4.9)),
        ),
        NodeModel(
            id="node_m2",
            name="middle-02",
            kind=NodeKind.MIDDLE,
            execution=Execution.TOR_PROCESS,
            config=validate_node_config(NodeKind.MIDDLE, {"address": "10.66.1.32"}),
            layout=NodeLayout(architect=(320.0, 380.0), globe=GeoPosition(lat=45.4, lon=9.1)),
        ),
        NodeModel(
            id="node_e1",
            name="exit-01",
            kind=NodeKind.EXIT,
            execution=Execution.TOR_PROCESS,
            config=validate_node_config(NodeKind.EXIT, {"address": "10.66.1.41"}),
            layout=NodeLayout(architect=(560.0, 200.0), globe=GeoPosition(lat=37.7, lon=-122.4)),
        ),
        NodeModel(
            id="node_e2",
            name="exit-02",
            kind=NodeKind.EXIT,
            execution=Execution.TOR_PROCESS,
            config=validate_node_config(NodeKind.EXIT, {"address": "10.66.1.42"}),
            layout=NodeLayout(architect=(560.0, 380.0), globe=GeoPosition(lat=35.6, lon=139.7)),
        ),
        NodeModel(
            id="node_c1",
            name="client-01",
            kind=NodeKind.TOR_CLIENT,
            execution=Execution.TOR_PROCESS,
            config=validate_node_config(NodeKind.TOR_CLIENT, {"address": "10.66.1.51"}),
            layout=NodeLayout(architect=(20.0, 260.0), globe=GeoPosition(lat=43.6, lon=-79.3)),
        ),
        NodeModel(
            id="node_c2",
            name="client-02",
            kind=NodeKind.TOR_CLIENT,
            execution=Execution.TOR_PROCESS,
            config=validate_node_config(NodeKind.TOR_CLIENT, {"address": "10.66.1.52"}),
            layout=NodeLayout(architect=(20.0, 380.0), globe=GeoPosition(lat=48.1, lon=11.5)),
        ),
        NodeModel(
            id="node_s1",
            name="lab-http-01",
            kind=NodeKind.SERVER,
            execution=Execution.LAB_HOST,
            config=validate_node_config(NodeKind.SERVER, {"service_type": "http", "address": "10.66.1.101"}),
            layout=NodeLayout(architect=(720.0, 290.0), globe=GeoPosition(lat=50.1, lon=8.7)),
        ),
    ]
    links = [
        LinkModel(id=f"link_{idx}", a=node.id, b="node_router", kind="wan")
        for idx, node in enumerate(nodes)
        if node.id != "node_router"
    ]
    return TopologyModel(
        id="top_baseline",
        name="lab-small-14",
        description="14-node baseline topology",
        version=1,
        tor_backend=tor_backend,  # type: ignore[arg-type]
        lab_cidr=lab_cidr,
        nodes=nodes,
        links=links,
        created_at=now,
        updated_at=now,
    )


# ---------------------------------------------------------------------------
# Protocol Registry Unit Tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_protocol_registry_forbids_deploying_intro_and_rend_as_daemons() -> None:
    for kind in (NodeKind.INTRO_POINT, NodeKind.REND_POINT, NodeKind.SIMULATED_INFRA):
        validate_execution_for_kind(kind, Execution.SIMULATED)
        with pytest.raises(OnyxError) as exc_info:
            validate_execution_for_kind(kind, Execution.TOR_PROCESS)
        assert exc_info.value.code == "INVALID_NODE_EXECUTION"


@pytest.mark.unit
def test_protocol_registry_rejects_unknown_config_keys_and_bad_ports() -> None:
    with pytest.raises(OnyxError) as exc_info:
        validate_node_config(NodeKind.GUARD, {"unknown_torrc_directive": "bad"})
    assert exc_info.value.code == "INVALID_NODE_CONFIG"

    with pytest.raises(OnyxError) as exc_info2:
        validate_node_config(NodeKind.TOR_CLIENT, {"socks_port": 99999})
    assert exc_info2.value.code == "INVALID_NODE_CONFIG"


# ---------------------------------------------------------------------------
# Topology Validation Unit Tests (one test per rule in NETWORK_MODEL.md §2.4)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_validation_valid_14_node_baseline_passes_cleanly() -> None:
    topo = _valid_baseline_topology()
    report = validate_topology(
        topo,
        profile=ResourceProfile.RESEARCH,
        capabilities=_make_capabilities(),
        host_lab_cidr="10.66.0.0/16",
    )
    assert report.valid is True
    assert report.error_count == 0
    assert report.warning_count == 0
    assert report.tor_process_count == 12


@pytest.mark.unit
def test_validation_rule_unique_node_names() -> None:
    topo = _valid_baseline_topology()
    topo.nodes[5].name = topo.nodes[4].name
    report = validate_topology(
        topo,
        profile=ResourceProfile.RESEARCH,
        capabilities=_make_capabilities(),
        host_lab_cidr="10.66.0.0/16",
    )
    assert not report.valid
    assert any(i.rule_id == "UNIQUE_NODE_NAMES" and i.level == "error" for i in report.issues)


@pytest.mark.unit
def test_validation_rule_links_reference_existing_nodes() -> None:
    topo = _valid_baseline_topology()
    topo.links.append(LinkModel(id="link_dangling", a="node_c1", b="node_ghost", kind="wan"))
    report = validate_topology(
        topo,
        profile=ResourceProfile.RESEARCH,
        capabilities=_make_capabilities(),
        host_lab_cidr="10.66.0.0/16",
    )
    assert not report.valid
    assert any(
        i.rule_id == "LINK_REFERENCES_VALID_NODES" and i.link_id == "link_dangling" for i in report.issues
    )


@pytest.mark.unit
def test_validation_rule_no_self_links() -> None:
    topo = _valid_baseline_topology()
    topo.links.append(LinkModel(id="link_self", a="node_g1", b="node_g1", kind="wan"))
    report = validate_topology(
        topo,
        profile=ResourceProfile.RESEARCH,
        capabilities=_make_capabilities(),
        host_lab_cidr="10.66.0.0/16",
    )
    assert not report.valid
    assert any(i.rule_id == "NO_SELF_LINKS" and i.link_id == "link_self" for i in report.issues)


@pytest.mark.unit
def test_validation_rule_dir_auth_required() -> None:
    topo = _valid_baseline_topology()
    topo.nodes = [n for n in topo.nodes if n.kind != NodeKind.DIR_AUTH]
    topo.links = [item for item in topo.links if item.a not in {"node_da1", "node_da2", "node_da3"}]
    report = validate_topology(
        topo,
        profile=ResourceProfile.RESEARCH,
        capabilities=_make_capabilities(),
        host_lab_cidr="10.66.0.0/16",
    )
    assert not report.valid
    assert any(i.rule_id == "DIR_AUTH_REQUIRED" and i.level == "error" for i in report.issues)


@pytest.mark.unit
def test_validation_rule_dir_auth_quorum_low_warning() -> None:
    topo = _valid_baseline_topology()
    topo.nodes = [n for n in topo.nodes if n.id not in {"node_da2", "node_da3"}]
    topo.links = [item for item in topo.links if item.a not in {"node_da2", "node_da3"}]
    report = validate_topology(
        topo,
        profile=ResourceProfile.RESEARCH,
        capabilities=_make_capabilities(),
        host_lab_cidr="10.66.0.0/16",
    )
    assert report.valid is True
    assert any(i.rule_id == "DIR_AUTH_QUORUM_LOW" and i.level == "warning" for i in report.issues)


@pytest.mark.unit
def test_validation_rule_exit_relay_required() -> None:
    topo = _valid_baseline_topology()
    topo.nodes = [n for n in topo.nodes if n.kind != NodeKind.EXIT]
    topo.links = [item for item in topo.links if item.a not in {"node_e1", "node_e2"}]
    report = validate_topology(
        topo,
        profile=ResourceProfile.RESEARCH,
        capabilities=_make_capabilities(),
        host_lab_cidr="10.66.0.0/16",
    )
    assert not report.valid
    assert any(i.rule_id == "EXIT_RELAY_REQUIRED" and i.level == "error" for i in report.issues)


@pytest.mark.unit
def test_validation_rule_relay_path_diversity() -> None:
    topo = _valid_baseline_topology()
    # Keep only 2 relays (guard + exit, no middle)
    drop_ids = {"node_g2", "node_g3", "node_m1", "node_m2", "node_e2"}
    topo.nodes = [n for n in topo.nodes if n.id not in drop_ids]
    topo.links = [item for item in topo.links if item.a not in drop_ids and item.b not in drop_ids]
    report = validate_topology(
        topo,
        profile=ResourceProfile.RESEARCH,
        capabilities=_make_capabilities(),
        host_lab_cidr="10.66.0.0/16",
    )
    assert not report.valid
    assert any(i.rule_id == "RELAY_PATH_DIVERSITY" and i.level == "error" for i in report.issues)


@pytest.mark.unit
def test_validation_rule_onion_service_hsdir_and_relay_count() -> None:
    topo = _valid_baseline_topology()
    # Strip hsdir flag from all relays and drop down to 3 relays, then add an onion service
    drop_ids = {"node_g2", "node_g3", "node_m2", "node_e2"}
    topo.nodes = [n for n in topo.nodes if n.id not in drop_ids]
    topo.links = [item for item in topo.links if item.a not in drop_ids and item.b not in drop_ids]
    for node in topo.nodes:
        if "hsdir" in node.config:
            node.config["hsdir"] = False
    topo.nodes.append(
        NodeModel(
            id="node_hs1",
            name="onion-01",
            kind=NodeKind.ONION_SERVICE,
            execution=Execution.TOR_PROCESS,
            config=validate_node_config(NodeKind.ONION_SERVICE, {"address": "10.66.1.90"}),
        )
    )
    topo.links.append(LinkModel(id="link_hs1", a="node_hs1", b="node_router", kind="wan"))
    report = validate_topology(
        topo,
        profile=ResourceProfile.RESEARCH,
        capabilities=_make_capabilities(),
        host_lab_cidr="10.66.0.0/16",
    )
    assert not report.valid
    assert any(i.rule_id == "ONION_SERVICE_HSDIR_REQUIRED" and i.level == "error" for i in report.issues)
    assert any(i.rule_id == "ONION_SERVICE_RELAY_COUNT" and i.level == "warning" for i in report.issues)


@pytest.mark.unit
def test_validation_rule_tor_profile_cap_exceeded() -> None:
    topo = _valid_baseline_topology()
    # Baseline has 12 tor_process nodes; adding 1 more exceeds lightweight cap of 12
    topo.nodes.append(
        NodeModel(
            id="node_extra",
            name="middle-03",
            kind=NodeKind.MIDDLE,
            execution=Execution.TOR_PROCESS,
            config=validate_node_config(NodeKind.MIDDLE, {"address": "10.66.1.33"}),
        )
    )
    topo.links.append(LinkModel(id="link_extra", a="node_extra", b="node_router", kind="wan"))
    report = validate_topology(
        topo,
        profile=ResourceProfile.LIGHTWEIGHT,
        capabilities=_make_capabilities(),
        host_lab_cidr="10.66.0.0/16",
    )
    assert not report.valid
    assert any(i.rule_id == "TOR_PROFILE_CAP_EXCEEDED" and i.level == "error" for i in report.issues)


@pytest.mark.unit
def test_validation_rule_namespaced_fabric_attachment() -> None:
    topo = _valid_baseline_topology(tor_backend="namespaced")
    # Detach client-02 from the fabric
    topo.links = [item for item in topo.links if item.a != "node_c2" and item.b != "node_c2"]
    report = validate_topology(
        topo,
        profile=ResourceProfile.RESEARCH,
        capabilities=_make_capabilities(),
        host_lab_cidr="10.66.0.0/16",
    )
    assert not report.valid
    assert any(
        i.rule_id == "NAMESPACED_FABRIC_ATTACHMENT" and i.node_id == "node_c2" for i in report.issues
    )


@pytest.mark.unit
def test_validation_rule_loopback_conditions_unsupported() -> None:
    topo = _valid_baseline_topology(tor_backend="loopback")
    topo.links[0].conditions = LinkConditions(delay_ms=50.0, loss_pct=1.0)
    report = validate_topology(
        topo,
        profile=ResourceProfile.RESEARCH,
        capabilities=_make_capabilities(),
        host_lab_cidr="10.66.0.0/16",
    )
    assert not report.valid
    assert any(
        i.rule_id == "LOOPBACK_CONDITIONS_UNSUPPORTED" and i.link_id == topo.links[0].id
        for i in report.issues
    )


@pytest.mark.unit
def test_validation_rule_reorder_requires_delay() -> None:
    topo = _valid_baseline_topology(tor_backend="namespaced")
    topo.links[0].conditions = LinkConditions(delay_ms=0.0, reorder_pct=5.0)
    report = validate_topology(
        topo,
        profile=ResourceProfile.RESEARCH,
        capabilities=_make_capabilities(),
        host_lab_cidr="10.66.0.0/16",
    )
    assert not report.valid
    assert any(i.rule_id == "LINK_REORDER_REQUIRES_DELAY" for i in report.issues)


@pytest.mark.unit
def test_validation_rule_address_outside_lab_cidr_and_duplicate_address() -> None:
    topo = _valid_baseline_topology(lab_cidr="10.66.1.0/24")
    topo.nodes[1].config["address"] = "192.168.99.5"
    topo.nodes[2].config["address"] = topo.nodes[3].config["address"]
    report = validate_topology(
        topo,
        profile=ResourceProfile.RESEARCH,
        capabilities=_make_capabilities(),
        host_lab_cidr="10.66.0.0/16",
    )
    assert not report.valid
    assert any(
        i.rule_id == "ADDRESS_OUTSIDE_LAB_CIDR" and i.node_id == topo.nodes[1].id for i in report.issues
    )
    assert any(
        i.rule_id == "DUPLICATE_NODE_ADDRESS" and i.node_id == topo.nodes[2].id for i in report.issues
    )


@pytest.mark.unit
def test_validation_rule_bridge_transport_unavailable() -> None:
    topo = _valid_baseline_topology()
    topo.nodes.append(
        NodeModel(
            id="node_br1",
            name="bridge-01",
            kind=NodeKind.BRIDGE,
            execution=Execution.TOR_PROCESS,
            config=validate_node_config(NodeKind.BRIDGE, {"transport": "webtunnel", "address": "10.66.1.80"}),
        )
    )
    topo.links.append(LinkModel(id="link_br1", a="node_br1", b="node_router", kind="wan"))
    report = validate_topology(
        topo,
        profile=ResourceProfile.RESEARCH,
        capabilities=_make_capabilities(webtunnel=False),
        host_lab_cidr="10.66.0.0/16",
    )
    assert not report.valid
    assert any(
        i.rule_id == "BRIDGE_TRANSPORT_UNAVAILABLE" and i.node_id == "node_br1" for i in report.issues
    )


@pytest.mark.unit
def test_validation_rule_simulated_node_deployable_link_warning() -> None:
    topo = _valid_baseline_topology()
    topo.nodes.append(
        NodeModel(
            id="node_sim_intro",
            name="intro-teaching",
            kind=NodeKind.INTRO_POINT,
            execution=Execution.SIMULATED,
            config=validate_node_config(NodeKind.INTRO_POINT, {}),
        )
    )
    topo.links.append(LinkModel(id="link_sim", a="node_sim_intro", b="node_g1", kind="wan"))
    report = validate_topology(
        topo,
        profile=ResourceProfile.RESEARCH,
        capabilities=_make_capabilities(),
        host_lab_cidr="10.66.0.0/16",
    )
    assert report.valid is True
    assert any(
        i.rule_id == "SIMULATED_NODE_DEPLOYABLE_LINK" and i.level == "warning" and i.link_id == "link_sim"
        for i in report.issues
    )


# ---------------------------------------------------------------------------
# Phase 4 Integration Tests (REST CRUD, 409 Conflict, Revisions, Import/Export, WS)
# ---------------------------------------------------------------------------


def _test_settings(tmp_path: Path) -> Settings:
    return Settings(
        env="test",
        runtime_dir=tmp_path / "rt",
        data_dir=tmp_path / "data",
        capture_dir=tmp_path / "captures",
        report_dir=tmp_path / "reports",
        log_dir=tmp_path / "logs",
        profile=ResourceProfile.RESEARCH,
    )


@pytest.mark.integration
def test_topology_crud_concurrency_409_revisions_duplicate_and_ws(tmp_path: Path) -> None:
    cfg = _test_settings(tmp_path)
    app = create_app(cfg)

    with TestClient(app) as client:
        token = cfg.resolved_api_token_file.read_text(encoding="utf-8").strip()
        auth_headers = {"Authorization": f"Bearer {token}"}

        # Subscribe to WebSocket before mutating so we observe live topology.* events
        with client.websocket_connect("/ws", subprotocols=["onyx.v1", token]) as ws:
            ws.send_json({"op": "subscribe", "topics": ["events"], "since_seq": 0})
            for _ in range(5):
                frame = ws.receive_json()
                if frame.get("op") == "subscribed":
                    break
            else:
                pytest.fail("Did not receive subscribed acknowledgement from /ws")

            # 1. Create topology
            created_res = client.post(
                "/api/v1/topologies",
                json={
                    "name": "Phase 4 Integration Topo",
                    "description": "Integration verification",
                    "tor_backend": "namespaced",
                    "lab_cidr": "10.66.2.0/24",
                },
                headers=auth_headers,
            )
            assert created_res.status_code == 201, created_res.text
            assert created_res.headers["etag"] == '"1"'
            topo = created_res.json()["topology"]
            topo_id = topo["id"]
            assert topo["version"] == 1

            # 2. Missing If-Match -> 428 Precondition Required
            no_if_match = client.post(
                f"/api/v1/topologies/{topo_id}/nodes",
                json={"name": "guard-01", "kind": "guard_relay"},
                headers=auth_headers,
            )
            assert no_if_match.status_code == 428
            assert no_if_match.json()["code"] == "PRECONDITION_REQUIRED"

            # 3. Add two nodes & one link with optimistic concurrency
            n1_res = client.post(
                f"/api/v1/topologies/{topo_id}/nodes",
                json={
                    "name": "guard-01",
                    "kind": "guard_relay",
                    "layout": {
                        "architect": [120, 140],
                        "globe": {"lat": 51.5, "lon": -0.1, "basis": "illustrative"},
                    },
                    "tags": ["entry"],
                },
                headers={**auth_headers, "If-Match": "1"},
            )
            assert n1_res.status_code == 201
            assert n1_res.json()["version"] == 2
            n1_id = n1_res.json()["node"]["id"]

            # 4. Simulate concurrent second tab using stale version 1 -> 409 TOPOLOGY_VERSION_CONFLICT
            conflict_res = client.post(
                f"/api/v1/topologies/{topo_id}/nodes",
                json={"name": "stale-node", "kind": "middle_relay"},
                headers={**auth_headers, "If-Match": "1"},
            )
            assert conflict_res.status_code == 409
            conflict_body = conflict_res.json()
            assert conflict_body["code"] == "TOPOLOGY_VERSION_CONFLICT"
            assert conflict_body["expected_version"] == 1
            assert conflict_body["current_version"] == 2

            # 5. Retry with fresh version 2 succeeds
            n2_res = client.post(
                f"/api/v1/topologies/{topo_id}/nodes",
                json={"name": "exit-01", "kind": "exit_relay", "layout": {"architect": [340, 140]}},
                headers={**auth_headers, "If-Match": "2"},
            )
            assert n2_res.status_code == 201
            assert n2_res.json()["version"] == 3
            n2_id = n2_res.json()["node"]["id"]

            # 6. Connect nodes with link & update link conditions
            link_res = client.post(
                f"/api/v1/topologies/{topo_id}/links",
                json={
                    "a": n1_id,
                    "b": n2_id,
                    "kind": "wan",
                    "conditions": {"delay_ms": 42.5, "jitter_ms": 5.0, "loss_pct": 0.5, "rate_kbit": 5000},
                },
                headers={**auth_headers, "If-Match": "3"},
            )
            assert link_res.status_code == 201
            assert link_res.json()["version"] == 4
            link_id = link_res.json()["link"]["id"]

            # 7. Save immutable revision 1
            rev1_res = client.post(
                f"/api/v1/topologies/{topo_id}/revisions",
                json={"label": "checkpoint-1"},
                headers={**auth_headers, "If-Match": "4"},
            )
            assert rev1_res.status_code == 201
            rev1 = rev1_res.json()
            assert rev1["revision"] == 1
            assert rev1["label"] == "checkpoint-1"
            rev1_sha = rev1["sha256"]

            # 8. Mutate node after revision saved -> revision 1 remains immutable
            patch_node = client.patch(
                f"/api/v1/topologies/{topo_id}/nodes/{n1_id}",
                json={"name": "guard-01-renamed", "config": {"bandwidth_rate_kbit": 10000}},
                headers={**auth_headers, "If-Match": "4"},
            )
            assert patch_node.status_code == 200
            assert patch_node.json()["version"] == 5

            rev1_fetch = client.get(f"/api/v1/topologies/{topo_id}/revisions/1")
            assert rev1_fetch.status_code == 200
            assert rev1_fetch.json()["sha256"] == rev1_sha
            assert rev1_fetch.json()["document"]["topology"]["nodes"][0]["name"] == "guard-01"

            # 9. Validate endpoint works and emits event
            val_res = client.post(f"/api/v1/topologies/{topo_id}/validate", headers=auth_headers)
            assert val_res.status_code == 200
            assert val_res.json()["valid"] is False  # Missing dir authority and middle relay

            # 10. Duplicate creates independent copy
            dup_res = client.post(
                f"/api/v1/topologies/{topo_id}/duplicate",
                json={"name": "Phase 4 Copy"},
                headers=auth_headers,
            )
            assert dup_res.status_code == 201
            dup_topo = dup_res.json()["topology"]
            assert dup_topo["id"] != topo_id
            assert len(dup_topo["nodes"]) == 2
            assert len(dup_topo["links"]) == 1
            assert dup_topo["nodes"][0]["id"] != n1_id

            # 11. Delete node cascades link deletion
            del_node = client.delete(
                f"/api/v1/topologies/{topo_id}/nodes/{n2_id}",
                headers={**auth_headers, "If-Match": "5"},
            )
            assert del_node.status_code == 200
            assert del_node.json()["deleted_link_ids"] == [link_id]
            assert del_node.json()["version"] == 6

            # Collect WebSocket events and verify ordering & presence of topology.* events
            seen_types: list[str] = []
            seen_seqs: list[int] = []
            for _ in range(9):
                frame = ws.receive_json()
                if frame.get("op") == "event":
                    seen_types.append(frame["event"]["event_type"])
                    seen_seqs.append(frame["event"]["seq"])
            assert seen_seqs == sorted(seen_seqs)
            assert len(seen_seqs) == len(set(seen_seqs))
            assert "topology.created" in seen_types
            assert "topology.node_created" in seen_types
            assert "topology.link_created" in seen_types
            assert "topology.revision_saved" in seen_types


@pytest.mark.integration
async def test_export_import_lossless_hash_equal_round_trip_json_and_yaml(tmp_path: Path) -> None:
    cfg = _test_settings(tmp_path)
    app = create_app(cfg)

    baseline = _valid_baseline_topology()
    baseline.links[0].conditions = LinkConditions(
        delay_ms=25.5,
        jitter_ms=3.2,
        jitter_distribution="pareto",
        loss_pct=0.75,
        loss_correlation_pct=15.0,
        duplicate_pct=0.1,
        reorder_pct=0.5,
        corrupt_pct=0.05,
        rate_kbit=2500,
        direction="a_to_b",
    )

    async with app.router.lifespan_context(app):
        token = cfg.resolved_api_token_file.read_text(encoding="utf-8").strip()
        auth_headers = {"Authorization": f"Bearer {token}"}

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
            create_payload: dict[str, Any] = {
                "name": baseline.name,
                "description": baseline.description,
                "tor_backend": baseline.tor_backend,
                "lab_cidr": baseline.lab_cidr,
                "nodes": [n.model_dump(mode="json") for n in baseline.nodes],
                "links": [
                    {
                        "a": item.a,
                        "b": item.b,
                        "kind": item.kind,
                        "conditions": item.conditions.model_dump(mode="json"),
                    }
                    for item in baseline.links
                ],
            }
            created = await client.post("/api/v1/topologies", json=create_payload, headers=auth_headers)
            assert created.status_code == 201, created.text
            orig_id = created.json()["topology"]["id"]
            orig_sha = created.json()["document_sha256"]
            assert orig_sha == build_export_document(baseline).document_sha256

            for fmt in ("json", "yaml"):
                exp = await client.get(f"/api/v1/topologies/{orig_id}/export?format={fmt}")
                assert exp.status_code == 200
                exp_sha = exp.headers["x-onyx-document-sha256"]
                assert exp_sha == orig_sha

                imp = await client.post(
                    "/api/v1/topologies/import",
                    json={"format": fmt, "content": exp.text},
                    headers=auth_headers,
                )
                assert imp.status_code == 201, imp.text
                imp_data = imp.json()
                assert imp_data["document_sha256"] == orig_sha
                assert imp_data["topology"]["id"] != orig_id
                assert len(imp_data["topology"]["nodes"]) == 14
                assert len(imp_data["topology"]["links"]) == 13

                # Re-export the imported topology and assert identical SHA-256
                re_exp = await client.get(
                    f"/api/v1/topologies/{imp_data['topology']['id']}/export?format={fmt}"
                )
                assert re_exp.status_code == 200
                assert re_exp.headers["x-onyx-document-sha256"] == orig_sha

            # Tampering with document_sha256 must fail checksum verification
            exp_json = (await client.get(f"/api/v1/topologies/{orig_id}/export?format=json")).text
            tampered = exp_json.replace(orig_sha, "0" * 64)
            bad_imp = await client.post(
                "/api/v1/topologies/import",
                json={"format": "json", "content": tampered},
                headers=auth_headers,
            )
            assert bad_imp.status_code == 422
            assert bad_imp.json()["code"] == "IMPORT_CHECKSUM_MISMATCH"


@pytest.mark.unit
def test_openapi_schema_exposes_phase4_topology_contracts() -> None:
    app = create_app()
    schemas = app.openapi()["components"]["schemas"]
    required = {
        "TopologyListResponse",
        "TopologyResponse",
        "TopologyModel",
        "NodeModel",
        "LinkModel",
        "LinkConditions",
        "NodeLayout",
        "GeoPosition",
        "NodeKind",
        "Execution",
        "TopologyValidationResponse",
        "ValidationIssue",
        "TopologyRevisionDetailResponse",
        "TopologyImportResponse",
    }
    missing = required - set(schemas.keys())
    assert not missing, f"Missing Phase 4 OpenAPI schemas: {sorted(missing)}"

    ts_text = GENERATED_TS.read_text(encoding="utf-8")
    for name in required:
        assert f"{name}:" in ts_text, f"Generated TS file missing Phase 4 schema '{name}'"
