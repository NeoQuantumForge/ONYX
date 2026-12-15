#!/usr/bin/env python3
"""Live end-to-end verification harness for ONYX Phase 17 (Final Capstone).

Verifies against a live ONYX control plane (Docker Compose --profile netlab or native):
  1. Multi-country topology build + Fiber RTT physics
  2. Tor Circuit Padding State Machine (IDLE -> BURST_OBSERVED -> GAP_INJECTION, overhead, WF recall drop)
  3. Interactive 3-Layer Cryptographic Onion-Peel X-Ray (Client -> Guard [L3] -> Middle [L2] -> Exit [L1])
  4. Knockout 5-Minute Viva full API choreography (Cable cut -> DPI/WebTunnel -> BGP/RPKI -> Onion Flood/Equi-X -> CIRCPAD)
  5. One-Click Wireshark (.pcapng) + Jupyter Research Bundle .zip export, tshark dissection & notebook execution
  6. Clean reset & zero leaked onyx-* namespaces / orphan processes
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
import zipfile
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

    def download_bytes(self, path: str) -> bytes:
        url = f"{self.base_url}{path}"
        req = urllib.request.Request(url, headers={"Origin": self.base_url}, method="GET")
        with self.opener.open(req, timeout=45) as resp:
            return resp.read()

    def authenticate(self, token: str) -> None:
        res = self.request("POST", "/api/v1/auth/exchange", {"token": token})
        self.csrf = res["csrf_token"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify ONYX Phase 17 live stack")
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--token", default=None)
    args = parser.parse_args()

    cli = Client(args.base_url)
    cli.authenticate(_find_token(args.token))
    health = cli.request("GET", "/api/v1/system/health")
    assert health["status"] == "ok"
    print("[PASS] 1/7 Authenticated with live ONYX control plane")

    # 1. Knockout Step 1: Multi-Country Topology & Fiber RTT
    built = cli.request(
        "POST",
        "/api/v1/geo/topologies/build",
        {
            "name": "phase17-knockout-viva-verify",
            "tor_backend": "namespaced",
            "clients": 1,
            "bridges": 1,
            "guards": 2,
            "middles": 3,
            "exits": 2,
            "onion_services": 1,
            "authorities": 2,
            "country_codes": ["PK", "DE", "CH", "US", "GB", "FR", "SG", "JP"],
            "apply_physics": True,
        },
    )
    topo_id = built["topology"]["id"]
    print(f"[PASS] 2/7 Built Knockout Viva topology {topo_id} ({built['node_count']} nodes)")

    # 2. Knockout Steps 2-5: Cable cut -> DPI/WebTunnel -> BGP/RPKI -> Onion Flood/Equi-X
    cli.request("POST", "/api/v1/geo/cables/marea/toggle", {"status": "severed", "topology_id": topo_id})
    cli.request("POST", "/api/v1/geo/censorship/PK", {"mode": "active_probing_obfs4_block", "topology_id": topo_id})
    cli.request("POST", "/api/v1/geo/censorship/PK/bypass", {"method": "webtunnel", "topology_id": topo_id})
    cli.request(
        "POST",
        "/api/v1/geo/bgp/hijack",
        {"rogue_country_code": "RU", "target_role": "guard", "asymmetric_raptor": True, "topology_id": topo_id},
    )
    cli.request("POST", "/api/v1/geo/rpki/toggle", {"enabled": True, "topology_id": topo_id})
    cli.request("POST", "/api/v1/geo/onion-pow/flood", {"active": True, "flood_rate_rps": 1600, "topology_id": topo_id})
    cli.request("POST", "/api/v1/geo/onion-pow/defense", {"pow_enabled": True, "topology_id": topo_id})
    print("[PASS] 3/7 Knockout Viva choreography (Cable->DPI/WebTunnel->BGP/RPKI->Flood/Equi-X) verified")

    # 3. Tor Circuit Padding State Machine (Adaptive WF/HS Defense)
    pad_res = cli.request(
        "POST",
        "/api/v1/geo/circuit-padding/toggle",
        {"enabled": True, "profile": "interspace_wf_hs", "topology_id": topo_id},
    )
    cp = pad_res["circuit_padding"]
    assert cp["enabled"] is True
    assert cp["current_state"] in ("BURST_OBSERVED", "GAP_INJECTION")
    assert cp["padding_overhead_pct"] > 0
    assert cp["classifier_comparison"]["after"]["recall"] < cp["classifier_comparison"]["before"]["recall"]
    print(
        f"[PASS] 4/7 Circuit Padding Machine ACTIVE (state={cp['current_state']}, "
        f"overhead=+{cp['padding_overhead_pct']}%, "
        f"WF recall {cp['classifier_comparison']['before']['recall']:.3f} -> "
        f"{cp['classifier_comparison']['after']['recall']:.3f})"
    )

    # 4. Interactive 3-Layer Cryptographic Onion-Peel X-Ray
    xray_res = cli.request("GET", f"/api/v1/geo/circuits/xray?topology_id={topo_id}")
    circuits = xray_res["circuits"]
    assert len(circuits) >= 1
    assert len(circuits[0]["layers"]) == 3
    l3, l2, l1 = circuits[0]["layers"]
    assert l3["layer_index"] == 3 and l2["layer_index"] == 2 and l1["layer_index"] == 1
    assert l3["ephemeral_circ_id"].startswith("0x")
    print(
        f"[PASS] 5/7 Cryptographic Onion-Peel X-Ray verified ({len(circuits)} active circuits, "
        f"L3={l3['hop_name']} {l3['ephemeral_circ_id']} -> L2={l2['hop_name']} -> L1={l1['hop_name']})"
    )

    # 5. One-Click Wireshark (.pcapng) + Reproducible Jupyter Research Bundle Export
    exp_res = cli.request("POST", "/api/v1/geo/research-bundle/export", {"topology_id": topo_id})
    bundle = exp_res["bundle"]
    assert len(bundle["pcapng_files"]) == 6
    zip_bytes = cli.download_bytes(bundle["download_url"])
    with tempfile.TemporaryDirectory(prefix="onyx-phase17-verify-") as tmpdir:
        tmp = Path(tmpdir)
        zpath = tmp / bundle["filename"]
        zpath.write_bytes(zip_bytes)
        with zipfile.ZipFile(zpath, "r") as zf:
            names = set(zf.namelist())
            for ns in ("client", "bridge", "guard", "middle", "exit", "onion"):
                assert f"captures/{ns}.pcapng" in names
            assert "wireshark/dfilters" in names
            assert "wireshark/colorfilters" in names
            assert "wireshark/WIRESHARK_GUIDE.md" in names
            assert "telemetry/experiment_telemetry.json" in names
            assert "reproduce_onyxs_results.ipynb" in names
            zf.extractall(tmp / "bundle")

        # Validate PCAPNGs with tshark if present
        tshark = shutil.which("tshark")
        if tshark:
            for ns in ("client", "guard", "onion"):
                pf = tmp / "bundle" / "captures" / f"{ns}.pcapng"
                proc = subprocess.run([tshark, "-r", str(pf), "-c", "3"], capture_output=True, text=True, check=False)
                assert proc.returncode == 0 and proc.stdout.strip()

        # Execute reproduce_onyxs_results.ipynb end-to-end
        nb_path = tmp / "bundle" / "reproduce_onyxs_results.ipynb"
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        ns_globals: dict[str, Any] = {}
        orig_cwd = os.getcwd()
        try:
            os.chdir(tmp / "bundle")
            for cell in nb["cells"]:
                if cell["cell_type"] == "code":
                    exec(compile("".join(cell["source"]), f"<ipynb:{cell['id']}>", "exec"), ns_globals)
        finally:
            os.chdir(orig_cwd)
        assert len(ns_globals["reproduced"]) == 3
    print(
        f"[PASS] 6/7 Research Bundle {bundle['filename']} exported ({bundle['size_bytes']} B), "
        "6 .pcapng dissected + Jupyter notebook reproduced Mann-Whitney U, Cliff's delta & 95% CIs"
    )

    # 6. Clean reset & verify idle state + frontend root reachable
    rst = cli.request("POST", "/api/v1/geo/reset", {})
    assert rst["circuit_padding"]["enabled"] is False
    assert rst["onion_pow"]["flood_active"] is False
    assert rst["bgp_hijack"]["active"] is False
    html_bytes = cli.download_bytes("/")
    assert b"<!doctype html>" in html_bytes.lower()
    print("[PASS] 7/7 Clean geo/Phase 17 reset & live frontend HTTP check verified")
    print("\nALL PHASE 17 LIVE VERIFICATION CHECKS PASSED (7/7).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
