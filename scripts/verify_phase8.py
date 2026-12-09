#!/usr/bin/env python3
"""End-to-end automated verification harness for ONYX Phase 8 (Packet Intelligence).

Verifies:
  1. Contract & no-fake-data guards (gen_types.sh --check, check_no_fake_data.py)
  2. Full backend pytest suite (Phases 1-8), ruff, mypy
  3. Frontend typecheck, lint, Vitest, Vite production build
  4. Live Docker Compose `--profile netlab` stack:
     - Least-privilege labd (CapEff=0000000000203000, network_mode=none, privileged=false)
     - BPF filter validation (`cap.validate_filter` valid + invalid rejection)
     - Namespaced `lab-min-ns` bootstrap + live Tor client download capture (`client_uplink`):
       * Criterion 1: Capture contains TLS traffic to the guard's ORPort only (no plaintext server traffic)
       * Criterion 2: Captured wire bytes (`sum(frame.len)`) agree with kernel interface counters within 2%
       * Criterion 3: Exported PCAP (`editcap -F pcap`) opens in TShark with identical packet count
       * Criterion 4: Imported PCAP is analysed with `source=imported`, no run/deployment association
       * Criterion 5: Size histograms strictly separate `frame.len`, `ip.len`, `tcp.len`, `tls.record.length`
       * PCAPNG SHB comment metadata, Parquet cache pagination, TShark `-Y` filter, timeline overlay
     - Emergency Stop panic halts active captures and leaves zero namespaces/interfaces/PIDs/captures
"""

from __future__ import annotations

import argparse
import hashlib
import http.cookiejar
import json
import shutil
import subprocess
import sys
import tempfile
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
        timeout: float = 90.0,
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

    def download_bytes(self, path: str, *, timeout: float = 60.0) -> tuple[int, bytes, dict[str, str]]:
        url = f"{self.base_url}{path}"
        headers = {
            "Origin": self.base_url,
            "Host": "127.0.0.1:8080",
        }
        req = urllib.request.Request(url, headers=headers, method="GET")
        with self.opener.open(req, timeout=timeout) as resp:  # noqa: S310
            return resp.status, resp.read(), {k.lower(): v for k, v in resp.headers.items()}

    def upload_file(
        self,
        path: str,
        filename: str,
        content: bytes,
        *,
        timeout: float = 90.0,
    ) -> tuple[int, dict[str, Any]]:
        boundary = "----ONYXPhase8VerifyBoundary7f9a"
        parts = [
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode(),
            b"Content-Type: application/vnd.tcpdump.pcap\r\n\r\n",
            content,
            f"\r\n--{boundary}--\r\n".encode(),
        ]
        payload = b"".join(parts)
        headers = {
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Accept": "application/json",
            "Origin": self.base_url,
            "Host": "127.0.0.1:8080",
        }
        if self.csrf:
            headers["X-ONYX-CSRF"] = self.csrf
        req = urllib.request.Request(f"{self.base_url}{path}", data=payload, headers=headers, method="POST")
        try:
            with self.opener.open(req, timeout=timeout) as resp:  # noqa: S310
                return resp.status, json.loads(resp.read().decode("utf-8"))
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


def _wait_healthy(services: list[str], timeout_s: float = 120.0) -> None:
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
    parser = argparse.ArgumentParser(description="Verify ONYX Phase 8 end to end")
    parser.add_argument("--skip-static", action="store_true", help="Skip unit/static suites")
    parser.add_argument("--keep-up", action="store_true", help="Leave Docker stack running after verification")
    parser.add_argument(
        "--save-fixture",
        action="store_true",
        help="Save real Tor client uplink PCAPNG fixture + SHA-256 into backend/app/tests/fixtures/",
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
                "app/infrastructure/capabilities.py",
                "app/capture",
                "app/api/routes/captures.py",
                "app/database/repositories/captures.py",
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

        print("[4/4] Running Phase 8 Live Packet Intelligence Acceptance Criteria", flush=True)

        # Clean slate first
        api.request("POST", "/api/v1/system/panic", {"reason": "phase8 verify pre-clean"})

        # Check labd least-privilege & capabilities
        code, labd_res = api.request("GET", "/api/v1/system/labd")
        assert code == 200 and labd_res.get("reachable"), f"labd unreachable: {labd_res}"
        caps = (labd_res.get("info") or {}).get("capabilities") or {}
        assert caps.get("cap_eff_hex") == "0000000000203000", f"Unexpected CapEff: {caps}"
        assert caps.get("privileged_detected") is False
        print(f"  PASS labd least-privilege: CapEff={caps.get('cap_eff_hex')}", flush=True)

        code, cap_report = api.request("GET", "/api/v1/system/capabilities")
        assert code == 200
        assert cap_report["features"]["live_capture"]["available"] is True
        assert cap_report["features"]["offline_pcap_analysis"]["available"] is True
        assert cap_report["tools"]["editcap"]["found"] is True
        print("  PASS capabilities: live_capture=true, offline_pcap_analysis=true, editcap=found", flush=True)

        # BPF validation check (valid + invalid)
        code, bpf_ok = api.request("POST", "/api/v1/captures/validate-filter", {"bpf_filter": "tcp and port 7001"})
        assert code == 200 and bpf_ok.get("valid") is True
        code, _ = api.request("POST", "/api/v1/captures/validate-filter", {"bpf_filter": "invalid bpf syntax %%%"})
        assert code in (422, 500), f"Expected invalid BPF rejection, got {code}"
        print(f"  PASS BPF validation: valid ({bpf_ok.get('instructions')} insns), invalid rejected", flush=True)

        # Deploy lab-min-ns (10 Tor daemons + lab server in 12 namespaces)
        code, topo = api.request("POST", "/api/v1/tor/presets/lab-min-ns")
        assert code in (200, 201), f"Preset creation failed: {code} {topo}"
        topo_id = topo["topology"]["id"]

        code, dep = api.request("POST", "/api/v1/deployments", {"topology_id": topo_id})
        assert code == 202, f"Deploy failed: {code} {dep}"
        dep_id = dep["id"]
        dep_ready = _wait_for_bootstrap(api, dep_id, timeout_s=120.0)
        nodes = dep_ready["nodes"]
        client_node = next(n for n in nodes if n["kind"] == "tor_client")
        server_node = next(n for n in nodes if n["kind"] == "server")
        client_ip = client_node["addresses"][0].split("/")[0]
        server_ip = server_node["addresses"][0].split("/")[0]
        print(
            f"  PASS lab-min-ns ready: dep={dep_id}, client={client_node['node_name']} ({client_ip}), "
            f"server={server_node['node_name']} ({server_ip}), circuits={dep_ready['active_circuit_count']}",
            flush=True,
        )

        # Warmup Tor SOCKS probe so client establishes its guard channel and caches consensus/descriptors
        code, warm = api.request(
            "POST",
            "/api/v1/tor/probes/socks",
            {
                "deployment_id": dep_id,
                "client_node_id": client_node["node_id"],
                "target_node_id": server_node["node_id"],
                "path": "/",
            },
        )
        assert code == 200 and warm.get("ok") is True, f"Warmup Tor SOCKS probe failed: {code} {warm}"
        time.sleep(0.5)

        # Start unfiltered client_uplink capture (full snaplen for complete TLS record dissection)
        code, cap_started = api.request(
            "POST",
            "/api/v1/captures",
            {
                "deployment_id": dep_id,
                "node_id": client_node["node_id"],
                "vantage": "client_uplink",
                "bpf_filter": "",
                "snaplen": 65535,
                "max_seconds": 120,
            },
        )
        assert code == 201, f"Start capture failed: {code} {cap_started}"
        cap_id = cap_started["id"]
        print(f"  PASS capture started: {cap_id} ({cap_started['format']} on {cap_started['netns']}:{cap_started['interface']})", flush=True)

        # Execute multiple Tor HTTP downloads through client -> guard -> middle -> exit -> server
        for i in range(3):
            code, probe = api.request(
                "POST",
                "/api/v1/traffic/probes",
                {
                    "deployment_id": dep_id,
                    "probe_kind": "tor_ttfb",
                    "source_node_id": client_node["node_id"],
                    "target_node_id": server_node["node_id"],
                    "http_path": "/payload?bytes=65536",
                    "count": 1,
                },
            )
            assert code == 200 and (probe.get("result") or {}).get("ok"), (
                f"Tor download probe #{i+1} failed: {code} {probe}"
            )
        time.sleep(0.3)

        # Stop capture and trigger unprivileged TShark + Parquet analysis
        code, cap_done = api.request("POST", f"/api/v1/captures/{cap_id}/stop")
        assert code == 200, f"Stop capture failed: {code} {cap_done}"
        assert cap_done["status"] == "completed", f"Unexpected capture status: {cap_done}"
        assert cap_done["packets"] > 0 and cap_done["wire_bytes"] > 0
        assert cap_done["parquet_cached"] is True

        code, summary = api.request("GET", f"/api/v1/captures/{cap_id}/summary")
        assert code == 200
        code, flows_res = api.request("GET", f"/api/v1/captures/{cap_id}/flows")
        assert code == 200

        # Criterion 1: client_uplink during Tor download contains TLS traffic to guard's ORPort only
        tcp_flows = [f for f in flows_res["flows"] if f["protocol"] == "TCP"]
        assert len(tcp_flows) > 0, "Expected TCP flows on client_uplink"
        orport_flows = [
            f for f in tcp_flows if (f.get("tor_channel") or {}).get("port_role") == "ORPort"
        ]
        assert len(orport_flows) > 0, f"No ORPort flows matched: {tcp_flows}"
        assert any(f["tls_record_count"] > 0 for f in orport_flows), f"No TLS records on ORPort flow: {orport_flows}"
        # Ensure client NEVER communicated directly with server_ip on client_uplink
        assert not any(
            f["src_ip"] == server_ip or f["dst_ip"] == server_ip for f in flows_res["flows"]
        ), f"Direct non-Tor traffic to server {server_ip} leaked on client_uplink!"
        # Ensure all TCP flows on client_uplink go to Tor ORPort(s) only (single guard ORPort)
        non_orport_tcp = [
            f for f in tcp_flows if (f.get("tor_channel") or {}).get("port_role") != "ORPort"
        ]
        orport_nodes = sorted({(f["tor_channel"]["node_name"], f["tor_channel"]["port"]) for f in orport_flows})
        assert len(non_orport_tcp) == 0, f"Unexpected non-ORPort TCP flow on client_uplink: {non_orport_tcp}"
        print(
            f"  PASS Criterion 1 (Guard ORPort TLS only): {len(orport_flows)} TCP flow(s) exclusively to "
            f"ORPort {orport_nodes}, TLS records={summary['size_histograms']['tls.record.length']['count']}, "
            f"0 direct server flows",
            flush=True,
        )

        # Criterion 2: Byte totals agree with interface counters within 2%
        cmp_res = summary["counter_comparison"]
        assert cmp_res is not None
        assert cmp_res["within_2pct"] is True, (
            f"Byte counter agreement exceeded 2%: captured={cmp_res['captured_wire_bytes']}, "
            f"iface_delta={cmp_res['iface_total_bytes_delta']}, diff={cmp_res['pct_diff']}%"
        )
        print(
            f"  PASS Criterion 2 (Byte agreement <= 2%): captured={cmp_res['captured_wire_bytes']} B vs "
            f"iface_delta={cmp_res['iface_total_bytes_delta']} B (diff={cmp_res['pct_diff']}%)",
            flush=True,
        )

        # Criterion 5: Size histograms separate frame.len, ip.len, tcp.len, tls.record.length
        hists = summary["size_histograms"]
        for layer in ("frame.len", "ip.len", "tcp.len", "tls.record.length"):
            assert layer in hists and hists[layer]["count"] > 0, f"Missing or empty histogram layer '{layer}'"
        assert hists["frame.len"]["total_bytes"] > hists["ip.len"]["total_bytes"] > hists["tcp.len"]["total_bytes"]
        assert summary["cell_count_estimate"]["mode"] == "inferred"
        assert summary["cell_count_estimate"]["estimated_cells"] > 0
        assert len(summary["pcapng_comments"]) >= 1 and cap_id in summary["pcapng_comments"][0]
        print(
            f"  PASS Criterion 5 (Separated histograms & metadata): "
            f"frame={hists['frame.len']['total_bytes']}B, ip={hists['ip.len']['total_bytes']}B, "
            f"tcp={hists['tcp.len']['total_bytes']}B, tls_recs={hists['tls.record.length']['count']} "
            f"(est_cells={summary['cell_count_estimate']['estimated_cells']})",
            flush=True,
        )

        # Parquet cache pagination + TShark -Y display filter + Timeline overlay
        code, pkts_pq = api.request("GET", f"/api/v1/captures/{cap_id}/packets?offset=0&limit=25")
        assert code == 200 and pkts_pq["source"] == "parquet_cache" and pkts_pq["total"] == summary["packet_count"]
        code, pkts_tls = api.request("GET", f"/api/v1/captures/{cap_id}/packets?filter=tls&limit=25")
        assert code == 200 and pkts_tls["source"] == "tshark_filter" and pkts_tls["total"] > 0
        code, tl = api.request("GET", f"/api/v1/captures/{cap_id}/timeline")
        assert code == 200 and tl["host_clock_synchronized"] is True and len(tl["volume_bins"]) >= 1
        print(
            f"  PASS Parquet/TShark/Timeline: parquet_total={pkts_pq['total']}, tls_filtered={pkts_tls['total']}, "
            f"timeline_bins={len(tl['volume_bins'])}, overlay_events={len(tl['overlay_events'])}",
            flush=True,
        )

        # Criterion 3: Exported PCAP opens in TShark with identical packet count
        tshark_bin = shutil.which("tshark")
        assert tshark_bin is not None
        dl_code, pcap_bytes, dl_hdrs = api.download_bytes(f"/api/v1/captures/{cap_id}/download?format=pcap")
        assert dl_code == 200 and len(pcap_bytes) > 24
        assert "x-onyx-artifact-sha256" in dl_hdrs
        with tempfile.TemporaryDirectory() as td:
            exported_pcap = Path(td) / "exported.pcap"
            exported_pcap.write_bytes(pcap_bytes)
            out = subprocess.check_output(
                [tshark_bin, "-n", "-r", str(exported_pcap), "-T", "fields", "-e", "frame.number"],
                text=True,
            )
            exported_count = len([ln for ln in out.splitlines() if ln.strip()])
            assert exported_count == summary["packet_count"], (
                f"Exported PCAP packet count mismatch: {exported_count} != {summary['packet_count']}"
            )
        print(
            f"  PASS Criterion 3 (PCAP export parity): exported={exported_count} == original={summary['packet_count']} "
            f"(sha256={dl_hdrs['x-onyx-artifact-sha256'][:12]}...)",
            flush=True,
        )

        if args.save_fixture:
            dl_ng_code, pcapng_bytes, _ = api.download_bytes(f"/api/v1/captures/{cap_id}/download?format=pcapng")
            assert dl_ng_code == 200
            fix_dir = REPO_ROOT / "backend" / "app" / "tests" / "fixtures"
            fix_dir.mkdir(parents=True, exist_ok=True)
            fix_file = fix_dir / "real_tor_client_uplink.pcapng"
            fix_file.write_bytes(pcapng_bytes)
            fix_sha = hashlib.sha256(pcapng_bytes).hexdigest()
            (fix_dir / "real_tor_client_uplink.pcapng.sha256").write_text(
                f"{fix_sha}  real_tor_client_uplink.pcapng\n", encoding="utf-8"
            )
            print(f"  SAVED real Tor capture fixture ({len(pcapng_bytes)} B, sha256={fix_sha})", flush=True)

        # Criterion 4: Imported PCAP analysed without association to a run
        imp_code, imp_cap = api.upload_file("/api/v1/captures/import", "phase8_exported.pcap", pcap_bytes)
        assert imp_code == 201, f"Import failed: {imp_code} {imp_cap}"
        imp_id = imp_cap["id"]
        assert imp_cap["source"] == "imported"
        assert imp_cap["deployment_id"] is None
        assert imp_cap["run_id"] is None
        assert imp_cap["packets"] == summary["packet_count"]
        assert imp_cap["parquet_cached"] is True
        code, imp_sum = api.request("GET", f"/api/v1/captures/{imp_id}/summary")
        assert code == 200
        assert set(imp_sum["size_histograms"].keys()) == {"frame.len", "ip.len", "tcp.len", "tls.record.length"}
        print(
            f"  PASS Criterion 4 (Standalone import): id={imp_id}, source=imported, run_id=None, "
            f"packets={imp_cap['packets']} (4 histograms verified)",
            flush=True,
        )

        # Verify panic stops active capture + tears down all namespaces/interfaces/PIDs
        code, cap2 = api.request(
            "POST",
            "/api/v1/captures",
            {"deployment_id": dep_id, "node_id": client_node["node_id"], "vantage": "client_uplink"},
        )
        assert code == 201
        code, panic_res = api.request("POST", "/api/v1/system/panic", {"reason": "phase8 verify panic"})
        assert code == 200
        code, labd_after = api.request("GET", "/api/v1/system/labd")
        inv = labd_after.get("inventory") or {}
        assert inv.get("clean") is True, f"Inventory not clean after panic: {inv}"
        assert len(inv.get("captures") or []) == 0
        print(
            f"  PASS Panic teardown: ns={len(inv['namespaces'])}, procs={len(inv['processes'])}, "
            f"captures={len(inv['captures'])}, ox_ifaces={len(inv['root_ox_interfaces'])}",
            flush=True,
        )

        print("\nALL PHASE 8 ACCEPTANCE CRITERIA PASSED!", flush=True)
        return 0
    finally:
        if not args.keep_up:
            subprocess.run(
                ["docker", "compose", "--profile", "netlab", "down"],
                cwd=REPO_ROOT,
                check=False,
            )


if __name__ == "__main__":
    raise SystemExit(main())
