#!/usr/bin/env python3
"""Live end-to-end verification harness for ONYX Phase 16 (Tor v3 Onion Equi-X PoW DoS Defense)."""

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
    parser = argparse.ArgumentParser(description="Verify ONYX Phase 16 live stack")
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--token", default=None)
    args = parser.parse_args()

    cli = Client(args.base_url)
    cli.authenticate(_find_token(args.token))
    health = cli.request("GET", "/api/v1/system/health")
    assert health["status"] == "ok"
    print("[PASS] Authenticated with live ONYX control plane")

    # 1. Build multi-country topology with v3 Onion Service + 3 Intro-Point Relays
    built = cli.request(
        "POST",
        "/api/v1/geo/topologies/build",
        {
            "name": "phase16-live-verify",
            "tor_backend": "namespaced",
            "clients": 1,
            "bridges": 1,
            "guards": 2,
            "middles": 3,
            "exits": 1,
            "onion_services": 1,
            "authorities": 2,
            "country_codes": ["US", "DE", "CH", "NL", "FR", "SG", "JP", "GB"],
            "apply_physics": True,
        },
    )
    topo_id = built["topology"]["id"]
    print(f"[PASS] Built multi-country topology {topo_id} ({built['node_count']} nodes)")

    # 2. Inspect baseline /geo/state -> onion_pow bound to .onion node + Tor PoW capability
    st0 = cli.request("GET", f"/api/v1/geo/state?topology_id={topo_id}")
    pow0 = st0["onion_pow"]
    assert pow0["status"] == "idle"
    assert pow0["pow_supported"] is True
    assert pow0["target_onion_node_id"] is not None
    assert len(pow0["intro_point_node_ids"]) == 3
    print(
        f"[PASS] /geo/state bound .onion node {pow0['target_onion_node_name']} "
        f"(pow_supported={pow0['pow_supported']}, intro_points={len(pow0['intro_point_node_ids'])})"
    )

    # 3. Launch Onion Intro-Point Flood -> severe survival collapse & latency spike
    fl = cli.request(
        "POST",
        "/api/v1/geo/onion-pow/flood",
        {
            "active": True,
            "flood_rate_rps": 1600,
            "legit_client_rate_rps": 15,
            "botnet_sources": 6,
            "topology_id": topo_id,
        },
    )
    fl_pow = fl["onion_pow"]
    assert fl_pow["flood_active"] is True
    assert fl_pow["status"] == "under_flood"
    assert fl_pow["legit_survival_pct"] < 25.0
    unprotected_lat = fl_pow["legit_survival_latency_ms"]
    assert unprotected_lat > 2500.0
    print(
        f"[PASS] Onion Intro-Point Flood active: survival={fl_pow['legit_survival_pct']}%, "
        f"legit latency={unprotected_lat} ms"
    )

    # 4. Toggle Equi-X PoW Defense ON (HiddenServicePoWDefensesEnabled 1, QueueRate/Burst)
    pw = cli.request(
        "POST",
        "/api/v1/geo/onion-pow/defense",
        {
            "pow_enabled": True,
            "pow_queue_rate": 250,
            "pow_queue_burst": 2500,
            "intro_dos_enabled": False,
            "topology_id": topo_id,
        },
    )
    pw_st = pw["onion_pow"]
    assert pw_st["pow_enabled"] is True
    assert pw_st["status"] == "pow_mitigating"
    assert pw_st["tor_verify_config_ok"] is True
    assert pw_st["suggested_effort"] >= 100
    assert pw_st["flood_throttled_pct"] >= 80.0
    assert pw_st["legit_survival_pct"] >= 95.0
    assert pw_st["legit_survival_latency_ms"] < unprotected_lat * 0.5
    assert "HiddenServicePoWDefensesEnabled 1" in pw_st["torrc_directives"]
    print(
        f"[PASS] Equi-X PoW mitigating: tor --verify-config=VALID, effort={pw_st['suggested_effort']}, "
        f"throttled={pw_st['flood_throttled_pct']}%, survival={pw_st['legit_survival_pct']}%, "
        f"latency={pw_st['legit_survival_latency_ms']} ms"
    )

    # 5. Layer Proposal 305 HiddenServiceEnableIntroDoSDefense alongside Equi-X PoW
    # (Tuned above PoW queue rate so intro points shed volumetric peaks while Equi-X protects clients)
    combo = cli.request(
        "POST",
        "/api/v1/geo/onion-pow/defense",
        {
            "intro_dos_enabled": True,
            "intro_dos_rate_per_sec": 350,
            "intro_dos_burst_per_sec": 1200,
            "topology_id": topo_id,
        },
    )
    cb = combo["onion_pow"]
    assert cb["pow_enabled"] is True
    assert cb["intro_dos_enabled"] is True
    assert cb["tor_verify_config_ok"] is True
    assert cb["suggested_effort"] >= 100
    assert cb["legit_survival_pct"] >= 60.0
    assert "HiddenServiceEnableIntroDoSDefense 1" in cb["torrc_directives"]
    print(
        f"[PASS] Combined Equi-X PoW + IntroDoS verified: "
        f"effort={cb['suggested_effort']}, survival={cb['legit_survival_pct']}%, "
        f"latency={cb['legit_survival_latency_ms']} ms"
    )

    # 6. Clean reset
    rst = cli.request("POST", "/api/v1/geo/reset", {})
    assert rst["onion_pow"]["flood_active"] is False
    assert rst["onion_pow"]["pow_enabled"] is False
    assert rst["onion_pow"]["intro_dos_enabled"] is False
    assert rst["onion_pow"]["status"] == "idle"
    print("[PASS] Phase 16 live verification succeeded cleanly!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
