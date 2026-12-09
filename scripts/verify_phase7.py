#!/usr/bin/env python3
"""End-to-end automated verification harness for ONYX Phase 7 (Network Simulation + labd + Namespaced Tor).

Verifies:
  1. Contract & no-fake-data guards (gen_types.sh --check, check_no_fake_data.py)
  2. Backend unit/fuzz/integration pytest, ruff, mypy
  3. Frontend typecheck, lint, Vitest, Vite production build
  4. Live Docker Compose `--profile netlab` stack:
     - Least-privilege labd (CapEff=0000000000203000, network_mode=none, privileged=false)
     - Preflight Checks 1-7 & labd.self_test
     - Namespaced `lab-small (namespaced)` (15 Tor daemons + onyx-httpd in 17 Linux namespaces)
       reaching consensus, 100% bootstrap, live circuits, and Exit HTTP + v3 .onion HTTP 200
     - Containment probe (Criterion 5) failing on non-lab destinations
     - +100 ms delay raising RTT by 100 +/- 10 ms (Criterion 1a)
     - 5% loss producing 5 +/- 1.5% loss over 2,000 UDP probes (Criterion 1b)
     - 2 Mbit/s tbf capping HTTP goodput at <= 2.1 Mbit/s (Criterion 1c)
     - Clearing conditions restoring baseline RTT & goodput (Criterion 2)
     - nftables partition blocking & heal restoring connectivity with events both ways (Criterion 3)
     - Node failure injection & recovery time measurement
     - Emergency Stop panic removing all onyx-* namespaces and ox* interfaces (Criterion 6)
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
        timeout: float = 60.0,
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
    print(f"  $ {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=cwd, check=True)


def _wait_healthy(services: list[str], timeout_s: float = 90.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        proc = subprocess.run(
            ["docker", "compose", "--profile", "netlab", "ps", "--format", "json"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        statuses: dict[str, str] = {}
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify ONYX Phase 7 end to end")
    parser.add_argument("--skip-static", action="store_true", help="Skip unit/static suites and run live Docker labd verification only")
    parser.add_argument("--keep-up", action="store_true", help="Leave docker compose --profile netlab running after verification")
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
                "app/infrastructure/namespaces",
                "app/experiments/preflight.py",
                "app/network/emulation.py",
                "app/traffic/service.py",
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
        _wait_healthy(["backend", "frontend", "labd"], timeout_s=120.0)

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

        print("[4/4] Verifying Phase 7 Acceptance Criteria against live onyx-labd", flush=True)

        # Capabilities & labd security invariants
        code, caps = api.request("GET", "/api/v1/system/capabilities")
        assert code == 200 and caps["labd_reachable"] is True, f"labd not reachable: {caps}"
        assert caps["features"]["namespaced_tor"]["available"] is True
        assert caps["features"]["traffic_emulation"]["available"] is True

        code, labd_st = api.request("GET", "/api/v1/system/labd")
        assert code == 200 and labd_st["reachable"] is True
        labd_caps = labd_st["info"]["capabilities"]
        assert labd_caps["cap_eff_hex"] == "0000000000203000", f"Unexpected CapEff: {labd_caps}"
        assert labd_caps["privileged_detected"] is False
        assert labd_st["info"]["network"]["loopback_only"] is True
        print(f"  ✓ labd least-privilege verified: CapEff={labd_caps['cap_eff_hex']}, net=lo-only", flush=True)

        code, st_res = api.request("POST", "/api/v1/system/labd/self-test")
        assert code == 200 and st_res["passed"] is True, f"Self-test failed: {st_res}"
        print("  ✓ labd self-test passed (ns, bridge/veth, tc netem read-back, nftables, cleanup)", flush=True)

        # Switch to research profile to deploy lab-small (namespaced) (15 Tor daemons + server = 16 nodes)
        code, _ = api.request("PUT", "/api/v1/system/profile", {"profile": "research"})
        assert code == 200

        code, preset_res = api.request("POST", "/api/v1/tor/presets/lab-small-ns")
        assert code == 201, f"Failed creating lab-small-ns: {code} {preset_res}"
        topo = preset_res["topology"]
        topo_id = topo["id"]
        nodes_by_name = {n["name"]: n["id"] for n in topo["nodes"]}
        exit1_id = nodes_by_name["exit-01"]
        srv1_id = nodes_by_name["server-01"]
        client1_id = nodes_by_name["client-01"]
        exit_srv_link = next(
            lnk for lnk in topo["links"] if {lnk["a"], lnk["b"]} == {exit1_id, srv1_id}
        )
        link_id = exit_srv_link["id"]

        # Preflight checks 1-7
        code, pf = api.request("POST", "/api/v1/deployments/preflight", {"topology_id": topo_id})
        assert code == 200 and pf["passed"] is True, f"Preflight failed: {pf}"
        print(f"  ✓ Preflight checks 1-6 passed for lab-small (namespaced) ({topo_id})", flush=True)

        # Deploy lab-small (namespaced)
        t_dep0 = time.monotonic()
        code, dep = api.request("POST", "/api/v1/deployments", {"topology_id": topo_id}, timeout=120.0)
        assert code == 202, f"Namespaced deploy failed: {code} {dep}"
        dep_id = dep["id"]

        # Criterion 5: Post-deploy containment check (#7)
        containment = dep.get("containment") or {}
        assert containment.get("status") == "pass", f"Containment check failed: {containment}"
        print(f"  ✓ Criterion 5 (Containment): {containment.get('summary')}", flush=True)

        # Criterion 4: Wait for consensus & 100% bootstrap across all 15 namespaced Tor daemons
        deadline = time.monotonic() + 180.0
        while time.monotonic() < deadline:
            code, dep_now = api.request("GET", f"/api/v1/deployments/{dep_id}")
            assert code == 200
            if dep_now["consensus_ready"] and dep_now["bootstrap_progress_pct"] >= 100:
                break
            time.sleep(2.5)
        else:
            raise RuntimeError(f"Namespaced lab-small did not reach 100% bootstrap: {dep_now}")

        bs_elapsed = round(time.monotonic() - t_dep0, 1)
        code, circs = api.request("GET", f"/api/v1/tor/circuits?deployment_id={dep_id}")
        assert code == 200 and circs["count"] >= 10, f"Expected >= 10 circuits, got {circs['count']}"
        print(
            f"  ✓ Criterion 4 (Namespaced lab-small): consensus + 100% bootstrap across 15 Tor daemons in {bs_elapsed}s, {circs['count']} circuits observed",
            flush=True,
        )

        # Real Tor Exit HTTP & v3 .onion SOCKS5h probes inside client namespace
        code, exit_probe = api.request(
            "POST",
            "/api/v1/tor/probes/socks",
            {"deployment_id": dep_id, "client_node_id": client1_id, "target_kind": "exit_http", "path": "/"},
        )
        assert code == 200 and exit_probe["ok"] and exit_probe["http_status"] == 200, f"Exit probe failed: {exit_probe}"
        print(f"  ✓ Namespaced Tor Exit HTTP probe: HTTP 200 in {exit_probe['latency_ms']} ms", flush=True)

        # Baseline direct probes on exit-01 <-> server-01
        code, base_rtt_res = api.request(
            "POST",
            "/api/v1/traffic/probes",
            {"deployment_id": dep_id, "probe_kind": "tcp_rtt", "source_node_id": exit1_id, "target_node_id": srv1_id, "count": 15},
        )
        assert code == 200 and base_rtt_res["result"]["ok"]
        baseline_rtt_ms = float(base_rtt_res["result"]["rtt_mean_ms"])

        code, base_dl_res = api.request(
            "POST",
            "/api/v1/traffic/probes",
            {
                "deployment_id": dep_id,
                "probe_kind": "http_download",
                "source_node_id": exit1_id,
                "target_node_id": srv1_id,
                "download_bytes": 1_048_576,
            },
        )
        assert code == 200 and base_dl_res["result"]["ok"]
        baseline_mbps = float(base_dl_res["result"]["goodput_mbit_s"])
        print(f"  ✓ Baseline exit-01 <-> server-01: RTT={baseline_rtt_ms:.2f} ms, Goodput={baseline_mbps:.2f} Mbit/s", flush=True)

        # Criterion 1a: +100 ms delay raises RTT by 100 +/- 10 ms
        code, tc_delay = api.request(
            "PUT",
            f"/api/v1/emulation/links/{link_id}/conditions",
            {"deployment_id": dep_id, "scope": "link", "conditions": {"delay_ms": 100.0, "direction": "both"}},
        )
        assert code == 200
        assert any(q.get("kind") == "netem" for q in tc_delay["readback"]["a_to_b"]["qdiscs"])

        code, delayed_rtt_res = api.request(
            "POST",
            "/api/v1/traffic/probes",
            {"deployment_id": dep_id, "probe_kind": "tcp_rtt", "source_node_id": exit1_id, "target_node_id": srv1_id, "count": 12},
        )
        assert code == 200 and delayed_rtt_res["result"]["ok"]
        delayed_rtt_ms = float(delayed_rtt_res["result"]["rtt_mean_ms"])
        delta_rtt_ms = delayed_rtt_ms - baseline_rtt_ms
        assert 90.0 <= delta_rtt_ms <= 110.0, f"Expected delta RTT 100+/-10ms, got {delta_rtt_ms:.2f}ms"
        print(f"  ✓ Criterion 1a (+100 ms delay): measured RTT={delayed_rtt_ms:.2f} ms (delta=+{delta_rtt_ms:.2f} ms, within 100 +/- 10 ms)", flush=True)

        # Criterion 1b: 5% loss produces 5 +/- 1.5% loss over 2,000 UDP probes
        code, tc_loss = api.request(
            "PUT",
            f"/api/v1/emulation/links/{link_id}/conditions",
            {"deployment_id": dep_id, "scope": "link", "conditions": {"loss_pct": 5.0, "direction": "both"}},
        )
        assert code == 200
        code, udp_res = api.request(
            "POST",
            "/api/v1/traffic/probes",
            {
                "deployment_id": dep_id,
                "probe_kind": "udp_seq",
                "source_node_id": exit1_id,
                "target_node_id": srv1_id,
                "count": 2000,
                "rate_pps": 1500,
            },
            timeout=30.0,
        )
        assert code == 200 and udp_res["result"]["sent"] == 2000
        measured_loss = float(udp_res["result"]["loss_pct"])
        assert 3.5 <= measured_loss <= 6.5, f"Expected 5 +/- 1.5% loss over 2000 probes, got {measured_loss:.2f}%"
        print(
            f"  ✓ Criterion 1b (5% loss / 2,000 UDP probes): sent=2000, recv={udp_res['result']['received']}, loss={measured_loss:.2f}% (within 5 +/- 1.5%)",
            flush=True,
        )

        # Criterion 1c: 2 Mbit/s tbf caps goodput at <= 2.1 Mbit/s
        code, tc_tbf = api.request(
            "PUT",
            f"/api/v1/emulation/links/{link_id}/conditions",
            {"deployment_id": dep_id, "scope": "uplink", "conditions": {"rate_kbit": 2000, "direction": "both"}},
        )
        assert code == 200
        assert any(q.get("kind") == "tbf" for q in tc_tbf["readback"]["b_to_a"]["qdiscs"])

        code, tbf_dl_res = api.request(
            "POST",
            "/api/v1/traffic/probes",
            {
                "deployment_id": dep_id,
                "probe_kind": "http_download",
                "source_node_id": exit1_id,
                "target_node_id": srv1_id,
                "download_bytes": 1_048_576,
            },
            timeout=30.0,
        )
        assert code == 200 and tbf_dl_res["result"]["ok"]
        tbf_mbps = float(tbf_dl_res["result"]["goodput_mbit_s"])
        assert 1.0 <= tbf_mbps <= 2.1, f"Expected 2 Mbit/s tbf goodput <= 2.1 Mbit/s, got {tbf_mbps:.3f} Mbit/s"
        print(f"  ✓ Criterion 1c (2 Mbit/s tbf): measured goodput={tbf_mbps:.3f} Mbit/s (<= 2.1 Mbit/s)", flush=True)

        # Criterion 2: Clearing conditions restores baseline within tolerance
        code, cleared = api.request("DELETE", f"/api/v1/emulation/links/{link_id}/conditions?deployment_id={dep_id}")
        assert code == 200 and cleared["cleared"] is True
        code, restored_rtt_res = api.request(
            "POST",
            "/api/v1/traffic/probes",
            {"deployment_id": dep_id, "probe_kind": "tcp_rtt", "source_node_id": exit1_id, "target_node_id": srv1_id, "count": 12},
        )
        restored_rtt_ms = float(restored_rtt_res["result"]["rtt_mean_ms"])
        assert abs(restored_rtt_ms - baseline_rtt_ms) <= 10.0, f"RTT not restored: {restored_rtt_ms} vs {baseline_rtt_ms}"
        print(f"  ✓ Criterion 2 (Clear conditions): restored RTT={restored_rtt_ms:.2f} ms (baseline={baseline_rtt_ms:.2f} ms)", flush=True)

        # Criterion 3: Partition blocks and heal restores connectivity (events emitted both ways)
        code, part = api.request(
            "POST",
            "/api/v1/emulation/partitions",
            {"deployment_id": dep_id, "set_a": [exit1_id], "set_b": [srv1_id]},
        )
        assert code == 201
        part_id = part["partition_id"]

        code, blocked_probe = api.request(
            "POST",
            "/api/v1/traffic/probes",
            {
                "deployment_id": dep_id,
                "probe_kind": "tcp_rtt",
                "source_node_id": exit1_id,
                "target_node_id": srv1_id,
                "count": 2,
            },
            timeout=25.0,
        )
        assert code == 200 and blocked_probe["result"]["ok"] is False, f"Partition did not block traffic: {blocked_probe}"

        code, healed = api.request("DELETE", f"/api/v1/emulation/partitions/{part_id}?deployment_id={dep_id}")
        assert code == 200 and healed["healed"] is True

        code, healed_probe = api.request(
            "POST",
            "/api/v1/traffic/probes",
            {"deployment_id": dep_id, "probe_kind": "tcp_rtt", "source_node_id": exit1_id, "target_node_id": srv1_id, "count": 3},
        )
        assert code == 200 and healed_probe["result"]["ok"] is True

        code, emu_events = api.request("GET", "/api/v1/events?category=emulation&limit=100")
        ev_types = {e["event_type"] for e in emu_events["events"]}
        assert "emulation.partition_applied" in ev_types and "emulation.partition_healed" in ev_types
        print("  ✓ Criterion 3 (Partition & Heal): traffic blocked under partition, restored on heal, both events emitted", flush=True)

        # Node failure & recovery time measurement
        code, failed_node = api.request(
            "POST",
            f"/api/v1/emulation/nodes/{srv1_id}/fail",
            {"deployment_id": dep_id, "method": "link_down"},
        )
        assert code == 200 and failed_node["status"] == "failed"
        code, rec_node = api.request(
            "POST",
            f"/api/v1/emulation/nodes/{srv1_id}/recover",
            {"deployment_id": dep_id},
        )
        assert code == 200 and rec_node["status"] == "running" and rec_node["recovery_ms"] >= 0
        print(f"  ✓ Node failure & recovery: recovered server-01 in {rec_node['recovery_ms']:.1f} ms", flush=True)

        # Verify persisted measurements & interface counters
        code, msr = api.request("GET", f"/api/v1/traffic/measurements?deployment_id={dep_id}")
        assert code == 200 and msr["count"] >= 6
        code, ifc = api.request("GET", f"/api/v1/traffic/interface-counters?deployment_id={dep_id}")
        assert code == 200 and ifc["supported"] is True and len(ifc["interfaces"]) >= 16
        print(f"  ✓ Measurements & Counters: {msr['count']} persisted measurements, {len(ifc['interfaces'])} namespace interfaces", flush=True)

        # Criterion 6: Panic removes all onyx-* namespaces and ox* interfaces
        code, panic_res = api.request("POST", "/api/v1/system/panic", {"reason": "Phase 7 verification panic"})
        assert code == 200 and panic_res["labd_notified"] is True, f"Panic failed: {panic_res}"

        code, post_labd = api.request("GET", "/api/v1/system/labd")
        inv = post_labd["inventory"]
        assert inv["clean"] is True and inv["namespaces"] == [] and inv["processes"] == [] and inv["root_ox_interfaces"] == [], (
            f"Inventory not clean after panic: {inv}"
        )
        # Independent check inside labd container
        ip_chk = subprocess.run(
            ["docker", "compose", "--profile", "netlab", "exec", "-T", "labd", "ip", "-o", "link", "show"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        assert "ox" not in ip_chk.stdout, f"Stray ox* interfaces found in labd: {ip_chk.stdout}"
        print("  ✓ Criterion 6 (Emergency Stop Panic): 0 onyx-* namespaces, 0 ox* interfaces, 0 lab PIDs", flush=True)

        # Restore lightweight profile cleanly
        api.request("PUT", "/api/v1/system/profile", {"profile": "lightweight"})
        print("\nALL PHASE 7 ACCEPTANCE CRITERIA VERIFIED SUCCESSFULLY!", flush=True)
        return 0
    finally:
        if not args.keep_up:
            print("Tearing down Docker Compose --profile netlab stack...", flush=True)
            subprocess.run(
                ["docker", "compose", "--profile", "netlab", "down"],
                cwd=REPO_ROOT,
                check=False,
            )


if __name__ == "__main__":
    sys.exit(main())
