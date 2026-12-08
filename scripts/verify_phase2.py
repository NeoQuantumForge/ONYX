#!/usr/bin/env python3
"""End-to-end Phase 2 dual-deployment verification script (Docker + netlab + Native parity)."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import websockets

REPO_ROOT = Path(__file__).resolve().parents[1]
LABD_STUB_CONTAINER_PATH = "/tmp/onyx-labd-stub.json"  # noqa: S108


def _resolve_bin(name: str) -> str:
    resolved = shutil.which(name)
    if resolved is None:
        raise RuntimeError(f"Required executable '{name}' not found on PATH")
    return resolved


def _run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, check=check)


def _wait_container_healthy(docker: str, service: str, *, timeout_s: float = 90.0) -> str:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        proc = _run([docker, "compose", "--profile", "netlab", "ps", "--format", "json"], check=False)
        for line in proc.stdout.splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            if item.get("Service") == service:
                health = str(item.get("Health", "")).lower()
                state = str(item.get("State", "")).lower()
                if state == "running" and health == "healthy":
                    return str(item.get("Status", "healthy"))
        time.sleep(1.5)
    raise TimeoutError(f"Service '{service}' did not reach healthy state within {timeout_s}s")


async def _verify_ws(url: str, origin: str) -> list[str]:
    async with websockets.connect(url, origin=origin, subprotocols=["onyx.v1"]) as ws:
        await ws.send(json.dumps({"op": "subscribe", "topics": ["events", "metrics"], "since_seq": 0}))
        await ws.send(json.dumps({"op": "ping"}))
        ops: list[str] = []
        for _ in range(12):
            frame = json.loads(await asyncio.wait_for(ws.recv(), timeout=5.0))
            ops.append(str(frame["op"]))
            if frame["op"] == "pong":
                break
        if "event" not in ops or "subscribed" not in ops or "pong" not in ops:
            raise AssertionError(f"Unexpected WebSocket frames from {url}: {ops}")
        return ops


def _schema_signature(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "top_keys": sorted(payload.keys()),
        "tool_keys": sorted(payload["tools"].keys()),
        "tool_field_keys": sorted(next(iter(payload["tools"].values())).keys()),
        "feature_keys": sorted(payload["features"].keys()),
        "feature_field_keys": sorted(next(iter(payload["features"].values())).keys()),
        "kernel_module_keys": sorted(payload["kernel_modules_present"].keys()),
    }


def verify_docker_stack(docker: str) -> dict[str, Any]:
    print("[1/5] Building & starting Docker default + netlab profile stack...")
    (REPO_ROOT / "logs").mkdir(exist_ok=True)
    _run([docker, "compose", "--profile", "netlab", "up", "-d", "--build"])

    be_status = _wait_container_healthy(docker, "backend")
    fe_status = _wait_container_healthy(docker, "frontend")
    labd_status = _wait_container_healthy(docker, "labd")
    print(f"      healthy: backend=({be_status}), frontend=({fe_status}), labd=({labd_status})")

    print("[2/5] Verifying Nginx proxy, headers, auth/CSRF, WebSocket, and labd stub...")
    token = _run(
        [docker, "compose", "exec", "-T", "backend", "python", "-m", "app.cli", "token"]
    ).stdout.strip()

    with httpx.Client(base_url="http://127.0.0.1:8080", timeout=10.0) as client:
        hz = client.get("/healthz")
        assert hz.status_code == 200 and hz.text.strip() == "ok"
        ct_headers = hz.headers.get_list("content-type")
        assert len(ct_headers) == 1 and ct_headers[0].startswith("text/plain"), ct_headers

        spa = client.get("/")
        assert spa.status_code == 200 and "ONYX" in spa.text

        health = client.get("/api/v1/system/health").json()
        assert health["status"] == "ok" and health["database"]["ok"] is True

        docker_caps = client.get("/api/v1/system/capabilities").json()
        assert docker_caps["deployment"] == "docker"
        assert docker_caps["runtime_posix_ok"] is True
        # Phase 2 labd stub must NOT falsely expose Phase 7 labd RPC
        assert docker_caps["labd_reachable"] is False

        ex = client.post(
            "/api/v1/auth/exchange",
            json={"token": token},
            headers={"Origin": "http://127.0.0.1:8080"},
        )
        assert ex.status_code == 200, ex.text
        csrf = ex.json()["csrf_token"]

        bad = client.put(
            "/api/v1/system/profile",
            json={"profile": "research"},
            headers={"Origin": "http://127.0.0.1:8080"},
        )
        assert bad.status_code == 403

        upd = client.put(
            "/api/v1/system/profile",
            json={"profile": "research"},
            headers={"Origin": "http://127.0.0.1:8080", "X-ONYX-CSRF": csrf},
        )
        assert upd.status_code == 200 and upd.json()["profile"] == "research"
        seq_before_restart = int(upd.json()["as_of_seq"])

    ws_ops = asyncio.run(_verify_ws("ws://127.0.0.1:8080/ws", "http://127.0.0.1:8080"))
    print(f"      Docker WS frames via Nginx: {ws_ops}")

    labd_raw = _run(
        [
            docker,
            "compose",
            "--profile",
            "netlab",
            "exec",
            "-T",
            "labd",
            "cat",
            LABD_STUB_CONTAINER_PATH,
        ]
    ).stdout
    labd_stub = json.loads(labd_raw)
    assert labd_stub["status"] == "phase2_stub"
    assert labd_stub["rpc_implemented"] is False
    assert labd_stub["capabilities"]["required_present"] is True
    assert labd_stub["capabilities"]["privileged_detected"] is False
    assert labd_stub["network"]["loopback_only"] is True
    caps_hex = labd_stub["capabilities"]["cap_eff_hex"]
    net_ifaces = labd_stub["network"]["interfaces"]
    print(f"      labd stub verified: caps={caps_hex}, net={net_ifaces}")

    print("[3/5] Verifying persistence across `docker compose down` -> `up -d`...")
    _run([docker, "compose", "--profile", "netlab", "down"])
    _run([docker, "compose", "up", "-d"])
    _wait_container_healthy(docker, "backend")
    _wait_container_healthy(docker, "frontend")

    with httpx.Client(base_url="http://127.0.0.1:8080", timeout=10.0) as client:
        after = client.get("/api/v1/system/health").json()
        assert after["active_profile"] == "research", f"Profile did not persist: {after}"
        assert int(after["as_of_seq"]) > seq_before_restart, f"Event seq did not persist: {after}"
        after_prof = after["active_profile"]
        after_seq = after["as_of_seq"]
        print(f"      persisted profile={after_prof}, seq {seq_before_restart} -> {after_seq}")

        # Restore default lightweight profile cleanly
        ex2 = client.post(
            "/api/v1/auth/exchange",
            json={"token": token},
            headers={"Origin": "http://127.0.0.1:8080"},
        )
        assert ex2.status_code == 200
        rest = client.put(
            "/api/v1/system/profile",
            json={"profile": "lightweight"},
            headers={"Origin": "http://127.0.0.1:8080", "X-ONYX-CSRF": ex2.json()["csrf_token"]},
        )
        assert rest.status_code == 200

    _run([docker, "compose", "--profile", "netlab", "down"])
    return docker_caps


def verify_native_stack_and_parity(docker_caps: dict[str, Any]) -> None:
    print("[4/5] Verifying Native backend (:8000) + Vite (:5173) stack...")
    backend_py = REPO_ROOT / "backend/.venv/bin/python"
    npm_bin = _resolve_bin("npm")
    env_be = os.environ.copy()
    env_be["ONYX_DEPLOYMENT"] = "native"

    be_proc = subprocess.Popen(
        [str(backend_py), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=REPO_ROOT / "backend",
        env=env_be,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    fe_proc = subprocess.Popen(
        [npm_bin, "run", "dev"],
        cwd=REPO_ROOT / "frontend",
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    try:
        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline:
            try:
                r1 = httpx.get("http://127.0.0.1:5173/", timeout=1.0)
                r2 = httpx.get("http://127.0.0.1:5173/api/v1/system/health", timeout=1.0)
                if r1.status_code == 200 and r2.status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.5)
        else:
            raise TimeoutError("Native backend/frontend stack did not become ready on :5173")

        with httpx.Client(base_url="http://127.0.0.1:5173", timeout=10.0) as client:
            ui = client.get("/")
            assert ui.status_code == 200 and "ONYX" in ui.text
            health = client.get("/api/v1/system/health").json()
            assert health["status"] == "ok"
            native_caps = client.get("/api/v1/system/capabilities").json()
            assert native_caps["deployment"] == "native"

        ws_ops = asyncio.run(_verify_ws("ws://127.0.0.1:5173/ws", "http://127.0.0.1:5173"))
        print(f"      Native WS frames via Vite proxy: {ws_ops}")

        print("[5/5] Comparing /api/v1/system/capabilities schema parity (Docker vs Native)...")
        docker_sig = _schema_signature(docker_caps)
        native_sig = _schema_signature(native_caps)
        assert docker_sig == native_sig, f"Schema mismatch!\nDocker: {docker_sig}\nNative: {native_sig}"
        n_tools = len(docker_sig["tool_keys"])
        n_features = len(docker_sig["feature_keys"])
        print(f"      100% schema parity confirmed ({n_tools} tools, {n_features} features)")
    finally:
        for proc in (fe_proc, be_proc):
            proc.terminate()
            try:
                proc.wait(timeout=8.0)
            except subprocess.TimeoutExpired:
                proc.kill()


def main() -> int:
    docker = _resolve_bin("docker")
    try:
        docker_caps = verify_docker_stack(docker)
        verify_native_stack_and_parity(docker_caps)
    except Exception:
        _run([docker, "compose", "--profile", "netlab", "down"], check=False)
        raise
    print("[PASS] Phase 2 dual-deployment verification succeeded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
