"""Built-in Phase 6/7 topology presets (`lab-min`, `lab-small` in loopback and namespaced backends)."""

from __future__ import annotations

from typing import Any, Literal

PresetId = Literal["lab-min", "lab-small", "lab-min-ns", "lab-small-ns"]


def build_loopback_preset_payload(preset_id: PresetId) -> dict[str, Any]:
    """Return a validated topology creation payload for loopback or namespaced lab presets."""
    if preset_id in ("lab-min-ns", "lab-small-ns"):
        base_id: Literal["lab-min", "lab-small"] = "lab-min" if preset_id == "lab-min-ns" else "lab-small"
        payload = build_loopback_preset_payload(base_id)
        payload["tor_backend"] = "namespaced"
        payload["name"] = f"{base_id} (namespaced)"
        payload["lab_cidr"] = "10.66.16.0/24" if base_id == "lab-min" else "10.66.17.0/24"
        payload["description"] = (
            f"Namespaced Linux netns private Tor lab ({base_id}) with full tc/netem emulation, "
            "nftables partitions, egress lockdown, and onyx-httpd probe servers."
        )
        # Convert logical links to deployable WAN fabric links and connect DAs to relays
        links: list[dict[str, Any]] = [
            {**lnk, "kind": "wan"} for lnk in payload["links"]
        ]
        links.extend(
            [
                {"a": "n_da1", "b": "n_g1", "kind": "wan"},
                {"a": "n_da2", "b": "n_m1", "kind": "wan"},
                {"a": "n_da3", "b": "n_e1", "kind": "wan"},
            ]
        )
        payload["links"] = links
        return payload

    if preset_id == "lab-min":
        # 10 Tor processes (fits Lightweight cap=12) + 1 lab HTTP server = 11 nodes
        nodes: list[dict[str, Any]] = [
            {
                "id": "n_da1",
                "name": "da-01",
                "kind": "directory_authority",
                "execution": "tor_process",
                "config": {"nickname": "OnyxDA01", "v3_auth_voting_interval_s": 20},
                "layout": {
                    "architect": [80, 60],
                    "globe": {"lat": 52.52, "lon": 13.40, "basis": "illustrative"},
                },
                "tags": ["preset:lab-min", "authority"],
            },
            {
                "id": "n_da2",
                "name": "da-02",
                "kind": "directory_authority",
                "execution": "tor_process",
                "config": {"nickname": "OnyxDA02", "v3_auth_voting_interval_s": 20},
                "layout": {
                    "architect": [260, 60],
                    "globe": {"lat": 47.37, "lon": 8.54, "basis": "illustrative"},
                },
                "tags": ["preset:lab-min", "authority"],
            },
            {
                "id": "n_da3",
                "name": "da-03",
                "kind": "directory_authority",
                "execution": "tor_process",
                "config": {"nickname": "OnyxDA03", "v3_auth_voting_interval_s": 20},
                "layout": {
                    "architect": [440, 60],
                    "globe": {"lat": 59.33, "lon": 18.06, "basis": "illustrative"},
                },
                "tags": ["preset:lab-min", "authority"],
            },
            {
                "id": "n_g1",
                "name": "guard-01",
                "kind": "guard_relay",
                "execution": "tor_process",
                "config": {
                    "nickname": "OnyxGuard01",
                    "requested_role": "guard",
                    "hsdir": True,
                    "exit_policy": "reject_all",
                },
                "layout": {
                    "architect": [120, 210],
                    "globe": {"lat": 51.51, "lon": -0.13, "basis": "illustrative"},
                },
                "tags": ["preset:lab-min", "guard"],
            },
            {
                "id": "n_g2",
                "name": "guard-02",
                "kind": "guard_relay",
                "execution": "tor_process",
                "config": {
                    "nickname": "OnyxGuard02",
                    "requested_role": "guard",
                    "hsdir": True,
                    "exit_policy": "reject_all",
                },
                "layout": {
                    "architect": [120, 340],
                    "globe": {"lat": 48.86, "lon": 2.35, "basis": "illustrative"},
                },
                "tags": ["preset:lab-min", "guard"],
            },
            {
                "id": "n_m1",
                "name": "middle-01",
                "kind": "middle_relay",
                "execution": "tor_process",
                "config": {
                    "nickname": "OnyxMiddle01",
                    "requested_role": "middle",
                    "hsdir": True,
                    "exit_policy": "reject_all",
                },
                "layout": {
                    "architect": [320, 210],
                    "globe": {"lat": 50.11, "lon": 8.68, "basis": "illustrative"},
                },
                "tags": ["preset:lab-min", "middle"],
            },
            {
                "id": "n_m2",
                "name": "middle-02",
                "kind": "middle_relay",
                "execution": "tor_process",
                "config": {
                    "nickname": "OnyxMiddle02",
                    "requested_role": "middle",
                    "hsdir": True,
                    "exit_policy": "reject_all",
                },
                "layout": {
                    "architect": [320, 340],
                    "globe": {"lat": 45.46, "lon": 9.19, "basis": "illustrative"},
                },
                "tags": ["preset:lab-min", "middle"],
            },
            {
                "id": "n_e1",
                "name": "exit-01",
                "kind": "exit_relay",
                "execution": "tor_process",
                "config": {
                    "nickname": "OnyxExit01",
                    "requested_role": "exit",
                    "hsdir": True,
                    "exit_policy": "lab_only",
                },
                "layout": {
                    "architect": [520, 270],
                    "globe": {"lat": 52.37, "lon": 4.90, "basis": "illustrative"},
                },
                "tags": ["preset:lab-min", "exit"],
            },
            {
                "id": "n_c1",
                "name": "client-01",
                "kind": "tor_client",
                "execution": "tor_process",
                "config": {"requires_exit_traffic": True, "use_bridges": False},
                "layout": {
                    "architect": [-80, 270],
                    "globe": {"lat": 40.71, "lon": -74.01, "basis": "illustrative"},
                },
                "tags": ["preset:lab-min", "client"],
            },
            {
                "id": "n_hs1",
                "name": "onion-01",
                "kind": "onion_service",
                "execution": "tor_process",
                "config": {"target_server_node": "server-01", "target_port": 8080, "virtual_port": 80},
                "layout": {
                    "architect": [520, 410],
                    "globe": {"lat": 35.68, "lon": 139.69, "basis": "illustrative"},
                },
                "tags": ["preset:lab-min", "onion"],
            },
            {
                "id": "n_srv1",
                "name": "server-01",
                "kind": "server",
                "execution": "lab_host",
                "config": {"service_type": "http", "listen_port": 8080},
                "layout": {
                    "architect": [720, 320],
                    "globe": {"lat": 37.77, "lon": -122.42, "basis": "illustrative"},
                },
                "tags": ["preset:lab-min", "server"],
            },
        ]
        links = [
            {"a": "n_c1", "b": "n_g1", "kind": "logical"},
            {"a": "n_c1", "b": "n_g2", "kind": "logical"},
            {"a": "n_g1", "b": "n_m1", "kind": "logical"},
            {"a": "n_g2", "b": "n_m2", "kind": "logical"},
            {"a": "n_m1", "b": "n_e1", "kind": "logical"},
            {"a": "n_m2", "b": "n_e1", "kind": "logical"},
            {"a": "n_e1", "b": "n_srv1", "kind": "logical"},
            {"a": "n_hs1", "b": "n_srv1", "kind": "logical"},
        ]
        return {
            "name": "lab-min (loopback)",
            "description": (
            "Lightweight profile private Tor loopback lab "
            "(3 DAs, 5 relays, 1 client, 1 v3 onion service, 1 lab HTTP server)."
        ),
            "tor_backend": "loopback",
            "lab_cidr": "10.66.6.0/24",
            "nodes": nodes,
            "links": links,
        }

    # lab-small (loopback): 15 Tor processes (Research profile cap=30) + 1 lab HTTP server = 16 nodes
    nodes = [
        {
            "id": "n_da1",
            "name": "da-01",
            "kind": "directory_authority",
            "execution": "tor_process",
            "config": {"nickname": "SmallDA01", "v3_auth_voting_interval_s": 20},
            "layout": {"architect": [80, 40], "globe": {"lat": 52.52, "lon": 13.40, "basis": "illustrative"}},
            "tags": ["preset:lab-small", "authority"],
        },
        {
            "id": "n_da2",
            "name": "da-02",
            "kind": "directory_authority",
            "execution": "tor_process",
            "config": {"nickname": "SmallDA02", "v3_auth_voting_interval_s": 20},
            "layout": {"architect": [260, 40], "globe": {"lat": 47.37, "lon": 8.54, "basis": "illustrative"}},
            "tags": ["preset:lab-small", "authority"],
        },
        {
            "id": "n_da3",
            "name": "da-03",
            "kind": "directory_authority",
            "execution": "tor_process",
            "config": {"nickname": "SmallDA03", "v3_auth_voting_interval_s": 20},
            "layout": {
                "architect": [440, 40],
                "globe": {"lat": 59.33, "lon": 18.06, "basis": "illustrative"},
            },
            "tags": ["preset:lab-small", "authority"],
        },
        {
            "id": "n_g1",
            "name": "guard-01",
            "kind": "guard_relay",
            "execution": "tor_process",
            "config": {
                "nickname": "SmallGuard01",
                "requested_role": "guard",
                "hsdir": True,
                "exit_policy": "reject_all",
            },
            "layout": {
                "architect": [120, 170],
                "globe": {"lat": 51.51, "lon": -0.13, "basis": "illustrative"},
            },
            "tags": ["preset:lab-small", "guard"],
        },
        {
            "id": "n_g2",
            "name": "guard-02",
            "kind": "guard_relay",
            "execution": "tor_process",
            "config": {
                "nickname": "SmallGuard02",
                "requested_role": "guard",
                "hsdir": True,
                "exit_policy": "reject_all",
            },
            "layout": {
                "architect": [120, 280],
                "globe": {"lat": 48.86, "lon": 2.35, "basis": "illustrative"},
            },
            "tags": ["preset:lab-small", "guard"],
        },
        {
            "id": "n_g3",
            "name": "guard-03",
            "kind": "guard_relay",
            "execution": "tor_process",
            "config": {
                "nickname": "SmallGuard03",
                "requested_role": "guard",
                "hsdir": True,
                "exit_policy": "reject_all",
            },
            "layout": {
                "architect": [120, 390],
                "globe": {"lat": 40.42, "lon": -3.70, "basis": "illustrative"},
            },
            "tags": ["preset:lab-small", "guard"],
        },
        {
            "id": "n_m1",
            "name": "middle-01",
            "kind": "middle_relay",
            "execution": "tor_process",
            "config": {
                "nickname": "SmallMid01",
                "requested_role": "middle",
                "hsdir": True,
                "exit_policy": "reject_all",
            },
            "layout": {
                "architect": [320, 170],
                "globe": {"lat": 50.11, "lon": 8.68, "basis": "illustrative"},
            },
            "tags": ["preset:lab-small", "middle"],
        },
        {
            "id": "n_m2",
            "name": "middle-02",
            "kind": "middle_relay",
            "execution": "tor_process",
            "config": {
                "nickname": "SmallMid02",
                "requested_role": "middle",
                "hsdir": True,
                "exit_policy": "reject_all",
            },
            "layout": {
                "architect": [320, 280],
                "globe": {"lat": 45.46, "lon": 9.19, "basis": "illustrative"},
            },
            "tags": ["preset:lab-small", "middle"],
        },
        {
            "id": "n_m3",
            "name": "middle-03",
            "kind": "middle_relay",
            "execution": "tor_process",
            "config": {
                "nickname": "SmallMid03",
                "requested_role": "middle",
                "hsdir": True,
                "exit_policy": "reject_all",
            },
            "layout": {
                "architect": [320, 390],
                "globe": {"lat": 48.21, "lon": 16.37, "basis": "illustrative"},
            },
            "tags": ["preset:lab-small", "middle"],
        },
        {
            "id": "n_e1",
            "name": "exit-01",
            "kind": "exit_relay",
            "execution": "tor_process",
            "config": {
                "nickname": "SmallExit01",
                "requested_role": "exit",
                "hsdir": True,
                "exit_policy": "lab_only",
            },
            "layout": {
                "architect": [520, 210],
                "globe": {"lat": 52.37, "lon": 4.90, "basis": "illustrative"},
            },
            "tags": ["preset:lab-small", "exit"],
        },
        {
            "id": "n_e2",
            "name": "exit-02",
            "kind": "exit_relay",
            "execution": "tor_process",
            "config": {
                "nickname": "SmallExit02",
                "requested_role": "exit",
                "hsdir": True,
                "exit_policy": "lab_only",
            },
            "layout": {
                "architect": [520, 340],
                "globe": {"lat": 55.68, "lon": 12.57, "basis": "illustrative"},
            },
            "tags": ["preset:lab-small", "exit"],
        },
        {
            "id": "n_br1",
            "name": "bridge-obfs4-01",
            "kind": "bridge",
            "execution": "tor_process",
            "config": {"nickname": "SmallBridge01", "transport": "obfs4"},
            "layout": {
                "architect": [-40, 440],
                "globe": {"lat": 53.35, "lon": -6.26, "basis": "illustrative"},
            },
            "tags": ["preset:lab-small", "bridge", "obfs4"],
        },
        {
            "id": "n_c1",
            "name": "client-01",
            "kind": "tor_client",
            "execution": "tor_process",
            "config": {"requires_exit_traffic": True, "use_bridges": False},
            "layout": {
                "architect": [-120, 210],
                "globe": {"lat": 40.71, "lon": -74.01, "basis": "illustrative"},
            },
            "tags": ["preset:lab-small", "client"],
        },
        {
            "id": "n_c2",
            "name": "client-obfs4-02",
            "kind": "tor_client",
            "execution": "tor_process",
            "config": {"requires_exit_traffic": True, "use_bridges": True, "bridge_transport": "obfs4"},
            "layout": {
                "architect": [-120, 360],
                "globe": {"lat": 43.65, "lon": -79.38, "basis": "illustrative"},
            },
            "tags": ["preset:lab-small", "client", "obfs4"],
        },
        {
            "id": "n_hs1",
            "name": "onion-01",
            "kind": "onion_service",
            "execution": "tor_process",
            "config": {"target_server_node": "server-01", "target_port": 8080, "virtual_port": 80},
            "layout": {
                "architect": [520, 470],
                "globe": {"lat": 35.68, "lon": 139.69, "basis": "illustrative"},
            },
            "tags": ["preset:lab-small", "onion"],
        },
        {
            "id": "n_srv1",
            "name": "server-01",
            "kind": "server",
            "execution": "lab_host",
            "config": {"service_type": "http", "listen_port": 8080},
            "layout": {
                "architect": [720, 300],
                "globe": {"lat": 37.77, "lon": -122.42, "basis": "illustrative"},
            },
            "tags": ["preset:lab-small", "server"],
        },
    ]
    links = [
        {"a": "n_c1", "b": "n_g1", "kind": "logical"},
        {"a": "n_c1", "b": "n_g2", "kind": "logical"},
        {"a": "n_c2", "b": "n_br1", "kind": "logical"},
        {"a": "n_br1", "b": "n_m2", "kind": "logical"},
        {"a": "n_g1", "b": "n_m1", "kind": "logical"},
        {"a": "n_g2", "b": "n_m2", "kind": "logical"},
        {"a": "n_g3", "b": "n_m3", "kind": "logical"},
        {"a": "n_m1", "b": "n_e1", "kind": "logical"},
        {"a": "n_m2", "b": "n_e1", "kind": "logical"},
        {"a": "n_m3", "b": "n_e2", "kind": "logical"},
        {"a": "n_e1", "b": "n_srv1", "kind": "logical"},
        {"a": "n_e2", "b": "n_srv1", "kind": "logical"},
        {"a": "n_hs1", "b": "n_srv1", "kind": "logical"},
    ]
    return {
        "name": "lab-small (loopback)",
        "description": (
            "Research profile private Tor loopback lab "
            "(3 DAs, 8 relays, 1 obfs4 bridge, 2 clients, 1 v3 onion service, 1 lab HTTP server)."
        ),
        "tor_backend": "loopback",
        "lab_cidr": "10.66.7.0/24",
        "nodes": nodes,
        "links": links,
    }
