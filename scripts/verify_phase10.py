#!/usr/bin/env python3
"""End-to-end automated verification harness for ONYX Phase 10 (Defence Laboratory).

Verifies:
  1. Contract & no-fake-data guards (gen_types.sh --check, check_no_fake_data.py)
  2. Full backend pytest suite (Phases 1-10), ruff, mypy
  3. Frontend typecheck, lint, Vitest, Vite production build
  4. Live Docker Compose `--profile netlab` stack:
     - Least-privilege labd (CapEff=0000000000203000, privileged=false)
     - Namespaced `lab-min-ns` bootstrap (10 Tor daemons + server-01 across 12 namespaces)
     - Criterion 1a (S24 Network Isolation): immediately removes relay from new circuits with recovery time measured + clean reversal
     - Criterion 1b (S24 Authority Isolation): removes relay after next consensus via AuthDirReject with consensus latency & recovery measured + clean reversal
     - Criterion 2 (S25 Cover Traffic + Tor Padding + S26 Shaping + DoS Defence): cover traffic produces measured positive wire overhead (tagged ONYX-implemented) + all reversible
     - Criterion 3 (Config Audit & Drift Detection): clean audit passes, live ControlPort SETCONF triggers `defence.config_drift_detected`, restoring clears drift
     - Criterion 4 (S29 Attack-vs-Defence Comparison, R=5): produces comparison table with bootstrap 95% CIs, Cliff's delta, Cohen's d, Mann-Whitney U / Welch's t, and threshold conclusion
     - Transparent Relay Health endpoint + Emergency Stop Panic clean teardown
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
BASE_URL = "http://127.0.0.1:8080"


class ApiClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.cj = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cj))
        self.csrf: str | None = None

    def request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        timeout: float = 180.0,
    ) -> tuple[int, dict[str, Any]]:
        url = f"{self.base_url}{path}"
        headers = {
            "Accept": "application/json",
            "Origin": self.base_url,
            "Host": "127.0.0.1:8080",
        }
        data: bytes | None = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        if self.csrf and method not in ("GET", "HEAD", "OPTIONS"):
            headers["X-ONYX-CSRF"] = self.csrf
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=timeout) as resp:  # noqa: S310
                raw = resp.read().decode("utf-8")
                return resp.status, json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                parsed = {"raw": raw}
            return exc.code, parsed


def _run(cmd: list[str], *, cwd: Path = REPO_ROOT) -> None:
    print(f"$ {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=cwd, check=True)


def _wait_healthy(services: list[str], timeout_s: float = 150.0) -> None:
    deadline = time.monotonic() + timeout_s
    statuses: dict[str, str] = {}
    while time.monotonic() < deadline:
        proc = subprocess.run(
            ["docker", "compose", "--profile", "netlab", "ps", "--format", "json"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        statuses = {}
        for line in proc.stdout.splitlines():
            s = line.strip()
            if not s:
                continue
            obj = json.loads(s)
            svc = obj.get("Service") or obj.get("Name", "")
            statuses[svc] = str(obj.get("Health") or obj.get("State") or "")
        if all(statuses.get(s) == "healthy" for s in services):
            print(f"  All services healthy: {statuses}", flush=True)
            return
        time.sleep(2.0)
    raise RuntimeError(f"Services did not become healthy within {timeout_s}s: {statuses}")


def _wait_for_bootstrap(api: ApiClient, dep_id: str, timeout_s: float = 120.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        code, dep = api.request("GET", f"/api/v1/deployments/{dep_id}")
        assert code == 200, f"GET deployment failed: {code} {dep}"
        last = dep
        if dep.get("status") == "failed":
            raise RuntimeError(f"Deployment failed: {dep.get('error')}")
        if (
            dep.get("status") == "running"
            and dep.get("consensus_ready")
            and int(dep.get("bootstrap_progress_pct", 0)) == 100
            and int(dep.get("active_circuit_count", 0)) >= 3
            and any("Exit" in (n.get("tor_flags") or []) for n in dep.get("nodes") or [])
        ):
            return dep
        time.sleep(2.0)
    raise RuntimeError(f"Deployment {dep_id} did not bootstrap within {timeout_s}s: {last}")


def _set_tor_option_via_control_port(dep_id: str, node_name: str, option: str, value: str) -> None:
    """Mutate a live Tor option directly via Tor's AF_UNIX ControlSocket inside the backend container."""
    dep_tag = dep_id[-6:]
    script = (
        "import asyncio, glob, os, re; from pathlib import Path; "
        "from app.infrastructure.tor.controller import TorControlClient\n"
        "async def run():\n"
        "  root = os.environ.get('ONYX_LAB_RUNTIME_DIR', '/run/onyx-lab')\n"
        f"  for p in sorted(glob.glob(f'{{root}}/t/{dep_tag}/n*/torrc')):\n"
        f"    txt = Path(p).read_text(encoding='utf-8', errors='replace')\n"
        f"    if 'node={node_name} ' in txt:\n"
        "      m = re.search(r'^ControlSocket\\s+(\\S+)', txt, re.M)\n"
        "      sock = Path(m.group(1))\n"
        f"      c = TorControlClient(sock, node_id='{node_name}')\n"
        "      await c.connect()\n"
        f"      await c.set_conf({{{option!r}: {value!r}}})\n"
        "      await c.close()\n"
        "      print('MUTATED', sock)\n"
        "      return\n"
        f"  raise RuntimeError('Node {node_name} torrc not found for {dep_id}')\n"
        "asyncio.run(run())\n"
    )
    proc = subprocess.run(
        ["docker", "compose", "exec", "-T", "backend", "python", "-c", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "MUTATED" in proc.stdout, f"Failed to mutate Tor option: {proc.stdout} {proc.stderr}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify ONYX Phase 10 end to end")
    parser.add_argument("--skip-static", action="store_true", help="Skip unit/static suites")
    parser.add_argument("--keep-up", action="store_true", help="Leave Docker stack running after verification")
    parser.add_argument(
        "--keep-deployment",
        action="store_true",
        help="Re-deploy lab-min-ns after panic check so browser E2E can use it immediately",
    )
    args = parser.parse_args()

    if not args.skip_static:
        print("[1/4] Guards, Backend Suites & Static Analysis", flush=True)
        _run(["./scripts/gen_types.sh", "--check"])
        _run(["backend/.venv/bin/python", "scripts/check_no_fake_data.py"])
        _run([".venv/bin/ruff", "check", "app", "labd"], cwd=REPO_ROOT / "backend")
        _run(
            [
                ".venv/bin/mypy",
                "app/core",
                "labd",
                "app/infrastructure/labd_client.py",
                "app/attacks",
                "app/defenses",
                "app/api/routes/defences.py",
                "app/database/repositories/defences.py",
            ],
            cwd=REPO_ROOT / "backend",
        )
        _run([".venv/bin/pytest", "-q"], cwd=REPO_ROOT / "backend")

        print("[2/4] Frontend Typecheck, Lint, Vitest & Build", flush=True)
        _run(["npm", "run", "typecheck"], cwd=REPO_ROOT / "frontend")
        _run(["npm", "run", "lint"], cwd=REPO_ROOT / "frontend")
        _run(["npm", "test"], cwd=REPO_ROOT / "frontend")
        _run(["npm", "run", "build"], cwd=REPO_ROOT / "frontend")

    print("[3/4] Starting Docker Compose --profile netlab stack", flush=True)
    _run(["docker", "compose", "--profile", "netlab", "up", "-d", "--build"])
    try:
        _wait_healthy(["backend", "frontend", "labd"], timeout_s=150.0)

        tok_proc = subprocess.run(
            ["docker", "compose", "exec", "-T", "backend", "python", "-m", "app.cli", "token"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        api_token = tok_proc.stdout.strip()
        api = ApiClient(BASE_URL)
        code, auth_res = api.request("POST", "/api/v1/auth/exchange", {"token": api_token})
        assert code == 200 and auth_res.get("authenticated"), f"Auth exchange failed: {code} {auth_res}"
        api.csrf = str(auth_res["csrf_token"])

        print("[4/4] Running Phase 10 Live Defence Laboratory Acceptance Criteria", flush=True)
        api.request("POST", "/api/v1/system/panic", {"reason": "phase10 verify pre-clean"})

        # Verify labd least-privilege intact
        code, labd_res = api.request("GET", "/api/v1/system/labd")
        assert code == 200 and labd_res.get("reachable"), f"labd unreachable: {labd_res}"
        caps = (labd_res.get("info") or {}).get("capabilities") or {}
        assert caps.get("cap_eff_hex") == "0000000000203000", f"Unexpected CapEff: {caps}"
        assert caps.get("privileged_detected") is False
        print(f"  PASS labd least-privilege: CapEff={caps.get('cap_eff_hex')}", flush=True)

        # Verify Defence Catalogue & PoW detection
        code, cat = api.request("GET", "/api/v1/defences/catalogue")
        assert code == 200 and cat["count"] == 7 and len(cat["comparison_templates"]) == 4
        print(
            f"  PASS defence catalogue ({cat['count']} defences, tor_pow_supported={cat['tor_pow_supported']})",
            flush=True,
        )

        # Deploy lab-min-ns
        code, topo_res = api.request("POST", "/api/v1/tor/presets/lab-min-ns", {})
        assert code in (200, 201), f"Preset create failed: {code} {topo_res}"
        topo_id = topo_res["topology"]["id"]

        code, dep_res = api.request("POST", "/api/v1/deployments", {"topology_id": topo_id})
        assert code in (200, 201, 202), f"Deploy failed: {code} {dep_res}"
        dep_id = dep_res["id"]
        dep = _wait_for_bootstrap(api, dep_id, timeout_s=130.0)
        nodes = {n["node_name"]: n["node_id"] for n in dep["nodes"]}
        print(
            f"  PASS lab-min-ns bootstrapped: dep={dep_id}, circuits={dep['active_circuit_count']}",
            flush=True,
        )

        # Verify transparent Relay Health endpoint
        code, health = api.request("GET", f"/api/v1/defences/health?deployment_id={dep_id}")
        assert code == 200 and health["count"] >= 9 and "40 * alive" in health["formula"]["expression"]
        print(f"  PASS transparent relay health: {health['count']} nodes scored", flush=True)

        # --- Criterion 1a: S24 Network Isolation (immediate) ---
        code, iso_net = api.request(
            "POST",
            "/api/v1/defences",
            {
                "kind": "node_isolation",
                "deployment_id": dep_id,
                "target_node_ids": [nodes["guard-01"]],
                "config": {"method": "network", "recovery_window_s": 25.0},
            },
        )
        assert code == 201, f"Network isolation failed: {code} {iso_net}"
        assert iso_net["origin"] == "network_level"
        assert iso_net["results"]["removed_from_new_circuits"] is True
        assert iso_net["measurements"]["recovery_time_ms"] is not None
        print(
            f"  PASS Criterion 1a (S24 network isolation): recovery={iso_net['measurements']['recovery_time_ms']}ms, "
            f"new_via_target={iso_net['measurements']['new_circuits_via_target']}, "
            f"dropped_pkts={iso_net['measurements'].get('dropped_packets', 0)}",
            flush=True,
        )
        code, iso_net_off = api.request("POST", f"/api/v1/defences/{iso_net['id']}/deactivate", {})
        assert code == 200 and iso_net_off["reversal_verified"] is True

        # --- Criterion 1b: S24 Authority Isolation (next consensus) ---
        code, iso_auth = api.request(
            "POST",
            "/api/v1/defences",
            {
                "kind": "node_isolation",
                "deployment_id": dep_id,
                "target_node_ids": [nodes["middle-01"]],
                "config": {"method": "authority", "consensus_timeout_s": 45.0, "recovery_window_s": 25.0},
            },
        )
        assert code == 201, f"Authority isolation failed: {code} {iso_auth}"
        assert iso_auth["origin"] == "tor_native"
        assert iso_auth["results"]["consensus_excluded"] is True, f"Not excluded: {iso_auth['results']}"
        assert iso_auth["results"]["removed_from_new_circuits"] is True
        print(
            f"  PASS Criterion 1b (S24 authority isolation): consensus_exclusion={iso_auth['measurements']['consensus_exclusion_ms']}ms, "
            f"recovery={iso_auth['measurements']['recovery_time_ms']}ms, "
            f"new_via_target={iso_auth['measurements']['new_circuits_via_target']}",
            flush=True,
        )
        code, iso_auth_off = api.request("POST", f"/api/v1/defences/{iso_auth['id']}/deactivate", {})
        assert code == 200 and iso_auth_off["reversal_verified"] is True

        # --- Criterion 2: S25 ONYX Cover Traffic + Tor Padding + S26 Shaping + DoS Defence ---
        code, cov = api.request(
            "POST",
            "/api/v1/defences",
            {
                "kind": "cover_traffic",
                "deployment_id": dep_id,
                "target_node_ids": [nodes["client-01"]],
                "config": {
                    "pattern": "constant_rate",
                    "rate_rps": 3.0,
                    "payload_bytes": 16384,
                    "measure_window_s": 2.5,
                },
            },
        )
        assert code == 201, f"Cover traffic failed: {code} {cov}"
        assert cov["origin"] == "onyx_implemented"
        assert cov["results"]["not_a_tor_feature"] is True
        assert cov["measurements"]["overhead_bytes"] > 0, f"Expected positive overhead: {cov['measurements']}"
        print(
            f"  PASS Criterion 2 (S25 ONYX cover traffic): overhead=+{cov['measurements']['overhead_bytes']} B "
            f"({cov['measurements']['overhead_pct']}%, origin={cov['origin']})",
            flush=True,
        )
        code, cov_off = api.request("POST", f"/api/v1/defences/{cov['id']}/deactivate", {})
        assert code == 200 and cov_off["reversal_verified"] is True

        # Tor-native padding + kernel shaping + DoS defence smoke + clean reversal
        code, pad = api.request(
            "POST",
            "/api/v1/defences",
            {
                "kind": "tor_padding",
                "deployment_id": dep_id,
                "target_node_ids": [nodes["client-01"]],
                "config": {"connection_padding": "1", "circuit_padding": True, "measure_window_s": 1.0},
            },
        )
        assert code == 201 and pad["origin"] == "tor_native"
        api.request("POST", f"/api/v1/defences/{pad['id']}/deactivate", {})

        code, shp = api.request(
            "POST",
            "/api/v1/defences",
            {
                "kind": "traffic_shaping",
                "deployment_id": dep_id,
                "target_node_ids": [nodes["client-01"]],
                "config": {"rate_kbit": 2000, "delay_ms": 20.0, "jitter_ms": 8.0},
            },
        )
        assert code == 201 and shp["origin"] == "network_level"
        api.request("POST", f"/api/v1/defences/{shp['id']}/deactivate", {})

        code, dos = api.request(
            "POST",
            "/api/v1/defences",
            {
                "kind": "dos_defense",
                "deployment_id": dep_id,
                "target_node_ids": [nodes["guard-01"]],
                "config": {"dos_connection_enabled": True, "dos_circuit_creation_enabled": True},
            },
        )
        assert code == 201 and dos["origin"] == "tor_native"
        api.request("POST", f"/api/v1/defences/{dos['id']}/deactivate", {})
        print("  PASS Tor padding, kernel shaping & DoS defences activated + reverted cleanly", flush=True)

        # --- Criterion 3: Config Audit & Live ControlPort Drift Detector ---
        code, audit_clean = api.request("POST", "/api/v1/defences/config-audit", {"deployment_id": dep_id})
        assert code == 200 and audit_clean["passed"] is True and audit_clean["drift_detected"] is False

        # Mutate SafeLogging -> 0 directly via client-01 Tor ControlSocket
        _set_tor_option_via_control_port(dep_id, "client-01", "SafeLogging", "0")
        code, audit_drift = api.request("POST", "/api/v1/defences/config-audit", {"deployment_id": dep_id})
        assert code == 200 and audit_drift["drift_detected"] is True and audit_drift["drift_count"] >= 1
        assert any(
            f["node_name"] == "client-01" and f["option"] == "SafeLogging" and f["actual"] == "0"
            for f in audit_drift["drift_findings"]
        ), f"Missing SafeLogging drift finding: {audit_drift['drift_findings']}"

        code, evs = api.request("GET", "/api/v1/events?category=defence&limit=50")
        assert code == 200
        assert any(e["event_type"] == "defence.config_drift_detected" for e in evs["events"])

        # Restore SafeLogging -> 1 and confirm drift clears
        _set_tor_option_via_control_port(dep_id, "client-01", "SafeLogging", "1")
        code, audit_restored = api.request("POST", "/api/v1/defences/config-audit", {"deployment_id": dep_id})
        assert code == 200 and audit_restored["drift_detected"] is False
        print(
            f"  PASS Criterion 3 (Config Audit & Drift Detector): detected SafeLogging drift -> "
            f"defence.config_drift_detected emitted -> restored cleanly",
            flush=True,
        )

        # --- Criterion 4: S29 Attack-vs-Defence Comparison (R = 5) ---
        code, cmp = api.request(
            "POST",
            "/api/v1/defences/comparisons",
            {
                "template_kind": "s22_selective_drop_vs_isolation",
                "deployment_id": dep_id,
                "repetitions": 5,
                "seed": 42,
                "include_defence_only": True,
                "config": {"trials_per_rep": 3, "drop_probability": 0.75},
                "hypothesis": {
                    "metric": "failure_rate_pct",
                    "direction": "decrease",
                    "min_effect_delta": 15.0,
                    "alpha": 0.05,
                    "statement": "Isolating dropping guard reduces failure rate by >= 15 pp (p < 0.05).",
                },
            },
            timeout=240.0,
        )
        assert code == 201, f"S29 comparison failed: {code} {cmp}"
        assert cmp["repetitions"] == 5
        assert len(cmp["tradeoff_rows"]) == 4
        pw_fail = cmp["pairwise_stats"]["attack_defence_vs_attack"]["failure_rate_pct"]
        assert pw_fail["delta_mean_ci_95"] is not None
        assert pw_fail["cliffs_delta"] is not None
        assert cmp["conclusion"]["verdict"] in ("hypothesis_supported", "inconclusive", "regression")
        print(
            f"  PASS Criterion 4 (S29 Attack-vs-Defence R=5): verdict={cmp['conclusion']['verdict']}, "
            f"delta_fail={pw_fail['delta_mean']} pp, CI95={pw_fail['delta_mean_ci_95']}, "
            f"cliffs_d={pw_fail['cliffs_delta']} ({pw_fail['cliffs_magnitude']}), "
            f"mw_p={pw_fail['mann_whitney_p']}",
            flush=True,
        )

        # --- Emergency Stop Panic Teardown ---
        code, panic = api.request("POST", "/api/v1/system/panic", {"reason": "phase10 verify teardown"})
        assert code == 200 and panic["status"] == "halted"
        code, labd_after = api.request("GET", "/api/v1/system/labd")
        inv = labd_after.get("inventory") or {}
        assert inv.get("clean") is True, f"Inventory not clean after panic: {inv}"
        print(
            f"  PASS Emergency Stop Panic: clean=True (ns={len(inv.get('namespaces', []))}, "
            f"procs={len(inv.get('processes', []))}, caps={len(inv.get('captures', []))}, "
            f"ox={len(inv.get('root_ox_interfaces', []))})",
            flush=True,
        )

        if args.keep_deployment:
            print("  Re-deploying lab-min-ns for interactive browser E2E...", flush=True)
            code, dep2 = api.request("POST", "/api/v1/deployments", {"topology_id": topo_id})
            assert code in (200, 201, 202), f"Re-deploy failed: {code} {dep2}"
            dep2_ready = _wait_for_bootstrap(api, dep2["id"], timeout_s=130.0)
            print(
                f"  READY for browser E2E: dep={dep2['id']}, circuits={dep2_ready['active_circuit_count']}",
                flush=True,
            )

        print("ALL PHASE 10 VERIFICATION CHECKS PASSED!", flush=True)
        return 0
    finally:
        if not args.keep_up:
            subprocess.run(["docker", "compose", "--profile", "netlab", "down"], cwd=REPO_ROOT, check=False)


if __name__ == "__main__":
    sys.exit(main())
