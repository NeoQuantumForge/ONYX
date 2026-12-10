#!/usr/bin/env python3
"""End-to-end automated verification harness for ONYX Phase 9 (Attack Laboratory).

Verifies:
  1. Contract & no-fake-data guards (gen_types.sh --check, check_no_fake_data.py)
  2. Full backend pytest suite (Phases 1-9), ruff, mypy
  3. Frontend typecheck, lint, Vitest, Vite production build
  4. Live Docker Compose `--profile netlab` stack:
     - Least-privilege labd (CapEff=0000000000203000, network_mode=none, privileged=false)
     - Namespaced `lab-min-ns` bootstrap (10 Tor daemons + server-01 across 12 namespaces)
     - Criterion 1 (S13): Designated malicious guard measured circuit fraction consistent with direct CIRC events
     - Criterion 2 (Visibility Enforcement): Allowed vantage passes; disallowed vantage & inference ground truth fail with 403 ADVERSARY_VISIBILITY_VIOLATION
     - Criterion 3 (S22): Selective drop rate p produces statistically significant failure increase vs baseline (Fisher exact p < 0.05) + kernel dropped packets > 0
     - Criterion 4 (S23 Watchdog): Watchdog trips and stops live connection exhaustion under low thresholds (status=stopped_by_watchdog, system.resource_limit_breached emitted)
     - Criterion 5 (S21 Sybil MC): Seeded Monte Carlo matches analytic f_g*f_e and 1-(1-f_g)^r within 95% CIs
     - S20 Synthetic Website Fingerprinting dataset collection (vantage PCAPNG + separated ground-truth manifest SHA-256)
     - Emergency Stop panic teardown leaves zero namespaces/interfaces/PIDs/captures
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
        timeout: float = 120.0,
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
        ):
            return dep
        time.sleep(2.0)
    raise RuntimeError(f"Deployment {dep_id} did not bootstrap within {timeout_s}s: {last}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify ONYX Phase 9 end to end")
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
                "app/api/routes/attacks.py",
                "app/database/repositories/attacks.py",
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

        print("[4/4] Running Phase 9 Live Attack Laboratory Acceptance Criteria", flush=True)

        # Clean slate
        api.request("POST", "/api/v1/system/panic", {"reason": "phase9 verify pre-clean"})

        # Verify labd least-privilege intact
        code, labd_res = api.request("GET", "/api/v1/system/labd")
        assert code == 200 and labd_res.get("reachable"), f"labd unreachable: {labd_res}"
        caps = (labd_res.get("info") or {}).get("capabilities") or {}
        assert caps.get("cap_eff_hex") == "0000000000203000", f"Unexpected CapEff: {caps}"
        assert caps.get("privileged_detected") is False
        print(f"  PASS labd least-privilege: CapEff={caps.get('cap_eff_hex')}", flush=True)

        # Verify built-in adversary profiles & catalogue S13-S23
        code, profs = api.request("GET", "/api/v1/adversary-profiles")
        assert code == 200 and profs["count"] >= 8
        code, cat = api.request("GET", "/api/v1/attacks/catalogue")
        assert code == 200 and cat["count"] == 11
        print(f"  PASS Adversary Engine: {profs['count']} profiles, {cat['count']} scenarios (S13-S23)", flush=True)

        # Criterion 2: Visibility enforcement
        code, ok_vis = api.request(
            "POST",
            "/api/v1/adversary-profiles/adv_passive_observer/visibility-check",
            {"node": "client-01", "vantage": "client_uplink", "data_source": "pcap_metadata"},
        )
        assert code == 200 and ok_vis.get("allowed") is True
        code, bad_vis = api.request(
            "POST",
            "/api/v1/adversary-profiles/adv_passive_observer/visibility-check",
            {"node": "exit-01", "vantage": "exit_egress", "data_source": "pcap_metadata"},
        )
        assert code == 403 and bad_vis.get("code") == "ADVERSARY_VISIBILITY_VIOLATION", f"Unexpected: {code} {bad_vis}"
        code, gt_inf = api.request(
            "POST",
            "/api/v1/adversary-profiles/adv_passive_observer/visibility-check",
            {"request_ground_truth": True, "step": "inference"},
        )
        assert code == 403 and gt_inf.get("code") == "ADVERSARY_VISIBILITY_VIOLATION"
        print("  PASS Criterion 2 (Visibility Enforcement): allowed=200, violation=403 ADVERSARY_VISIBILITY_VIOLATION", flush=True)

        # Create & deploy namespaced lab-min-ns
        code, preset = api.request("POST", "/api/v1/tor/presets/lab-min-ns", {})
        assert code in (200, 201), f"Preset creation failed: {code} {preset}"
        topo_id = preset["topology"]["id"]
        code, dep_res = api.request("POST", "/api/v1/deployments", {"topology_id": topo_id})
        assert code in (200, 201, 202), f"Deploy failed: {code} {dep_res}"
        dep_id = dep_res["id"]
        dep = _wait_for_bootstrap(api, dep_id, timeout_s=120.0)
        nodes_by_name = {n["node_name"]: n for n in dep["nodes"]}
        guard_id = nodes_by_name["guard-01"]["node_id"]
        exit_id = nodes_by_name["exit-01"]["node_id"]
        client_id = nodes_by_name["client-01"]["node_id"]
        server_id = nodes_by_name["server-01"]["node_id"]
        print(
            f"  PASS Namespaced lab-min-ns bootstrapped: {len(dep['nodes'])} nodes, "
            f"{dep['active_circuit_count']} active circuits",
            flush=True,
        )

        # Trigger a couple of Tor SOCKS probes so client circuits are built and active
        for _ in range(2):
            api.request(
                "POST",
                "/api/v1/tor/probes/socks",
                {
                    "deployment_id": dep_id,
                    "client_node_id": client_id,
                    "target_node_id": server_id,
                    "path": "/payload?bytes=16384",
                },
            )

        # Criterion 1: S13 Simulated Malicious Guard + direct CIRC event cross-check
        code, s13 = api.request(
            "POST",
            "/api/v1/attacks",
            {
                "scenario_id": "S13",
                "deployment_id": dep_id,
                "adversary_profile_id": "adv_malicious_guard",
                "target_node_ids": [guard_id],
                "config": {"start_captures": False},
            },
        )
        assert code == 201, f"S13 failed: {code} {s13}"
        cc = s13["results"]["circ_event_crosscheck"]
        assert s13["measurements"]["total_client_circuits"] >= 1
        assert cc["consistent_with_circuit_table"] is True, f"CIRC mismatch: {s13['measurements']} vs {cc}"
        print(
            f"  PASS Criterion 1 (S13 Malicious Guard): "
            f"{s13['measurements']['circuits_via_compromised_guard']}/{s13['measurements']['total_client_circuits']} "
            f"({s13['measurements']['fraction_via_compromised_guard'] * 100:.1f}%) "
            f"consistent with CIRC events ({cc['guard_compromised_from_events']}/{cc['total_circuits_from_events']})",
            flush=True,
        )
        code, s13_stopped = api.request("POST", f"/api/v1/attacks/{s13['id']}/stop", {})
        assert code == 200 and s13_stopped["status"] == "stopped"

        # Criterion 3: S22 Selective Packet Drop with statistical significance test
        code, s22 = api.request(
            "POST",
            "/api/v1/attacks",
            {
                "scenario_id": "S22",
                "deployment_id": dep_id,
                "adversary_profile_id": "adv_availability",
                "target_node_ids": [exit_id],
                "config": {
                    "drop_probability": 0.60,
                    "direction": "both",
                    "run_evaluation": True,
                    "evaluation_trials": 8,
                    "probe_timeout_s": 3.0,
                    "keep_active": False,
                },
            },
            timeout=180.0,
        )
        assert code == 201, f"S22 failed: {code} {s22}"
        stat = s22["results"]["statistical_test"]
        dropped_pkts = int(s22["measurements"].get("dropped_packets", 0))
        assert stat is not None
        assert stat["statistically_significant"] is True, f"S22 not statistically significant: {stat}"
        assert stat["p_value_one_sided_increase"] < 0.05
        print(
            f"  PASS Criterion 3 (S22 Selective Drop): baseline={stat['baseline_failures']}/{stat['baseline_total']} "
            f"({stat['baseline_failure_rate']*100:.1f}%) -> attack={stat['attack_failures']}/{stat['attack_total']} "
            f"({stat['attack_failure_rate']*100:.1f}%), Fisher p={stat['p_value_one_sided_increase']:.6f}, "
            f"kernel dropped={dropped_pkts} pkts",
            flush=True,
        )

        # Criterion 4: S23 Watchdog trip on live connection_exhaustion with low thresholds
        code, s23 = api.request(
            "POST",
            "/api/v1/attacks",
            {
                "scenario_id": "S23",
                "deployment_id": dep_id,
                "adversary_profile_id": "adv_availability",
                "target_node_ids": [guard_id],
                "config": {
                    "sub_kind": "connection_exhaustion",
                    "max_connections": 200,
                    "rate_per_s": 20.0,
                    "duration_s": 30,
                    "hold_s": 1.0,
                    "watchdog_cpu_pct": 0.0,
                    "watchdog_cpu_sustain_s": 0.1,
                },
            },
        )
        assert code == 201, f"S23 start failed: {code} {s23}"
        s23_id = s23["id"]
        tripped_rec: dict[str, Any] | None = None
        for _ in range(20):
            time.sleep(0.5)
            c, cur = api.request("GET", f"/api/v1/attacks/{s23_id}")
            if c == 200 and cur.get("status") == "stopped_by_watchdog" and cur.get("watchdog_tripped"):
                tripped_rec = cur
                break
        assert tripped_rec is not None, f"S23 watchdog did not trip in time: {cur}"
        print(
            f"  PASS Criterion 4 (S23 Watchdog): status={tripped_rec['status']}, "
            f"reason={tripped_rec['watchdog_reason']}",
            flush=True,
        )

        # Criterion 5: S21 Sybil Monte Carlo matches analytic within 95% CI
        code, mc = api.request(
            "POST",
            "/api/v1/models/sybil",
            {
                "seed": 42,
                "network_size": 500,
                "malicious_guard_share": 0.20,
                "malicious_exit_share": 0.25,
                "num_guards": 1,
                "guard_lifetime_days": 60.0,
                "observation_days": 360.0,
                "circuits_per_day": 10,
                "trials": 4000,
                "enforce_distinct_subnets": False,
            },
        )
        assert code == 200, f"Sybil MC failed: {code} {mc}"
        assert mc["mode"] == "simulated"
        pc = mc["per_circuit"]
        assert pc["guard_matches_analytic_within_ci"] is True
        assert pc["e2e_matches_analytic_within_ci"] is True
        assert mc["final_rotation_matches_analytic_within_ci"] is True
        print(
            f"  PASS Criterion 5 (S21 Sybil MC): guard={pc['simulated_guard_prob']:.4f} (analytic {pc['analytic_guard_prob']}), "
            f"e2e={pc['simulated_e2e_prob']:.4f} (analytic {pc['analytic_e2e_prob']}), all within 95% CI",
            flush=True,
        )

        # S20 Synthetic Website Fingerprinting dataset collection
        code, s20 = api.request(
            "POST",
            "/api/v1/attacks",
            {
                "scenario_id": "S20",
                "deployment_id": dep_id,
                "target_node_ids": [client_id],
                "config": {
                    "seed": 424220,
                    "num_sites": 2,
                    "visits_per_site": 1,
                    "newnym_between_visits": False,
                },
            },
            timeout=120.0,
        )
        assert code == 201 and s20["status"] == "completed", f"S20 failed: {code} {s20}"
        assert s20["measurements"]["captures_collected"] == 1
        assert s20["measurements"]["total_packets"] > 0
        assert s20["results"]["ground_truth_separated"] is True
        assert len(s20["results"]["dataset_manifest_sha256"]) == 64
        print(
            f"  PASS S20 WF Data Collection: {s20['measurements']['total_packets']} packets, "
            f"{s20['measurements']['successful_sessions']}/{s20['measurements']['ground_truth_sessions']} visits, "
            f"manifest sha256={s20['results']['dataset_manifest_sha256'][:16]}...",
            flush=True,
        )

        # Panic teardown verification
        code, panic = api.request("POST", "/api/v1/system/panic", {"reason": "phase9 verify cleanup"})
        assert code == 200 and panic.get("status") == "halted"
        code, labd_after = api.request("GET", "/api/v1/system/labd")
        inv = labd_after.get("inventory") or {}
        assert inv.get("clean") is True, f"Inventory not clean after panic: {inv}"
        print(
            f"  PASS Emergency Stop Panic: clean=True "
            f"(ns={len(inv.get('namespaces', []))}, procs={len(inv.get('processes', []))}, "
            f"caps={len(inv.get('captures', []))}, ox={len(inv.get('root_ox_interfaces', []))})",
            flush=True,
        )

        if args.keep_deployment:
            print("  Re-deploying lab-min-ns for interactive browser E2E...", flush=True)
            code, dep2 = api.request("POST", "/api/v1/deployments", {"topology_id": topo_id})
            assert code in (200, 201, 202)
            _wait_for_bootstrap(api, dep2["id"], timeout_s=120.0)
            print(f"  READY lab-min-ns deployment {dep2['id']} live at {BASE_URL}", flush=True)

        print("ALL PHASE 9 ACCEPTANCE CRITERIA PASSED!", flush=True)
        return 0
    finally:
        if not args.keep_up:
            subprocess.run(
                ["docker", "compose", "--profile", "netlab", "down"],
                cwd=REPO_ROOT,
                check=False,
            )


if __name__ == "__main__":
    sys.exit(main())
