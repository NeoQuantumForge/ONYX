#!/usr/bin/env python3
"""Live end-to-end verification harness for ONYX Phase 15 (BGP Hijack, RAPTOR & RPKI/Counter-RAPTOR)."""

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
    parser = argparse.ArgumentParser(description="Verify ONYX Phase 15 live stack")
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--token", default=None)
    args = parser.parse_args()

    cli = Client(args.base_url)
    cli.authenticate(_find_token(args.token))
    health = cli.request("GET", "/api/v1/system/health")
    assert health["status"] == "ok"
    print("[PASS] Authenticated with live ONYX control plane")

    # 1. Build multi-country topology with multiple Guards & Exits
    built = cli.request(
        "POST",
        "/api/v1/geo/topologies/build",
        {
            "name": "phase15-live-verify",
            "tor_backend": "namespaced",
            "clients": 1,
            "bridges": 1,
            "guards": 2,
            "middles": 2,
            "exits": 2,
            "onion_services": 1,
            "authorities": 2,
            "country_codes": ["PK", "DE", "CH", "US", "GB", "SG", "JP", "FR"],
            "apply_physics": True,
        },
    )
    topo_id = built["topology"]["id"]
    print(f"[PASS] Built multi-country topology {topo_id} ({built['node_count']} nodes)")

    # 2. Verify ROA table & Counter-RAPTOR Guard weights in /geo/state
    st0 = cli.request("GET", f"/api/v1/geo/state?topology_id={topo_id}")
    assert st0["bgp_hijack"]["status"] == "idle"
    assert len(st0["rpki_defense"]["roa_entries"]) >= 6
    assert len(st0["rpki_defense"]["guard_weights"]) == 2
    print(
        f"[PASS] /geo/state reports {len(st0['rpki_defense']['roa_entries'])} ROAs and "
        f"{len(st0['rpki_defense']['guard_weights'])} Counter-RAPTOR Guard weights"
    )

    # 3. Trigger BGP Prefix Hijack + Asymmetric AS Path (RAPTOR) from rogue AS12389 (RU)
    hj = cli.request(
        "POST",
        "/api/v1/geo/bgp/hijack",
        {
            "rogue_country_code": "RU",
            "target_role": "guard",
            "asymmetric_raptor": True,
            "topology_id": topo_id,
        },
    )
    assert hj["deflected"] is False
    assert hj["bgp_hijack"]["active"] is True
    assert hj["bgp_hijack"]["asymmetric_raptor"] is True
    assert hj["correlation_risk_alert"]["severity"] == "critical"
    prev_guard = hj["bgp_hijack"]["target_node_id"]
    print(
        f"[PASS] BGP Prefix Hijack + RAPTOR active: {hj['bgp_hijack']['rogue_as']} -> "
        f"{hj['bgp_hijack']['announced_prefix']} (+{hj['bgp_hijack']['detour_added_rtt_ms']} ms)"
    )

    # 4. Enable RPKI / ROV + Counter-RAPTOR -> automated ONYX circuit evacuation
    evac_res = cli.request(
        "POST",
        "/api/v1/geo/rpki/toggle",
        {"enabled": True, "topology_id": topo_id},
    )
    assert evac_res["evacuated"] is True
    assert evac_res["bgp_hijack"]["status"] == "evacuated"
    evac = evac_res["rpki_defense"]["evacuated_circuit"]
    assert evac["new_guard_id"] != prev_guard
    print(
        f"[PASS] RPKI/ROV + Counter-RAPTOR evacuated circuit: {evac['previous_guard_name']} -> "
        f"{evac['new_guard_name']} ({evac['new_guard_as']}, score {evac['new_guard_resilience_score']}/100)"
    )

    # 5. Attempt new BGP hijack while RPKI/ROV active -> live deflection
    def_res = cli.request(
        "POST",
        "/api/v1/geo/bgp/hijack",
        {
            "rogue_country_code": "CN",
            "target_role": "exit",
            "asymmetric_raptor": False,
            "topology_id": topo_id,
        },
    )
    assert def_res["deflected"] is True
    assert def_res["bgp_hijack"]["status"] == "deflected"
    assert def_res["bgp_hijack"]["rov_verdict"] == "invalid_origin_and_length"
    print(f"[PASS] RPKI ROV deflected rogue announcement: {def_res['bgp_hijack']['rov_reason']}")

    # 6. Clean reset
    rst = cli.request("POST", "/api/v1/geo/reset", {})
    assert rst["bgp_hijack"]["status"] == "idle"
    assert rst["rpki_defense"]["enabled"] is False
    print("[PASS] Phase 15 live verification succeeded cleanly!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
