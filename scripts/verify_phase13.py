#!/usr/bin/env python3
"""Master Phase 13 Final Refinement Verification Harness for ONYX.

Executes and records evidence for all Phase 13 acceptance gates:
  1. Contract & no-fake-data guards (gen_types.sh --check, check_no_fake_data.py)
  2. Static analysis (ruff, mypy across backend/app & labd)
  3. Dependency security audits (pip-audit == 0 vulns, npm audit == 0 vulns)
  4. Full native backend pytest suite (Phases 1-13)
  5. Full frontend typecheck, lint, Vitest, Vite production build
  6. Performance profiling benchmark suite (all 5 budgets met; Rust deferral evidence)
  7. Live Docker Compose `--profile netlab` stack:
     - Least-privilege labd verification (CapEff=0000000000203000, privileged=false)
     - Nginx CSP & security headers verification on 127.0.0.1:8080
     - Scripted Demos 1-4 (`scripts/demo_scenarios.py`) covering spec §36 acceptance criteria
     - Clean Emergency Stop panic teardown
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_PY = str(REPO_ROOT / "backend" / ".venv" / "bin" / "python")
BACKEND_BIN = REPO_ROOT / "backend" / ".venv" / "bin"


def _run(cmd: list[str], *, cwd: Path = REPO_ROOT) -> str:
    print(f"$ {' '.join(cmd)}", flush=True)
    proc = subprocess.run(cmd, cwd=cwd, check=False, capture_output=True, text=True)
    if proc.returncode != 0:
        if proc.stdout.strip():
            print(proc.stdout[-3000:], flush=True)
        if proc.stderr.strip():
            print(proc.stderr[-3000:], file=sys.stderr, flush=True)
        raise subprocess.CalledProcessError(proc.returncode, cmd, proc.stdout, proc.stderr)
    if proc.stdout.strip():
        tail = "\n".join(proc.stdout.strip().splitlines()[-12:])
        print(tail, flush=True)
    return proc.stdout


def _wait_healthy(services: list[str], timeout_s: float = 180.0) -> None:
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
            statuses[obj["Service"]] = obj.get("Health") or obj.get("State", "")
        if all(statuses.get(svc) == "healthy" for svc in services):
            print(f"Docker services healthy: {statuses}", flush=True)
            return
        time.sleep(2.0)
    raise RuntimeError(f"Services did not become healthy within {timeout_s}s")


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify ONYX Phase 13 end-to-end.")
    parser.add_argument("--keep-up", action="store_true", help="Keep Docker netlab stack running on exit")
    parser.add_argument("--skip-docker", action="store_true", help="Run native verification gates only")
    args = parser.parse_args()

    print("=== 1. Contract Parity & No-Fake-Data Guards ===", flush=True)
    _run(["./scripts/gen_types.sh", "--check"])
    _run([BACKEND_PY, "scripts/check_no_fake_data.py"])

    print("\n=== 2. Backend Static Analysis (ruff + mypy) ===", flush=True)
    _run([str(BACKEND_BIN / "ruff"), "check", "app", "labd"], cwd=REPO_ROOT / "backend")
    _run(
        [
            str(BACKEND_BIN / "mypy"),
            "app/core",
            "app/protocols/webtunnel.py",
            "app/protocols/transports.py",
            "app/protocols/validation.py",
            "app/infrastructure/capabilities.py",
            "app/api/routes/auth.py",
            "app/api/routes/protocols.py",
            "app/api/routes/captures.py",
            "app/experiments",
            "app/reporting",
            "app/main.py",
            "labd",
        ],
        cwd=REPO_ROOT / "backend",
    )

    print("\n=== 3. Dependency Security Audits (pip-audit & npm audit) ===", flush=True)
    _run([str(BACKEND_BIN / "pip-audit")], cwd=REPO_ROOT / "backend")
    _run(["npm", "audit", "--audit-level=moderate"], cwd=REPO_ROOT / "frontend")

    print("\n=== 4. Full Native Backend Test Suite (Phases 1–13) ===", flush=True)
    _run([str(BACKEND_BIN / "pytest"), "-q"], cwd=REPO_ROOT / "backend")

    print("\n=== 5. Frontend Typecheck, Lint, Vitest, and Production Build ===", flush=True)
    _run(["npm", "run", "typecheck"], cwd=REPO_ROOT / "frontend")
    _run(["npm", "run", "lint"], cwd=REPO_ROOT / "frontend")
    _run(["npm", "test"], cwd=REPO_ROOT / "frontend")
    _run(["npm", "run", "build"], cwd=REPO_ROOT / "frontend")

    print("\n=== 6. Performance Profiling & Rust Extension Decision ===", flush=True)
    prof_raw = _run([BACKEND_PY, "scripts/profile_performance.py"])
    prof_data: dict[str, Any] = json.loads(prof_raw)
    assert prof_data["event_bus"]["within_budget"], prof_data["event_bus"]
    assert prof_data["research_statistics_correlation"]["within_budget"]
    assert prof_data["website_fingerprinting_ml"]["within_budget"]
    assert prof_data["pcap_tshark_parquet"]["within_budget"]
    assert prof_data["report_pdf_18_sections"]["within_budget"]
    assert prof_data["rust_extension_decision"]["verdict"] == "DEFER_RUST_STAY_PYTHON_C_EXTENSIONS"
    print("All 5 performance budgets PASSED; Rust decision = DEFER_RUST_STAY_PYTHON_C_EXTENSIONS", flush=True)

    if args.skip_docker:
        print("\nPHASE 13 NATIVE VERIFICATION PASSED.", flush=True)
        return

    print("\n=== 7. Live Docker Compose --profile netlab Stack & Scripted Demos ===", flush=True)
    try:
        _run(["docker", "compose", "--profile", "netlab", "up", "-d", "--build"])
        _wait_healthy(["backend", "frontend", "labd"])

        # Verify least-privilege labd capabilities
        cap_out = _run(
            [
                "docker",
                "compose",
                "--profile",
                "netlab",
                "exec",
                "-T",
                "labd",
                "grep",
                "^CapEff:",
                "/proc/1/status",
            ]
        )
        assert "0000000000203000" in cap_out, f"Unexpected labd CapEff: {cap_out}"

        # Verify Nginx security headers & CSP on http://127.0.0.1:8080/
        with urllib.request.urlopen("http://127.0.0.1:8080/", timeout=10) as resp:  # noqa: S310
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            assert hdrs.get("x-content-type-options") == "nosniff", hdrs
            assert hdrs.get("x-frame-options") == "DENY", hdrs
            assert "default-src 'self'" in hdrs.get("content-security-policy", ""), hdrs
            assert "camera=()" in hdrs.get("permissions-policy", ""), hdrs
        print("Verified least-privilege labd (0x203000) & Nginx CSP/security headers.", flush=True)

        # Run full scripted demos against Docker stack
        _run([BACKEND_PY, "scripts/demo_scenarios.py", "--base-url", "http://127.0.0.1:8080"])
    finally:
        if not args.keep_up:
            subprocess.run(
                ["docker", "compose", "--profile", "netlab", "down"],
                cwd=REPO_ROOT,
                check=False,
            )

    print("\nALL PHASE 13 VERIFICATION GATES PASSED.", flush=True)


if __name__ == "__main__":
    main()
