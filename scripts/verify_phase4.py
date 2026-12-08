#!/usr/bin/env python3
"""End-to-end verification harness for ONYX Phase 4 (Network Architect).

Verifies:
1. OpenAPI -> TypeScript contract sync & no-fake-data CI guard.
2. Backend pytest/ruff/mypy and Frontend typecheck/lint/vitest/build.
3. Live native backend + Vite proxy:
   - 14-node topology creation, validation, revision snapshot, duplicate
   - Concurrent edit with stale If-Match -> 409 TOPOLOGY_VERSION_CONFLICT
   - Lossless JSON & YAML export -> import round-trip with identical SHA-256
4. Docker Compose build & Phase 4 `/api/v1/topologies` migration & health check.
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


def http_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: Any = None,
) -> tuple[int, dict[str, str], str]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"Host": "127.0.0.1", **(headers or {})}
    if data is not None:
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=8.0) as resp:  # noqa: S310
            return resp.status, dict(resp.headers.items()), resp.read().decode("utf-8")
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers.items()), err.read().decode("utf-8")


def wait_for_http(url: str, timeout_s: float = 25.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            status, _, _ = http_request(url)
            if status == 200:
                return
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(0.3)
    raise TimeoutError(f"Timed out waiting for {url}")


def build_14_node_payload() -> dict[str, Any]:
    nodes = [
        {"id": "n_rtr", "name": "core-router", "kind": "router", "layout": {"architect": [420, 260]}},
        {"id": "n_da1", "name": "da-01", "kind": "directory_authority", "layout": {"architect": [120, 60]}},
        {"id": "n_da2", "name": "da-02", "kind": "directory_authority", "layout": {"architect": [320, 60]}},
        {"id": "n_da3", "name": "da-03", "kind": "directory_authority", "layout": {"architect": [520, 60]}},
        {
            "id": "n_g1",
            "name": "guard-01",
            "kind": "guard_relay",
            "config": {"hsdir": True},
            "layout": {"architect": [120, 200]},
        },
        {"id": "n_g2", "name": "guard-02", "kind": "guard_relay", "layout": {"architect": [120, 320]}},
        {"id": "n_g3", "name": "guard-03", "kind": "guard_relay", "layout": {"architect": [120, 440]}},
        {
            "id": "n_m1",
            "name": "middle-01",
            "kind": "middle_relay",
            "config": {"hsdir": True},
            "layout": {"architect": [340, 200]},
        },
        {"id": "n_m2", "name": "middle-02", "kind": "middle_relay", "layout": {"architect": [340, 380]}},
        {"id": "n_e1", "name": "exit-01", "kind": "exit_relay", "layout": {"architect": [580, 200]}},
        {"id": "n_e2", "name": "exit-02", "kind": "exit_relay", "layout": {"architect": [580, 380]}},
        {"id": "n_c1", "name": "client-01", "kind": "tor_client", "layout": {"architect": [20, 260]}},
        {"id": "n_c2", "name": "client-02", "kind": "tor_client", "layout": {"architect": [20, 380]}},
        {"id": "n_s1", "name": "lab-http-01", "kind": "server", "layout": {"architect": [740, 290]}},
    ]
    links = [
        {
            "a": n["id"],
            "b": "n_rtr",
            "kind": "wan",
            "conditions": {"delay_ms": 15.0, "jitter_ms": 2.0, "loss_pct": 0.1}
            if n["id"] == "n_c1"
            else {},
        }
        for n in nodes
        if n["id"] != "n_rtr"
    ]
    return {
        "name": "phase4-verify-14",
        "description": "14-node Phase 4 verification topology",
        "tor_backend": "namespaced",
        "lab_cidr": "10.66.4.0/24",
        "nodes": nodes,
        "links": links,
    }


def main() -> int:
    npm_bin = shutil.which("npm")
    docker_bin = shutil.which("docker")
    assert npm_bin is not None, "npm binary not found on PATH"
    assert docker_bin is not None, "docker binary not found on PATH"

    print("=== [1/5] OpenAPI typegen sync & no-fake-data CI guard ===")
    run_cmd([str(REPO_ROOT / "scripts" / "gen_types.sh"), "--check"])
    run_cmd([sys.executable, str(REPO_ROOT / "scripts" / "check_no_fake_data.py")])

    print("\n=== [2/5] Backend & Frontend static checks, tests, and build ===")
    run_cmd([str(BACKEND_PY), "-m", "pytest", "-q"], cwd=REPO_ROOT / "backend")
    run_cmd(
        [
            str(REPO_ROOT / "backend" / ".venv" / "bin" / "ruff"),
            "check",
            ".",
            "../scripts/verify_phase4.py",
        ],
        cwd=REPO_ROOT / "backend",
    )
    run_cmd(
        [
            str(REPO_ROOT / "backend" / ".venv" / "bin" / "mypy"),
            "app/core",
            "app/network",
            "app/protocols",
            "app/api/routes/topologies.py",
            "app/database/repositories/topologies.py",
            "labd",
        ],
        cwd=REPO_ROOT / "backend",
    )
    run_cmd([npm_bin, "run", "typecheck"], cwd=REPO_ROOT / "frontend")
    run_cmd([npm_bin, "run", "lint"], cwd=REPO_ROOT / "frontend")
    run_cmd([npm_bin, "test"], cwd=REPO_ROOT / "frontend")
    run_cmd([npm_bin, "run", "build"], cwd=REPO_ROOT / "frontend")

    print("\n=== [3/5] Live native backend + Vite proxy Phase 4 E2E checks ===")
    backend_proc: subprocess.Popen[str] | None = None
    vite_proc: subprocess.Popen[str] | None = None

    def stop_proc(proc: subprocess.Popen[str] | None) -> None:
        if proc is None or proc.poll() is not None:
            return
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3.0)

    created_ids: list[tuple[str, int]] = []
    try:
        backend_proc = subprocess.Popen(
            [str(BACKEND_PY), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
            cwd=REPO_ROOT / "backend",
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        wait_for_http("http://127.0.0.1:8000/api/v1/system/health")

        vite_proc = subprocess.Popen(
            [npm_bin, "run", "dev"],
            cwd=REPO_ROOT / "frontend",
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
            env={**os.environ, "ONYX_BACKEND_URL": "http://127.0.0.1:8000"},
        )
        wait_for_http("http://127.0.0.1:5173/")

        token_out = run_cmd([str(BACKEND_PY), "-m", "app.cli", "token"], cwd=REPO_ROOT / "backend")
        token = token_out.splitlines()[-1]
        auth = {"Authorization": f"Bearer {token}"}

        # 1. Create 14-node topology through Vite proxy
        st, _, raw = http_request(
            "http://127.0.0.1:5173/api/v1/topologies",
            method="POST",
            headers=auth,
            body=build_14_node_payload(),
        )
        assert st == 201, f"Create 14-node failed ({st}): {raw}"
        created = json.loads(raw)
        topo_id = created["topology"]["id"]
        orig_sha = created["document_sha256"]
        assert len(created["topology"]["nodes"]) == 14
        assert len(created["topology"]["links"]) == 13
        created_ids.append((topo_id, 1))

        # 2. Validate 14-node topology
        st, _, raw = http_request(
            f"http://127.0.0.1:5173/api/v1/topologies/{topo_id}/validate",
            method="POST",
            headers=auth,
        )
        assert st == 200, raw
        val_report = json.loads(raw)
        assert val_report["valid"] is True, f"Expected valid 14-node topology, got: {val_report}"

        # 3. Optimistic concurrency: mutate v1 -> v2, then submit stale If-Match: 1 -> 409
        st, _, raw = http_request(
            f"http://127.0.0.1:5173/api/v1/topologies/{topo_id}",
            method="PATCH",
            headers={**auth, "If-Match": "1"},
            body={"description": "Updated by Tab A"},
        )
        assert st == 200, raw
        created_ids[-1] = (topo_id, 2)

        st_409, _, raw_409 = http_request(
            f"http://127.0.0.1:5173/api/v1/topologies/{topo_id}",
            method="PATCH",
            headers={**auth, "If-Match": "1"},
            body={"description": "Stale edit by Tab B"},
        )
        assert st_409 == 409, f"Expected 409 conflict, got {st_409}: {raw_409}"
        err_409 = json.loads(raw_409)
        assert err_409["code"] == "TOPOLOGY_VERSION_CONFLICT"
        assert err_409["expected_version"] == 1 and err_409["current_version"] == 2

        # 4. Save immutable revision
        st, _, raw = http_request(
            f"http://127.0.0.1:5173/api/v1/topologies/{topo_id}/revisions",
            method="POST",
            headers={**auth, "If-Match": "2"},
            body={"label": "phase4-verified"},
        )
        assert st == 201, raw
        rev_sha = json.loads(raw)["sha256"]

        # 5. Export -> Import lossless hash-equal round-trip for both JSON and YAML
        for fmt in ("json", "yaml"):
            st, exp_hdrs, exp_body = http_request(
                f"http://127.0.0.1:5173/api/v1/topologies/{topo_id}/export?format={fmt}"
            )
            assert st == 200
            exp_sha = {k.lower(): v for k, v in exp_hdrs.items()}["x-onyx-document-sha256"]
            assert exp_sha == rev_sha

            st_imp, _, raw_imp = http_request(
                "http://127.0.0.1:5173/api/v1/topologies/import",
                method="POST",
                headers=auth,
                body={"format": fmt, "content": exp_body},
            )
            assert st_imp == 201, raw_imp
            imp_data = json.loads(raw_imp)
            assert imp_data["document_sha256"] == exp_sha
            assert len(imp_data["topology"]["nodes"]) == 14
            assert len(imp_data["topology"]["links"]) == 13
            created_ids.append((imp_data["topology"]["id"], imp_data["topology"]["version"]))

        print(
            "Native E2E Phase 4 summary:",
            json.dumps(
                {
                    "topology_id": topo_id,
                    "initial_sha256": orig_sha,
                    "post_edit_revision_sha256": rev_sha,
                    "validation_valid": val_report["valid"],
                    "conflict_409_code": err_409["code"],
                    "round_trip_formats_hash_equal": ["json", "yaml"],
                },
                indent=2,
            ),
        )

        # Clean up temporary verification topologies
        for tid, ver in created_ids:
            http_request(
                f"http://127.0.0.1:5173/api/v1/topologies/{tid}",
                method="DELETE",
                headers={**auth, "If-Match": str(ver)},
            )
    finally:
        stop_proc(vite_proc)
        stop_proc(backend_proc)

    print("\n=== [4/5] Docker Compose build & Phase 4 API verification ===")
    run_cmd([docker_bin, "compose", "up", "-d", "--build"])
    try:
        wait_for_http("http://127.0.0.1:8080/healthz", timeout_s=35.0)
        wait_for_http("http://127.0.0.1:8080/api/v1/system/health", timeout_s=35.0)
        st, _, raw = http_request("http://127.0.0.1:8080/api/v1/topologies")
        assert st == 200, f"Docker /api/v1/topologies failed ({st}): {raw}"
        print("Docker /api/v1/topologies:", raw)
    finally:
        run_cmd([docker_bin, "compose", "down"])

    print("\n=== [5/5] Phase 4 verification PASSED ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
