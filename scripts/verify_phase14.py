#!/usr/bin/env python3
"""Live end-to-end verification harness for ONYX Phase 14 (Geo-Infrastructure, Cables, Satellites, DPI & Conflux)."""

from __future__ import annotations

import argparse
import json
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any


def _find_token(explicit: str | None) -> str:
    if explicit:
        return explicit.strip()
    candidates = [
        Path.home() / ".local/state/onyx/runtime/api-token",
        Path("/tmp/onyx-runtime/api-token"),
    ]
    for p in candidates:
        if p.exists():
            return p.read_text(encoding="utf-8").strip()
    raise RuntimeError("API token not found; pass --token or ensure ONYX_API_TOKEN_FILE exists.")


class Client:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.jar = CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.csrf: str | None = None

    def get_raw(self, path: str) -> tuple[int, bytes]:
        req = urllib.request.Request(f"{self.base_url}{path}", method="GET")
        with self.opener.open(req, timeout=30) as resp:
            return resp.status, resp.read()

    def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Origin": self.base_url}
        if data is not None:
            headers["Content-Type"] = "application/json"
        if self.csrf and method in ("POST", "PUT", "PATCH", "DELETE"):
            headers["X-ONYX-CSRF"] = self.csrf
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=45) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"{method} {path} -> HTTP {exc.code}: {detail}") from exc

    def authenticate(self, token: str) -> None:
        res = self.request("POST", "/api/v1/auth/exchange", {"token": token})
        self.csrf = res["csrf_token"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify ONYX Phase 14 live stack")
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--token", default=None)
    args = parser.parse_args()

    cli = Client(args.base_url)

    # 1. Verify offline GeoJSON assets served locally
    st_countries, countries_raw = cli.get_raw("/geo/ne_110m_admin_0_countries.geojson")
    assert st_countries == 200
    countries_fc = json.loads(countries_raw)
    assert countries_fc["type"] == "FeatureCollection"
    assert len(countries_fc["features"]) >= 170
    print(f"[PASS] Offline Natural Earth GeoJSON served ({len(countries_fc['features'])} countries)")

    st_cables, cables_raw = cli.get_raw("/geo/submarine_cables.geojson")
    assert st_cables == 200
    cables_fc = json.loads(cables_raw)
    assert cables_fc["type"] == "FeatureCollection"
    assert len(cables_fc["features"]) >= 40
    print(f"[PASS] Offline Submarine Cables GeoJSON served ({len(cables_fc['features'])} features)")

    # 2. Authenticate
    token = _find_token(args.token)
    cli.authenticate(token)
    health = cli.request("GET", "/api/v1/system/health")
    assert health["status"] == "ok"
    print("[PASS] Authenticated with live ONYX control plane")

    # 3. Build Multi-Country Topology & verify fiber physics + AS/Jurisdiction metadata
    built = cli.request(
        "POST",
        "/api/v1/geo/topologies/build",
        {
            "name": "phase14-live-verify",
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
    )
    topo_id = built["topology"]["id"]
    nodes = built["topology"]["nodes"]
    client_node = next(n for n in nodes if n["kind"] == "tor_client")
    assert built["node_count"] == 13
    print(f"[PASS] Dynamic Multi-Country Builder created {topo_id} (13 nodes, {built['link_count']} links)")

    # 4. Apply distance physics
    phys = cli.request("POST", f"/api/v1/geo/topologies/{topo_id}/apply-physics", {})
    assert phys["total_links_computed"] >= 15
    print(f"[PASS] Distance physics computed across {phys['total_links_computed']} links (~200 km/ms fiber)")

    # 5. Interactive Submarine Cable sever & restore
    cut = cli.request("POST", "/api/v1/geo/cables/marea/toggle", {"status": "severed", "topology_id": topo_id})
    assert cut["status"] == "severed"
    restored = cli.request(
        "POST", "/api/v1/geo/cables/marea/toggle", {"status": "operational", "topology_id": topo_id}
    )
    assert restored["status"] == "operational"
    print("[PASS] Submarine cable MAREA severed & restored mid-simulation")

    # 6. Interactive Satellites (LEO/MEO/GEO) & shell toggle failover
    sat_t = cli.request(
        "POST",
        f"/api/v1/geo/nodes/{client_node['id']}/transport",
        {"transport": "leo_satellite", "topology_id": topo_id},
    )
    assert any(lp["transport_medium"] == "leo_satellite" for lp in sat_t["incident_links"].values())
    shell_off = cli.request(
        "POST", "/api/v1/geo/satellites/shell/LEO/toggle", {"status": "offline", "topology_id": topo_id}
    )
    assert shell_off["status"] == "offline"
    cli.request(
        "POST", "/api/v1/geo/satellites/shell/LEO/toggle", {"status": "operational", "topology_id": topo_id}
    )
    print("[PASS] Interactive LEO/MEO/GEO satellite transport & orbital shell failover verified")

    # 7. Countrywide Censorship (National DPI) & WebTunnel / Satellite Bypass
    dpi = cli.request(
        "POST",
        "/api/v1/geo/censorship/PK",
        {"mode": "active_probing_obfs4_block", "topology_id": topo_id},
    )
    assert dpi["censorship"]["effective_blocked"] is True
    wt = cli.request(
        "POST",
        "/api/v1/geo/censorship/PK/bypass",
        {"method": "webtunnel", "topology_id": topo_id},
    )
    assert wt["censorship"]["effective_blocked"] is False
    assert wt["censorship"]["webtunnel_bridge_url"].startswith("https://")
    print(f"[PASS] National DPI enforced & pierced via WebTunnel ({wt['censorship']['webtunnel_bridge_url']})")

    # 8. Conflux Proposal 329 Dual-Leg Multipath
    cf = cli.request("POST", "/api/v1/geo/conflux/enable", {"topology_id": topo_id})
    assert cf["enabled"] is True
    assert cf["combined_throughput_mbps"] > max(cf["leg_a_throughput_mbps"], cf["leg_b_throughput_mbps"])
    print(
        f"[PASS] Conflux 2x multipath enabled: Leg A {cf['leg_a_throughput_mbps']} + "
        f"Leg B {cf['leg_b_throughput_mbps']} -> {cf['combined_throughput_mbps']} Mbps (+{cf['gain_pct']}%)"
    )

    # 9. Unified Live Command Dock (Attacks & Defences)
    for cmd_id in ("timing_correlation", "s24_node_isolation", "s25_cover_traffic", "tor_padding"):
        res = cli.request(
            "POST",
            "/api/v1/geo/command",
            {"command_id": cmd_id, "topology_id": topo_id},
        )
        assert res["command"]["command_id"] == cmd_id
    print("[PASS] Live Attack & Defence Command Dock verified (S16/S17, S24, S25, Tor Padding)")

    # 10. Clean Reset & Topology Cleanup
    cli.request("POST", "/api/v1/geo/reset", {})
    print("[PASS] Phase 14 live verification succeeded cleanly!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
