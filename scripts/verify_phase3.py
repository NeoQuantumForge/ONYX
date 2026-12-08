#!/usr/bin/env python3
"""End-to-end verification harness for ONYX Phase 3 (Frontend Foundation).

Verifies:
1. OpenAPI -> TypeScript contract sync (`scripts/gen_types.sh --check`).
2. Zero fabricated numeric mock data in pages (`scripts/check_no_fake_data.py`).
3. Frontend static checks, unit/component tests, and production bundle build.
4. Live backend + Vite proxy serving:
   - REST snapshot endpoints (`/system/health`, `/capabilities`, `/resources`, `/events`)
   - Live WebSocket `events` + `metrics` (`host_cpu_percent`, `host_ram_available_mib`)
   - Backend kill -> reconnect with `since_seq` after restart -> lossless, duplicate-free resumption
5. Docker Compose build & health check with the updated Phase 3 frontend.
"""

from __future__ import annotations

import asyncio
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

import websockets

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
) -> Any:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"Host": "127.0.0.1", **(headers or {})}
    if data is not None:
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)  # noqa: S310
    with urllib.request.urlopen(req, timeout=5.0) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8"))


def wait_for_http(url: str, timeout_s: float = 20.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:  # noqa: S310
                if resp.status == 200:
                    return
        except (urllib.error.URLError, OSError):
            time.sleep(0.3)
    raise TimeoutError(f"Timed out waiting for {url}")


async def verify_ws_live_metrics_and_reconnect(
    ws_url: str,
    origin: str,
    restart_backend_fn: Any,
    trigger_event_fn: Any,
) -> dict[str, Any]:
    received_metrics: set[str] = set()
    seen_seqs: list[int] = []

    # 1. Connect and verify both event replay and live psutil metrics frames arrive
    async with websockets.connect(
        ws_url,
        origin=origin,
        subprotocols=["onyx.v1"],
    ) as ws:
        sub_msg = {"op": "subscribe", "topics": ["events", "metrics"], "since_seq": 0}
        await ws.send(json.dumps(sub_msg))
        deadline = time.monotonic() + 8.0
        head_seq = 0
        while time.monotonic() < deadline:
            raw = await asyncio.wait_for(ws.recv(), timeout=5.0)
            frame = json.loads(raw)
            if frame.get("op") == "event":
                seen_seqs.append(frame["event"]["seq"])
            elif frame.get("op") == "subscribed":
                head_seq = int(frame["as_of_seq"])
            elif frame.get("op") == "metrics":
                for item in frame.get("series", []):
                    received_metrics.add(str(item.get("metric")))
                if {"host_cpu_percent", "host_ram_available_mib"}.issubset(received_metrics) and head_seq > 0:
                    break

        assert {"host_cpu_percent", "host_ram_available_mib"}.issubset(received_metrics), (
            f"Missing live psutil metric series; got {received_metrics}"
        )
        assert len(seen_seqs) == len(set(seen_seqs)), f"Duplicate seqs in initial stream: {seen_seqs}"

    # 2. Kill and restart backend, then emit a real profile change event while disconnected
    restart_backend_fn()
    trigger_event_fn()

    # 3. Reconnect with since_seq = head_seq and confirm lossless, duplicate-free resumption
    replayed_seqs: list[int] = []
    async with websockets.connect(
        ws_url,
        origin=origin,
        subprotocols=["onyx.v1"],
    ) as ws2:
        resub_msg = {"op": "subscribe", "topics": ["events", "metrics"], "since_seq": head_seq}
        await ws2.send(json.dumps(resub_msg))
        while True:
            raw = await asyncio.wait_for(ws2.recv(), timeout=5.0)
            frame = json.loads(raw)
            if frame.get("op") == "event":
                replayed_seqs.append(frame["event"]["seq"])
            elif frame.get("op") == "subscribed":
                new_head = int(frame["as_of_seq"])
                break

    assert len(replayed_seqs) >= 2, f"Expected startup + profile events after restart, got {replayed_seqs}"
    assert all(seq > head_seq for seq in replayed_seqs), f"Replayed stale seq <= {head_seq}: {replayed_seqs}"
    assert replayed_seqs == sorted(set(replayed_seqs)), f"Duplicate or out-of-order replay: {replayed_seqs}"
    return {
        "metrics_observed": sorted(received_metrics),
        "initial_head_seq": head_seq,
        "replayed_after_restart_seqs": replayed_seqs,
        "new_head_seq": new_head,
    }


def main() -> int:
    npm_bin = shutil.which("npm")
    docker_bin = shutil.which("docker")
    assert npm_bin is not None, "npm binary not found on PATH"
    assert docker_bin is not None, "docker binary not found on PATH"

    print("=== [1/5] OpenAPI typegen sync & no-fake-data CI guard ===")
    run_cmd([str(REPO_ROOT / "scripts" / "gen_types.sh"), "--check"])
    run_cmd([sys.executable, str(REPO_ROOT / "scripts" / "check_no_fake_data.py")])

    print("\n=== [2/5] Frontend static checks, Vitest, and production build ===")
    run_cmd([npm_bin, "run", "typecheck"], cwd=REPO_ROOT / "frontend")
    run_cmd([npm_bin, "run", "lint"], cwd=REPO_ROOT / "frontend")
    run_cmd([npm_bin, "test"], cwd=REPO_ROOT / "frontend")
    run_cmd([npm_bin, "run", "build"], cwd=REPO_ROOT / "frontend")

    print("\n=== [3/5] Live native backend + Vite proxy + restart/reconnect verification ===")
    backend_proc: subprocess.Popen[str] | None = None
    vite_proc: subprocess.Popen[str] | None = None

    def start_backend() -> subprocess.Popen[str]:
        proc = subprocess.Popen(
            [str(BACKEND_PY), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
            cwd=REPO_ROOT / "backend",
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        wait_for_http("http://127.0.0.1:8000/api/v1/system/health")
        return proc

    def stop_proc(proc: subprocess.Popen[str] | None) -> None:
        if proc is None or proc.poll() is not None:
            return
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3.0)

    try:
        backend_proc = start_backend()
        vite_proc = subprocess.Popen(
            [npm_bin, "run", "dev"],
            cwd=REPO_ROOT / "frontend",
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
            env={**os.environ, "ONYX_BACKEND_URL": "http://127.0.0.1:8000"},
        )
        wait_for_http("http://127.0.0.1:5173/")

        # Verify Vite proxy serves all typed system endpoints cleanly
        health = http_json("http://127.0.0.1:5173/api/v1/system/health")
        resources = http_json("http://127.0.0.1:5173/api/v1/system/resources")
        caps = http_json("http://127.0.0.1:5173/api/v1/system/capabilities")
        assert health["status"] == "ok"
        assert resources["mode"] == "real" and resources["source"] == "monitor:psutil"
        assert caps["runtime_posix_ok"] is True

        token_out = run_cmd([str(BACKEND_PY), "-m", "app.cli", "token"], cwd=REPO_ROOT / "backend")
        token = token_out.splitlines()[-1]

        def restart_backend() -> None:
            nonlocal backend_proc
            stop_proc(backend_proc)
            backend_proc = start_backend()

        def trigger_profile_event() -> None:
            current = http_json("http://127.0.0.1:5173/api/v1/system/health")["active_profile"]
            target = "research" if current != "research" else "lightweight"
            http_json(
                "http://127.0.0.1:5173/api/v1/system/profile",
                method="PUT",
                headers={"Authorization": f"Bearer {token}"},
                body={"profile": target},
            )
            if target != "lightweight":
                http_json(
                    "http://127.0.0.1:5173/api/v1/system/profile",
                    method="PUT",
                    headers={"Authorization": f"Bearer {token}"},
                    body={"profile": "lightweight"},
                )

        ws_summary = asyncio.run(
            verify_ws_live_metrics_and_reconnect(
                "ws://127.0.0.1:5173/ws",
                "http://127.0.0.1:5173",
                restart_backend,
                trigger_profile_event,
            )
        )
        print("WS live metrics & restart/reconnect summary:", json.dumps(ws_summary, indent=2))
    finally:
        stop_proc(vite_proc)
        stop_proc(backend_proc)

    print("\n=== [4/5] Docker Compose build & health verification ===")
    run_cmd([docker_bin, "compose", "up", "-d", "--build"])
    try:
        wait_for_http("http://127.0.0.1:8080/healthz", timeout_s=30.0)
        wait_for_http("http://127.0.0.1:8080/api/v1/system/health", timeout_s=30.0)
        docker_health = http_json("http://127.0.0.1:8080/api/v1/system/health")
        assert docker_health["status"] == "ok"
        print("Docker stack healthy:", json.dumps(docker_health))
    finally:
        run_cmd([docker_bin, "compose", "down"])

    print("\n=== [5/5] Phase 3 verification PASSED ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
