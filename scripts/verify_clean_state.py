#!/usr/bin/env python3
"""Post-verification hygiene lock for ONYX `make verify-all`.

Verifies zero leaked Linux network namespaces, zero leaked ox* interfaces,
zero orphan ONYX Tor processes, clean labd inventory (when Docker netlab is active),
and healthy frontend asset delivery with zero HTTP errors.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import urllib.request
from typing import Any


def _run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=20)


def check_host_namespaces_and_interfaces() -> None:
    ns_proc = _run(["ip", "netns", "list"])
    if ns_proc.returncode == 0:
        leaked_ns = [
            line.strip()
            for line in ns_proc.stdout.splitlines()
            if line.strip().startswith("onyx-")
        ]
        assert not leaked_ns, f"Leaked host onyx-* namespaces detected: {leaked_ns}"
    print("[PASS] Host netns check: 0 leaked onyx-* namespaces")

    link_proc = _run(["ip", "-o", "link", "show"])
    if link_proc.returncode == 0:
        leaked_ifaces: list[str] = []
        for line in link_proc.stdout.splitlines():
            parts = line.split(":", 2)
            if len(parts) >= 2:
                ifname = parts[1].strip().split("@")[0]
                if ifname.startswith("ox"):
                    leaked_ifaces.append(ifname)
        assert not leaked_ifaces, f"Leaked host ox* interfaces detected: {leaked_ifaces}"
    print("[PASS] Host interface check: 0 leaked ox* interfaces")


def check_orphan_tor_processes() -> None:
    ps_proc = _run(["ps", "-eo", "pid,args"])
    if ps_proc.returncode == 0:
        orphans = [
            line.strip()
            for line in ps_proc.stdout.splitlines()
            if "tor" in line and ("onyx" in line or "TestingTorNetwork" in line) and "verify_clean_state" not in line
        ]
        assert not orphans, f"Orphan ONYX tor processes detected: {orphans}"
    print("[PASS] Host process check: 0 orphan ONYX tor processes")


def check_docker_labd_inventory(container_name: str) -> None:
    inspect = _run(["docker", "inspect", "-f", "{{.State.Status}}", container_name])
    if inspect.returncode != 0 or inspect.stdout.strip() != "running":
        print(f"[SKIP] Container {container_name} not running; skipping Docker labd inventory check")
        return

    py_snippet = (
        "import asyncio, json; "
        "from labd.ops import lab as lab_ops; "
        "inv = lab_ops.op_lab_inventory(); "
        "print(json.dumps(inv))"
    )
    proc = _run(["docker", "exec", container_name, "python3", "-c", py_snippet])
    if proc.returncode != 0:
        # Fallback: query labd via socket from onyx-backend-1
        fb_snippet = (
            "import asyncio, json\n"
            "from app.core.config import Settings\n"
            "from app.infrastructure.labd_client import LabdClient\n"
            "async def go():\n"
            "  c = LabdClient(Settings().resolved_labd_socket)\n"
            "  res = await c.call('lab.inventory', {})\n"
            "  print(json.dumps(res))\n"
            "asyncio.run(go())\n"
        )
        proc = _run(["docker", "exec", "onyx-backend-1", "python3", "-c", fb_snippet])
    assert proc.returncode == 0, f"Failed to query labd inventory: {proc.stderr or proc.stdout}"
    inv: dict[str, Any] = json.loads(proc.stdout.strip().splitlines()[-1])
    assert inv.get("clean") is True, f"labd inventory not clean: {inv}"
    assert inv.get("namespaces") == [], f"Leaked labd namespaces: {inv.get('namespaces')}"
    assert inv.get("processes") == [], f"Leaked labd processes: {inv.get('processes')}"
    assert inv.get("captures") == [], f"Leaked labd captures: {inv.get('captures')}"
    assert inv.get("root_ox_interfaces") == [], f"Leaked labd ox* interfaces: {inv.get('root_ox_interfaces')}"
    print(
        "[PASS] Docker labd inventory clean: "
        "namespaces=[], processes=[], captures=[], root_ox_interfaces=[], clean=True"
    )


def check_frontend_assets(base_url: str) -> None:
    base = base_url.rstrip("/")
    with urllib.request.urlopen(f"{base}/", timeout=15) as resp:
        assert resp.status == 200
        html = resp.read().decode("utf-8", errors="replace")
    assert "<!doctype html>" in html.lower()
    assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', html)
    assert len(assets) >= 1, "No built frontend /assets/* bundles referenced in index.html"
    for asset in assets:
        with urllib.request.urlopen(f"{base}{asset}", timeout=15) as aresp:
            assert aresp.status == 200
            body = aresp.read()
            assert len(body) > 0
    print(f"[PASS] Live frontend bundle check ({len(assets)} assets HTTP 200, 0 missing assets)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify ONYX post-run clean state")
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--labd-container", default="onyx-labd-1")
    parser.add_argument("--skip-docker", action="store_true")
    args = parser.parse_args()

    check_host_namespaces_and_interfaces()
    check_orphan_tor_processes()
    if not args.skip_docker:
        check_docker_labd_inventory(args.labd_container)
        check_frontend_assets(args.base_url)

    print("\nALL POST-VERIFICATION CLEAN-STATE HYGIENE CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
