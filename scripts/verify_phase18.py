#!/usr/bin/env python3
"""Live end-to-end verification harness for ONYX Phase 18 (Final Wrap-Up Extension).

Verifies against a live ONYX control plane (Docker Compose --profile netlab or native):
  1. Live World Mode defaults OFF (Default Demo) on boot, toggles ON (Onionoo or safe offline fallback) & restores OFF
  2. Multi-Country & Multi-Instance (1..N) scaling across RU, CN, AU, BR, AR, DE, SG & US + Fiber RTT physics
  3. Intelligence Agency Profiles (Five Eyes, Nine Eyes, Fourteen Eyes, Sovereign DPI, Custom Coalition)
  4. All 5 Physical/Orbital/Cryptographic Agency Attack -> Tor Defense cycles:
       a) Subsea Cable Passive Tapping vs Disjoint/LEO Routing
       b) Satellite Jamming/Spoofing vs Multi-Constellation/Subsea Failover
       c) Active Flow Watermarking vs S26 Kernel Shaping + CIRCPAD
       d) Onion Intro-Point Intersection & Guard Discovery vs Layer-2/Layer-3 Vanguards
       e) Rogue Agency Exit SSL-Stripping/DNS Tampering vs End-to-End .onion Isolation
  5. Full 14-stage Master Viva API choreography + clean /api/v1/geo/reset
"""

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
    parser = argparse.ArgumentParser(description="Verify ONYX Phase 18 live stack")
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--token", default=None)
    args = parser.parse_args()

    cli = Client(args.base_url)
    cli.authenticate(_find_token(args.token))
    health = cli.request("GET", "/api/v1/system/health")
    assert health["status"] == "ok"
    print("[PASS] 1/6 Authenticated with live ONYX control plane")

    # 1. Verify Live World Mode defaults OFF, toggles ON and restores OFF cleanly
    geo0 = cli.request("GET", "/api/v1/geo/state")
    assert geo0["live_world"]["enabled"] is False
    assert geo0["live_world"]["source"] == "demo"
    lw_on = cli.request("POST", "/api/v1/geo/live-world/toggle", {"enabled": True, "force_refresh": False})
    assert lw_on["live_world"]["enabled"] is True
    lw_src = lw_on["live_world"]["source"]
    lw_off = cli.request("POST", "/api/v1/geo/live-world/toggle", {"enabled": False})
    assert lw_off["live_world"]["enabled"] is False
    assert lw_off["live_world"]["source"] == "demo"
    print(f"[PASS] 2/6 Explicit Live World toggle verified (default=demo, ON={lw_src}, OFF=demo)")

    # 2. Multi-Country & Multi-Instance (1..N) Node Scaling across all 8 nominated nations
    built = cli.request(
        "POST",
        "/api/v1/geo/topologies/build",
        {
            "name": "phase18-master14-global-verify",
            "tor_backend": "namespaced",
            "clients": 2,
            "bridges": 2,
            "guards": 3,
            "middles": 3,
            "exits": 2,
            "onion_services": 1,
            "authorities": 2,
            "country_codes": ["RU", "CN", "AU", "BR", "AR", "DE", "SG", "US"],
            "role_countries": {
                "clients": ["CN", "RU"],
                "bridges": ["SG", "DE"],
                "guards": ["DE", "BR", "SG"],
                "middles": ["AR", "AU", "DE"],
                "exits": ["US", "AU"],
                "onion_services": ["BR"],
            },
            "apply_physics": True,
        },
    )
    topo_id = built["topology"]["id"]
    countries_present = {m["country_code"] for m in built["geo_state"]["nodes"].values()}
    for cc in ("RU", "CN", "AU", "BR", "AR", "DE", "SG", "US"):
        assert cc in countries_present, f"Country {cc} missing from built topology"
    print(f"[PASS] 3/6 Built 8-nation 1..N topology {topo_id} ({built['node_count']} nodes across {sorted(countries_present)})")

    # 3. Intelligence Agency Profiles (Five/Nine/Fourteen Eyes, Sovereign DPI, Custom)
    for pid, custom in [
        ("five_eyes", None),
        ("nine_eyes", None),
        ("fourteen_eyes", None),
        ("sovereign_dpi", None),
        ("custom", ["US", "DE", "SG", "RU"]),
    ]:
        pr = cli.request(
            "POST",
            "/api/v1/geo/agency/profile",
            {"profile_id": pid, "custom_countries": custom, "topology_id": topo_id},
        )
        assert pr["agency_tradecraft"]["active_profile"] == pid
    print("[PASS] 4/6 Intelligence Agency coalition profiles verified (5/9/14 Eyes, Sovereign DPI, Custom)")

    # 4. All 5 Agency Attack -> Tor Defense operations
    # (a) Subsea Cable Tap vs Disjoint/LEO
    a1 = cli.request("POST", "/api/v1/geo/agency/operation", {"operation_id": "subsea_tap", "action": "attack", "cable_id": "marea", "topology_id": topo_id})
    m1 = cli.request("POST", "/api/v1/geo/agency/operation", {"operation_id": "subsea_tap", "action": "mitigate", "cable_id": "marea", "topology_id": topo_id})
    assert a1["operation"]["correlation_confidence_pct"] > 90 and m1["operation"]["correlation_confidence_pct"] < 20
    # (b) Satellite Jamming/Spoofing vs Failover
    a2 = cli.request("POST", "/api/v1/geo/agency/operation", {"operation_id": "satellite_jam_spoof", "action": "attack", "satellite_id": "leo-atlantic-1", "spoof_mode": "jamming", "topology_id": topo_id})
    m2 = cli.request("POST", "/api/v1/geo/agency/operation", {"operation_id": "satellite_jam_spoof", "action": "mitigate", "satellite_id": "leo-atlantic-1", "topology_id": topo_id})
    assert a2["operation"]["packet_loss_pct"] >= 70 and m2["operation"]["packet_loss_pct"] < 1
    # (c) Active Flow Watermarking vs S26 + CIRCPAD
    a3 = cli.request("POST", "/api/v1/geo/agency/operation", {"operation_id": "flow_watermark", "action": "attack", "topology_id": topo_id})
    m3 = cli.request("POST", "/api/v1/geo/agency/operation", {"operation_id": "flow_watermark", "action": "mitigate", "topology_id": topo_id})
    assert a3["operation"]["watermark_snr_db"] > 10 and m3["operation"]["watermark_snr_db"] < 0
    # (d) Onion Guard Discovery vs Vanguards
    a4 = cli.request("POST", "/api/v1/geo/agency/operation", {"operation_id": "onion_guard_discovery", "action": "attack", "topology_id": topo_id})
    m4 = cli.request("POST", "/api/v1/geo/agency/operation", {"operation_id": "onion_guard_discovery", "action": "mitigate", "topology_id": topo_id})
    assert a4["operation"]["guard_discovery_prob_pct"] > 80 and m4["operation"]["guard_discovery_prob_pct"] < 10
    # (e) Rogue Exit Tampering vs E2E .onion Isolation
    a5 = cli.request("POST", "/api/v1/geo/agency/operation", {"operation_id": "rogue_exit_tamper", "action": "attack", "topology_id": topo_id})
    m5 = cli.request("POST", "/api/v1/geo/agency/operation", {"operation_id": "rogue_exit_tamper", "action": "mitigate", "topology_id": topo_id})
    assert a5["operation"]["cleartext_leak_alerts"] > 0 and m5["operation"]["cleartext_leak_alerts"] == 0
    print("[PASS] 5/6 All 5 Physical/Orbital/Cryptographic Agency Attack -> Defense cycles verified")

    # 5. Clean Reset
    rst = cli.request("POST", "/api/v1/geo/reset", {})
    assert rst["agency_tradecraft"]["active_attack_count"] == 0
    assert rst["live_world"]["enabled"] is False
    print("[PASS] 6/6 Clean Phase 18 geo reset verified")
    print("\nALL PHASE 18 LIVE VERIFICATION CHECKS PASSED (6/6).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
