#!/usr/bin/env python3
"""End-to-end verification harness for ONYX Phase 5 (Globe Mode).

Verifies:
1. OpenAPI -> TypeScript contract sync, no-fake-data CI guard, and bundled offline Earth texture.
2. Backend pytest/ruff/mypy (including app/visualization) and Frontend typecheck/lint/vitest/build.
3. Live native backend + Vite proxy:
   - Offline Earth texture `/textures/earth-dark.png` served cleanly (no CDN)
   - 200-node topology creation, independent Architect/Globe layout persistence, and cleanup
4. Docker Compose build & Phase 5 offline texture + `/api/v1/topologies` verification.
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
TEXTURE_FILE = REPO_ROOT / "frontend" / "public" / "textures" / "earth-dark.png"


def run_cmd(cmd: list[str], *, cwd: Path = REPO_ROOT) -> str:
    print(f"$ {' '.join(cmd)}", flush=True)
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        print(proc.stdout, file=sys.stderr)
        print(proc.stderr, file=sys.stderr)
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}")
    return proc.stdout.strip()


def http_request_bytes(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: Any = None,
) -> tuple[int, dict[str, str], bytes]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"Host": "127.0.0.1", **(headers or {})}
    if data is not None:
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=10.0) as resp:  # noqa: S310
            return resp.status, dict(resp.headers.items()), resp.read()
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers.items()), err.read()


def wait_for_http(url: str, timeout_s: float = 25.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            status, _, _ = http_request_bytes(url)
            if status == 200:
                return
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(0.3)
    raise TimeoutError(f"Timed out waiting for {url}")


def build_200_node_globe_payload() -> dict[str, Any]:
    kinds = [
        "guard_relay",
        "middle_relay",
        "exit_relay",
        "tor_client",
        "bridge",
        "directory_authority",
        "onion_service",
        "router",
        "server",
        "observer",
    ]
    nodes = []
    links = []
    for i in range(200):
        nid = f"n_g200_{i:03d}"
        kind = kinds[i % len(kinds)]
        lat = round(-52.0 + ((i * 29) % 108), 3)
        lon = round(-165.0 + ((i * 67) % 330), 3)
        nodes.append(
            {
                "id": nid,
                "name": f"globe-{i:03d}",
                "kind": kind,
                "execution": "simulated",
                "layout": {
                    "architect": [(i % 20) * 140, (i // 20) * 95],
                    "globe": {"lat": lat, "lon": lon, "basis": "illustrative"},
                },
            }
        )
        if i > 0:
            links.append({"a": f"n_g200_{i - 1:03d}", "b": nid, "kind": "wan"})
    return {
        "name": "phase5-verify-200",
        "description": "200-node Phase 5 Globe Mode performance verification topology",
        "tor_backend": "namespaced",
        "lab_cidr": "10.66.5.0/24",
        "nodes": nodes,
        "links": links,
    }


def main() -> int:
    npm_bin = shutil.which("npm")
    docker_bin = shutil.which("docker")
    assert npm_bin is not None, "npm binary not found on PATH"
    assert docker_bin is not None, "docker binary not found on PATH"

    print("=== [1/5] Contract sync, no-fake-data guard, and offline Earth texture ===")
    assert TEXTURE_FILE.is_file(), f"Missing bundled offline texture: {TEXTURE_FILE}"
    raw_png = TEXTURE_FILE.read_bytes()
    assert raw_png.startswith(b"\x89PNG\r\n\x1a\n"), "earth-dark.png is not a valid PNG"
    print(f"OK: Offline Earth texture present ({len(raw_png) / 1024:.1f} KiB)")
    run_cmd([str(REPO_ROOT / "scripts" / "gen_types.sh"), "--check"])
    run_cmd([sys.executable, str(REPO_ROOT / "scripts" / "check_no_fake_data.py")])

    print("\n=== [2/5] Backend & Frontend static checks, tests, and build ===")
    run_cmd([str(BACKEND_PY), "-m", "pytest", "-q"], cwd=REPO_ROOT / "backend")
    run_cmd(
        [
            str(REPO_ROOT / "backend" / ".venv" / "bin" / "ruff"),
            "check",
            ".",
            "../scripts/verify_phase5.py",
            "../scripts/generate_earth_texture.py",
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

    print("\n=== [3/5] Live native backend + Vite proxy Phase 5 checks ===")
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

    topo_id: str | None = None
    topo_ver = 1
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

        # Verify offline Earth texture served directly by Vite dev server
        st_tex, _, tex_bytes = http_request_bytes("http://127.0.0.1:5173/textures/earth-dark.png")
        assert st_tex == 200 and tex_bytes.startswith(b"\x89PNG\r\n\x1a\n")

        token_out = run_cmd([str(BACKEND_PY), "-m", "app.cli", "token"], cwd=REPO_ROOT / "backend")
        token = token_out.splitlines()[-1]
        auth = {"Authorization": f"Bearer {token}"}

        # Create 200-node topology via Vite proxy
        st, _, raw = http_request_bytes(
            "http://127.0.0.1:5173/api/v1/topologies",
            method="POST",
            headers=auth,
            body=build_200_node_globe_payload(),
        )
        assert st == 201, f"Create 200-node topology failed ({st}): {raw.decode()}"
        created = json.loads(raw.decode("utf-8"))
        topo_id = created["topology"]["id"]
        topo_ver = created["topology"]["version"]
        first_node_id = created["topology"]["nodes"][0]["id"]
        assert len(created["topology"]["nodes"]) == 200
        assert len(created["topology"]["links"]) == 199

        # Update node globe coordinates independently of architect coordinates
        st_p, _, raw_p = http_request_bytes(
            f"http://127.0.0.1:5173/api/v1/topologies/{topo_id}/nodes/{first_node_id}",
            method="PATCH",
            headers={**auth, "If-Match": str(topo_ver)},
            body={
                "layout": {
                    "architect": [0, 0],
                    "globe": {"lat": 47.37, "lon": 8.54, "basis": "declared"},
                }
            },
        )
        assert st_p == 200, raw_p.decode()
        patched = json.loads(raw_p.decode("utf-8"))
        topo_ver = patched["version"]
        assert patched["node"]["layout"]["architect"] == [0.0, 0.0]
        assert patched["node"]["layout"]["globe"] == {
            "lat": 47.37,
            "lon": 8.54,
            "basis": "declared",
        }

        print(
            "Native E2E Phase 5 summary:",
            json.dumps(
                {
                    "offline_texture_bytes": len(tex_bytes),
                    "topology_200_nodes": len(created["topology"]["nodes"]),
                    "topology_200_links": len(created["topology"]["links"]),
                    "independent_globe_update_version": topo_ver,
                },
                indent=2,
            ),
        )
    finally:
        if topo_id is not None:
            try:
                token_out = run_cmd([str(BACKEND_PY), "-m", "app.cli", "token"], cwd=REPO_ROOT / "backend")
                token = token_out.splitlines()[-1]
                http_request_bytes(
                    f"http://127.0.0.1:5173/api/v1/topologies/{topo_id}",
                    method="DELETE",
                    headers={"Authorization": f"Bearer {token}", "If-Match": str(topo_ver)},
                )
            except Exception as exc:
                print(f"Warning: cleanup failed for {topo_id}: {exc}", file=sys.stderr)
        stop_proc(vite_proc)
        stop_proc(backend_proc)

    print("\n=== [4/5] Docker Compose build & Phase 5 offline texture + API check ===")
    run_cmd([docker_bin, "compose", "up", "-d", "--build"])
    try:
        wait_for_http("http://127.0.0.1:8080/healthz", timeout_s=35.0)
        wait_for_http("http://127.0.0.1:8080/api/v1/system/health", timeout_s=35.0)
        st_dtex, _, dtex = http_request_bytes("http://127.0.0.1:8080/textures/earth-dark.png")
        assert st_dtex == 200 and dtex.startswith(b"\x89PNG\r\n\x1a\n"), (
            f"Docker offline texture check failed: HTTP {st_dtex}"
        )
        st_top, _, top_raw = http_request_bytes("http://127.0.0.1:8080/api/v1/topologies")
        assert st_top == 200, top_raw.decode()
        print(f"Docker offline texture OK ({len(dtex) / 1024:.1f} KiB) & /api/v1/topologies 200 OK")
    finally:
        run_cmd([docker_bin, "compose", "down"])

    print("\n=== [5/5] Phase 5 verification PASSED ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
