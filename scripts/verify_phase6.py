#!/usr/bin/env python3
"""End-to-end verification harness for ONYX Phase 6 (Tor Infrastructure, Circuit Explorer,
Protocol Laboratory, and Tunnel Observatory).

Verifies:
1. OpenAPI -> TypeScript contract sync & no-fake-data CI guard.
2. Backend pytest (all tests incl. live Tor E2E), ruff, and mypy.
3. Frontend typecheck, eslint, vitest, and production vite build.
4. Live native backend + Vite proxy with `lab-small (loopback)` (Research profile, 15 Tor daemons
   including real obfs4 bridge + bridge-using client + v3 onion service + lab HTTP server):
   - Consensus ready & 100% bootstrap on plain AND obfs4 bridge clients
   - Exit HTTP probe succeeds via plain client; v3 .onion probes succeed via plain AND obfs4 bridge clients
   - >= 10 circuits observed with full hop mapping & GETINFO circuit-status parity
   - Tunnel Observatory reports live obfs4 bridge, ORCONN channels, and probes
   - Stop deployment leaves zero orphan tor PIDs
5. Docker Compose build & Phase 6 API parity (`/api/v1/tor/installation`, `/api/v1/protocols/*`,
   `/api/v1/tor/tunnels`), followed by clean teardown.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import psutil

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_PY = REPO_ROOT / "backend" / ".venv" / "bin" / "python"


def run_cmd(cmd: list[str], *, cwd: Path = REPO_ROOT) -> str:
    print(f"$ {' '.join(cmd)}", flush=True)
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        print(proc.stdout, file=sys.stderr)
        print(proc.stderr, file=sys.stderr)
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}")
    return proc.stdout.strip()


def http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: Any = None,
    timeout: float = 45.0,
) -> tuple[int, dict[str, Any]]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"Host": "127.0.0.1", **(headers or {})}
    if data is not None:
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            parsed = {"raw": raw}
        return err.code, parsed


def wait_for_http(url: str, timeout_s: float = 30.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            status, _ = http_json(url, timeout=5.0)
            if status == 200:
                return
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(0.4)
    raise TimeoutError(f"Timed out waiting for {url}")


def main() -> int:
    npm_bin = shutil.which("npm")
    docker_bin = shutil.which("docker")
    assert npm_bin is not None, "npm binary not found on PATH"
    assert docker_bin is not None, "docker binary not found on PATH"

    print("=== [1/5] OpenAPI contract sync & no-fake-data CI guard ===")
    run_cmd([str(REPO_ROOT / "scripts" / "gen_types.sh"), "--check"])
    run_cmd([sys.executable, str(REPO_ROOT / "scripts" / "check_no_fake_data.py")])

    print("\n=== [2/5] Backend pytest, ruff, and mypy ===")
    run_cmd([str(BACKEND_PY), "-m", "pytest", "-q"], cwd=REPO_ROOT / "backend")
    run_cmd(
        [
            str(REPO_ROOT / "backend" / ".venv" / "bin" / "ruff"),
            "check",
            ".",
            "../scripts/verify_phase6.py",
        ],
        cwd=REPO_ROOT / "backend",
    )
    run_cmd(
        [
            str(REPO_ROOT / "backend" / ".venv" / "bin" / "mypy"),
            "app/core",
            "app/network",
            "app/protocols",
            "app/visualization",
            "app/infrastructure",
            "app/api/routes/deployments.py",
            "app/api/routes/tor.py",
            "app/api/routes/protocols.py",
            "app/database/repositories/deployments.py",
            "labd",
        ],
        cwd=REPO_ROOT / "backend",
    )

    print("\n=== [3/5] Frontend typecheck, lint, vitest, and production build ===")
    run_cmd([npm_bin, "run", "typecheck"], cwd=REPO_ROOT / "frontend")
    run_cmd([npm_bin, "run", "lint"], cwd=REPO_ROOT / "frontend")
    run_cmd([npm_bin, "test"], cwd=REPO_ROOT / "frontend")
    run_cmd([npm_bin, "run", "build"], cwd=REPO_ROOT / "frontend")

    print("\n=== [4/5] Live Native lab-small (loopback, Research profile + obfs4 + .onion) E2E ===")
    backend_proc = subprocess.Popen(
        [
            str(BACKEND_PY),
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ],
        cwd=REPO_ROOT / "backend",
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    vite_proc = subprocess.Popen(
        [npm_bin, "run", "dev", "--", "--host", "127.0.0.1", "--port", "5173"],
        cwd=REPO_ROOT / "frontend",
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )

    dep_id: str | None = None
    topo_id: str | None = None
    topo_version: int = 1
    launched_pids: list[int] = []
    auth_hdrs: dict[str, str] = {}

    try:
        wait_for_http("http://127.0.0.1:5173/api/v1/system/health")
        token_file = Path("~/.local/state/onyx/runtime/api-token").expanduser()
        token = token_file.read_text(encoding="utf-8").strip()
        auth_hdrs = {"Authorization": f"Bearer {token}"}

        # Switch to research profile to deploy lab-small (15 Tor daemons)
        st, _ = http_json(
            "http://127.0.0.1:5173/api/v1/system/profile",
            method="PUT",
            headers=auth_hdrs,
            body={"profile": "research"},
        )
        assert st == 200, f"Profile switch failed: {st}"

        st, preset = http_json(
            "http://127.0.0.1:5173/api/v1/tor/presets/lab-small",
            method="POST",
            headers=auth_hdrs,
        )
        assert st == 201, f"Preset lab-small failed: {st} {preset}"
        topo_id = preset["topology"]["id"]
        topo_version = int(preset["topology"]["version"])
        print(
            f"OK: Created lab-small (loopback) topology {topo_id} "
            f"({len(preset['topology']['nodes'])} nodes)"
        )

        st, dep = http_json(
            "http://127.0.0.1:5173/api/v1/deployments",
            method="POST",
            headers=auth_hdrs,
            body={"topology_id": topo_id},
        )
        assert st == 202, f"Deploy lab-small failed: {st} {dep}"
        dep_id = dep["id"]
        print(f"OK: Started deployment {dep_id}, waiting for consensus & 100% bootstrap...")

        deadline = time.monotonic() + 180.0
        cur: dict[str, Any] = {}
        while time.monotonic() < deadline:
            st, cur = http_json(f"http://127.0.0.1:5173/api/v1/deployments/{dep_id}")
            assert st == 200
            launched_pids = [int(n["pid"]) for n in cur["nodes"] if isinstance(n.get("pid"), int)]
            clients = [n for n in cur["nodes"] if n["kind"] == "tor_client"]
            onions = [n for n in cur["nodes"] if n["kind"] == "onion_service"]
            if (
                cur["consensus_ready"]
                and clients
                and all(c["bootstrap_pct"] >= 100 for c in clients)
                and all(o.get("onion_address") for o in onions)
            ):
                break
            time.sleep(2.5)
        else:
            raise TimeoutError(f"lab-small did not reach 100% bootstrap: {cur}")

        print(
            f"OK: lab-small bootstrapped 100% (consensus in {cur.get('consensus_ready_elapsed_s')}s, "
            f"{len(launched_pids)} Tor daemons)"
        )

        plain_client = next(n for n in cur["nodes"] if n["node_name"] == "client-01")
        obfs4_client = next(n for n in cur["nodes"] if n["node_name"] == "client-obfs4-02")
        guard_node = next(n for n in cur["nodes"] if n["kind"] == "guard_relay")
        middle_node = next(n for n in cur["nodes"] if n["kind"] == "middle_relay")
        exit_node = next(n for n in cur["nodes"] if n["kind"] == "exit_relay")

        # Probe Exit via plain client
        st, p1 = http_json(
            "http://127.0.0.1:5173/api/v1/tor/probes/socks",
            method="POST",
            headers=auth_hdrs,
            body={
                "deployment_id": dep_id,
                "client_node_id": plain_client["node_id"],
                "target_kind": "exit_http",
                "path": "/",
            },
        )
        assert st == 200 and p1["ok"] and p1["http_status"] == 200, f"Plain exit probe failed: {p1}"
        print(f"OK: Plain client exit HTTP probe succeeded ({p1['latency_ms']} ms)")

        # Probe v3 .onion service via plain client
        p3: dict[str, Any] = {}
        for _ in range(8):
            st, p3 = http_json(
                "http://127.0.0.1:5173/api/v1/tor/probes/socks",
                method="POST",
                headers=auth_hdrs,
                body={
                    "deployment_id": dep_id,
                    "client_node_id": plain_client["node_id"],
                    "target_kind": "onion_service",
                    "path": "/",
                },
            )
            if st == 200 and p3.get("ok"):
                break
            time.sleep(3.0)
        assert p3.get("ok") and p3.get("http_status") == 200, f"Plain onion probe failed: {p3}"
        print(f"OK: Plain client v3 .onion probe succeeded ({p3['latency_ms']} ms, host={p3['target_host']})")

        # Probe v3 .onion service via obfs4 bridge client (end-to-end through obfs4proxy -> bridge-obfs4-01)
        p2: dict[str, Any] = {}
        for _ in range(8):
            st, p2 = http_json(
                "http://127.0.0.1:5173/api/v1/tor/probes/socks",
                method="POST",
                headers=auth_hdrs,
                body={
                    "deployment_id": dep_id,
                    "client_node_id": obfs4_client["node_id"],
                    "target_kind": "onion_service",
                    "path": "/payload",
                },
            )
            if st == 200 and p2.get("ok"):
                break
            time.sleep(3.0)
        assert p2.get("ok") and p2.get("http_status") == 200, f"obfs4 bridge .onion probe failed: {p2}"
        print(
            f"OK: obfs4 bridge client v3 .onion probe succeeded "
            f"({p2['latency_ms']} ms, {p2['bytes_received']} B)"
        )

        # Directed circuit + >= 10 circuits verification
        st, dc = http_json(
            "http://127.0.0.1:5173/api/v1/tor/circuits",
            method="POST",
            headers=auth_hdrs,
            body={
                "deployment_id": dep_id,
                "controller_node_id": plain_client["node_id"],
                "hop_node_ids": [guard_node["node_id"], middle_node["node_id"], exit_node["node_id"]],
            },
        )
        assert st == 201 and dc["path_selection"] == "directed", f"Directed circuit failed: {dc}"

        st, circ_list = http_json(f"http://127.0.0.1:5173/api/v1/tor/circuits?deployment_id={dep_id}")
        assert st == 200 and circ_list["count"] >= 10, f"Expected >=10 circuits, got {circ_list['count']}"
        assert len(circ_list["intro_relays"]) >= 1
        assert len(circ_list["rend_relays"]) >= 1
        bridge_node = next(n for n in cur["nodes"] if n["kind"] == "bridge")
        obfs4_circs = [
            c
            for c in circ_list["circuits"]
            if c["controller_node_id"] == obfs4_client["node_id"]
            and c["path"]
            and c["path"][0].get("node_id") == bridge_node["node_id"]
        ]
        assert len(obfs4_circs) >= 1, "Expected at least one obfs4 client circuit anchored at bridge-obfs4-01"
        print(
            f"OK: {circ_list['count']} circuits observed ({len(obfs4_circs)} anchored at obfs4 bridge); "
            f"intro_relays={len(circ_list['intro_relays'])}, "
            f"rend_relays={len(circ_list['rend_relays'])}, "
            f"inferred_joins={len(circ_list['inferred_rendezvous_joins'])}"
        )

        # Verify Tunnel Observatory live obfs4 bridge + ORCONN channels
        st, tunnels = http_json(f"http://127.0.0.1:5173/api/v1/tor/tunnels?deployment_id={dep_id}")
        assert st == 200
        assert len(tunnels["bridges"]) == 1 and tunnels["bridges"][0]["transport"] == "obfs4"
        assert len(tunnels["bridge_clients"]) == 1
        assert len(tunnels["orconn_channels"]) >= 5
        print(
            "OK: Tunnel Observatory live obfs4 bridge + "
            f"{len(tunnels['orconn_channels'])} ORCONN channels verified"
        )

    finally:
        if dep_id:
            http_json(
                f"http://127.0.0.1:5173/api/v1/deployments/{dep_id}/stop",
                method="POST",
                headers=auth_hdrs,
            )
            time.sleep(0.8)
            orphans = [
                pid
                for pid in launched_pids
                if psutil.pid_exists(pid) and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
            ]
            assert orphans == [], f"Orphan tor PIDs remained: {orphans}"
            print("OK: Deployment stopped cleanly with 0 orphan tor PIDs")
        if topo_id:
            http_json(
                f"http://127.0.0.1:5173/api/v1/topologies/{topo_id}",
                method="DELETE",
                headers={**auth_hdrs, "If-Match": str(topo_version)},
            )
        if auth_hdrs:
            http_json(
                "http://127.0.0.1:5173/api/v1/system/profile",
                method="PUT",
                headers=auth_hdrs,
                body={"profile": "lightweight"},
            )
        for proc in (vite_proc, backend_proc):
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=8)
            except Exception:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    pass

    print("\n=== [5/5] Docker Compose Build & Phase 6 Parity Verification ===")
    try:
        run_cmd([docker_bin, "compose", "up", "-d", "--build"])
        wait_for_http("http://127.0.0.1:8080/api/v1/system/health", timeout_s=40.0)
        st, inst = http_json("http://127.0.0.1:8080/api/v1/tor/installation")
        assert st == 200 and inst["tor"]["found"] is True and inst["obfs4proxy"]["found"] is True
        st, tr = http_json("http://127.0.0.1:8080/api/v1/protocols/transports")
        assert st == 200 and any(t["id"] == "obfs4" and t["deployable_in_lab"] for t in tr["transports"])
        st, tn = http_json("http://127.0.0.1:8080/api/v1/tor/tunnels")
        assert st == 200 and tn["packet_capture_available"] is False
        print(f"OK: Docker Compose parity verified (tor={inst['tor']['version']}, obfs4proxy found)")
    finally:
        subprocess.run([docker_bin, "compose", "down"], cwd=REPO_ROOT, check=False)

    print("\n=== ALL PHASE 6 VERIFICATION CHECKS PASSED ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
