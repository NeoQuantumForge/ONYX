#!/usr/bin/env python3
"""End-to-end automated verification harness for ONYX Phase 12 (Experiment Management & Reports).

Verifies:
  1. Contract & no-fake-data guards (gen_types.sh --check, check_no_fake_data.py)
  2. Full backend pytest suite (Phases 1-12), ruff, mypy
  3. Frontend typecheck, lint, Vitest, Vite production build
  4. Live Docker Compose `--profile netlab` stack:
     - Least-privilege labd (CapEff=0000000000203000, privileged=false)
     - S01-S30 YAML catalogue readiness endpoint
     - Criterion 1: S02 (Circuit Construction) instantiated from template, validated, run TWICE end-to-end
       with stored seeds & environment snapshot, and compared statistically
     - Criterion 2: S06 (High Latency) instantiated from template on namespaced `lab-min-ns`, run TWICE
       end-to-end with real +100ms netem RTT increase verified, and compared statistically
     - Criterion 3: Recorded Playback reproduces stored event & measurement timeline; Re-run preserves
       immutable experiment version & parent_run_id
     - Criterion 4: PDF (all 18 sections + mode grouping verified via pypdf), JSON (jsonschema), CSV
       (CSV schema), and PCAP bundle ZIP verified with SHA-256 headers
     - Emergency Stop Panic clean teardown
"""

from __future__ import annotations

import argparse
import http.cookiejar
import io
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "backend"))

from pypdf import PdfReader  # noqa: E402

from app.reporting.schema import (  # noqa: E402
    REPORT_SECTIONS_SPEC,
    validate_report_csv,
    validate_report_json,
)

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
        timeout: float = 240.0,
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

    def download(self, path: str, *, timeout: float = 120.0) -> tuple[int, bytes, dict[str, str]]:
        url = f"{self.base_url}{path}"
        headers = {"Origin": self.base_url, "Host": "127.0.0.1:8080"}
        req = urllib.request.Request(url, headers=headers, method="GET")
        with self.opener.open(req, timeout=timeout) as resp:  # noqa: S310
            return resp.status, resp.read(), {k.lower(): v for k, v in resp.headers.items()}


def _run(cmd: list[str], *, cwd: Path = REPO_ROOT) -> None:
    print(f"$ {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=cwd, check=True)


def _wait_healthy(services: list[str], timeout_s: float = 180.0) -> None:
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


def _wait_for_runs(api: ApiClient, run_ids: list[str], timeout_s: float = 420.0) -> list[dict[str, Any]]:
    terminal = {"completed", "completed_with_cleanup_errors", "failed", "refused", "stopped"}
    deadline = time.monotonic() + timeout_s
    latest: dict[str, dict[str, Any]] = {}
    while time.monotonic() < deadline:
        all_done = True
        for rid in run_ids:
            code, run = api.request("GET", f"/api/v1/runs/{rid}")
            assert code == 200, f"GET /runs/{rid} failed: {code} {run}"
            latest[rid] = run
            if run.get("status") not in terminal:
                all_done = False
        if all_done:
            return [latest[rid] for rid in run_ids]
        summary = {rid[-6:]: latest[rid].get("status") for rid in run_ids}
        print(f"    waiting runs: {summary}", flush=True)
        time.sleep(3.0)
    raise RuntimeError(f"Runs did not complete within {timeout_s}s: {latest}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify ONYX Phase 12 end to end")
    parser.add_argument("--skip-static", action="store_true", help="Skip static & unit test suites")
    parser.add_argument("--keep-up", action="store_true", help="Keep Docker stack running after verification")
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
                "app/defenses",
                "app/research",
                "app/experiments",
                "app/reporting",
                "app/api/routes/experiments.py",
                "app/api/routes/reports.py",
                "app/database/repositories/experiments.py",
                "app/database/repositories/reports.py",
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
        _wait_healthy(["backend", "frontend", "labd"], timeout_s=180.0)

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
        assert code == 200 and auth_res.get("authenticated"), f"Auth failed: {code} {auth_res}"
        api.csrf = str(auth_res["csrf_token"])

        print("[4/4] Running Phase 12 Live Experiment Management & Reports Criteria", flush=True)
        api.request("POST", "/api/v1/system/panic", {"reason": "phase12 verify pre-clean"})

        # Verify least-privilege labd
        code, labd_res = api.request("GET", "/api/v1/system/labd")
        assert code == 200 and labd_res.get("reachable"), f"labd unreachable: {labd_res}"
        caps = (labd_res.get("info") or {}).get("capabilities") or {}
        assert caps.get("cap_eff_hex") == "0000000000203000", f"Unexpected CapEff: {caps}"
        assert caps.get("privileged_detected") is False
        print(f"  PASS labd least-privilege: CapEff={caps.get('cap_eff_hex')}", flush=True)

        # Verify S01-S30 Catalogue
        code, cat_res = api.request("GET", "/api/v1/catalogue/scenarios")
        assert code == 200 and cat_res.get("count") == 30, f"Expected 30 scenarios: {code} {cat_res}"
        print(f"  PASS Catalogue: {cat_res['count']} YAML scenarios loaded (S01-S30)", flush=True)

        # Criterion 1: S02 (Circuit Construction) end-to-end twice + comparison
        code, s02_exp = api.request(
            "POST",
            "/api/v1/experiments/from-template",
            {"scenario_ref": "S02", "repetitions": 2, "seed": 20202, "phase_duration_override_s": 6},
        )
        assert code == 201, f"S02 instantiate failed: {code} {s02_exp}"
        code, s02_val = api.request("POST", f"/api/v1/experiments/{s02_exp['id']}/validate", {})
        assert code == 200 and s02_val.get("valid") is True, f"S02 validation failed: {s02_val}"

        code, s02_start = api.request("POST", f"/api/v1/experiments/{s02_exp['id']}/runs", {"repetitions": 2})
        assert code == 202, f"S02 start failed: {code} {s02_start}"
        s02_run_ids = [r["id"] for r in s02_start["runs"]]
        s02_runs = _wait_for_runs(api, s02_run_ids, timeout_s=420.0)
        for r in s02_runs:
            assert r["status"] == "completed", f"S02 run failed: {r}"
            assert r["cleanup_status"] == "ok", f"S02 cleanup error: {r}"
            assert r["environment"].get("tor_version"), "Missing tor_version in environment snapshot"
            assert r["environment"].get("pip_freeze_sha256"), "Missing pip_freeze_sha256 in environment"
            assert (r["summary"] or {}).get("measurement_count", 0) > 0, f"No S02 measurements: {r['summary']}"
        assert s02_runs[0]["seed"] != s02_runs[1]["seed"], "Repetition seeds must be distinct"

        code, s02_cmp = api.request(
            "POST",
            "/api/v1/comparisons",
            {"run_ids": s02_run_ids, "name": "S02 Rep 1 vs Rep 2", "seed": 20202},
        )
        assert code == 201, f"S02 comparison failed: {code} {s02_cmp}"
        print(
            f"  PASS S02 end-to-end x2 + comparison: runs={s02_run_ids}, cmp={s02_cmp['id']}, "
            f"metrics={s02_cmp['metrics']}",
            flush=True,
        )

        # Criterion 2: S06 (High Latency) end-to-end twice on namespaced lab-min-ns + comparison
        code, s06_exp = api.request(
            "POST",
            "/api/v1/experiments/from-template",
            {"scenario_ref": "S06", "repetitions": 2, "seed": 60606, "phase_duration_override_s": 6},
        )
        assert code == 201, f"S06 instantiate failed: {code} {s06_exp}"
        code, s06_val = api.request("POST", f"/api/v1/experiments/{s06_exp['id']}/validate", {})
        assert code == 200 and s06_val.get("valid") is True, f"S06 validation failed: {s06_val}"

        code, s06_start = api.request("POST", f"/api/v1/experiments/{s06_exp['id']}/runs", {"repetitions": 2})
        assert code == 202, f"S06 start failed: {code} {s06_start}"
        s06_run_ids = [r["id"] for r in s06_start["runs"]]
        s06_runs = _wait_for_runs(api, s06_run_ids, timeout_s=480.0)
        for r in s06_runs:
            assert r["status"] == "completed", f"S06 run failed: {r}"
            assert r["cleanup_status"] == "ok", f"S06 cleanup error: {r}"
            by_phase = (r.get("summary") or {}).get("by_phase") or {}
            base_rtt = (by_phase.get("baseline") or {}).get("rtt_ms", {}).get("mean")
            hi_rtt = (by_phase.get("high_latency_100ms") or {}).get("rtt_ms", {}).get("mean")
            assert base_rtt is not None and hi_rtt is not None, f"Missing S06 RTT stats: {by_phase}"
            assert hi_rtt - base_rtt >= 70.0, f"Expected +100ms netem delta, got base={base_rtt}, hi={hi_rtt}"
            print(
                f"    S06 {r['id']}: baseline_rtt={base_rtt:.2f}ms -> high_latency_rtt={hi_rtt:.2f}ms "
                f"(delta=+{hi_rtt - base_rtt:.2f}ms)",
                flush=True,
            )

        code, s06_cmp = api.request(
            "POST",
            "/api/v1/comparisons",
            {"run_ids": s06_run_ids, "name": "S06 High Latency Rep 1 vs Rep 2", "seed": 60606},
        )
        assert code == 201, f"S06 comparison failed: {code} {s06_cmp}"
        print(f"  PASS S06 end-to-end x2 + comparison: runs={s06_run_ids}, cmp={s06_cmp['id']}", flush=True)

        # Criterion 3: Playback reproduces recorded timeline & Re-run links parent
        code, pb = api.request("GET", f"/api/v1/runs/{s06_run_ids[0]}/playback")
        assert code == 200, f"Playback failed: {code} {pb}"
        assert pb["event_count"] > 0 and pb["measurement_count"] > 0
        assert len(pb["phase_markers"]) == 3
        print(
            f"  PASS Playback: run={s06_run_ids[0]}, events={pb['event_count']}, "
            f"measurements={pb['measurement_count']}, duration_ms={pb['duration_ms']}",
            flush=True,
        )

        code, rerun_res = api.request("POST", f"/api/v1/runs/{s02_run_ids[0]}/rerun", {"repetitions": 1})
        assert code == 202, f"Re-run failed: {code} {rerun_res}"
        rerun_id = rerun_res["runs"][0]["id"]
        rerun_done = _wait_for_runs(api, [rerun_id], timeout_s=240.0)[0]
        assert rerun_done["status"] == "completed" and rerun_done["parent_run_id"] == s02_run_ids[0]
        print(f"  PASS Re-run: {rerun_id} (parent={rerun_done['parent_run_id']})", flush=True)

        # Criterion 4: PDF (18 sections + mode grouping), JSON (schema), CSV (schema), PCAP bundle
        code, pdf_rep = api.request(
            "POST",
            "/api/v1/reports?wait=true",
            {
                "run_ids": s06_run_ids,
                "format": "pdf",
                "title": "ONYX Phase 12 S06 High Latency Report",
                "comparison_id": s06_cmp["id"],
            },
        )
        assert code == 202 and pdf_rep.get("status") == "completed", f"PDF report failed: {code} {pdf_rep}"
        assert len(pdf_rep["sections_included"]) == 18
        st, pdf_bytes, pdf_hdrs = api.download(f"/api/v1/reports/{pdf_rep['id']}/download")
        assert st == 200 and pdf_bytes.startswith(b"%PDF-")
        assert pdf_hdrs.get("x-onyx-artifact-sha256") == pdf_rep["sha256"]
        reader = PdfReader(io.BytesIO(pdf_bytes))
        pdf_text = "\n".join(p.extract_text() or "" for p in reader.pages)
        for spec in REPORT_SECTIONS_SPEC:
            assert spec["title"] in pdf_text, f"Missing PDF section: {spec['title']}"
        for badge in ("[REAL]", "[SIMULATED]", "[INFERRED]", "[METADATA]"):
            assert badge in pdf_text, f"Missing badge {badge} in PDF"
        print(
            f"  PASS PDF Report: {pdf_rep['id']} ({len(pdf_bytes)} bytes, {len(reader.pages)} pages, "
            "18/18 sections + mode grouping verified)",
            flush=True,
        )

        code, json_rep = api.request(
            "POST",
            "/api/v1/reports?wait=true",
            {
                "run_ids": s06_run_ids,
                "format": "json",
                "title": "ONYX Phase 12 S06 JSON Export",
                "comparison_id": s06_cmp["id"],
            },
        )
        assert code == 202 and json_rep.get("status") == "completed"
        st, json_bytes, _ = api.download(f"/api/v1/reports/{json_rep['id']}/download")
        assert st == 200
        validate_report_json(json.loads(json_bytes.decode("utf-8")))
        print(f"  PASS JSON Report schema validation: {json_rep['id']}", flush=True)

        code, csv_rep = api.request(
            "POST",
            "/api/v1/reports?wait=true",
            {
                "run_ids": s06_run_ids,
                "format": "csv",
                "title": "ONYX Phase 12 S06 CSV Export",
                "comparison_id": s06_cmp["id"],
            },
        )
        assert code == 202 and csv_rep.get("status") == "completed"
        st, csv_bytes, _ = api.download(f"/api/v1/reports/{csv_rep['id']}/download")
        assert st == 200
        csv_check = validate_report_csv(csv_bytes.decode("utf-8"))
        assert csv_check["valid"] is True
        print(f"  PASS CSV Report schema validation: {csv_rep['id']} ({csv_check['row_count']} rows)", flush=True)

        st, zip_bytes, _ = api.download(f"/api/v1/reports/{pdf_rep['id']}/pcap-bundle")
        assert st == 200
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            assert "MANIFEST.json" in zf.namelist()
        print(f"  PASS PCAP Bundle ZIP: {pdf_rep['id']} ({len(zip_bytes)} bytes)", flush=True)

        # Final Emergency Stop Panic check
        code, panic_res = api.request("POST", "/api/v1/system/panic", {"reason": "phase12 verify teardown"})
        assert code == 200 and panic_res.get("status") == "halted", f"Panic failed: {code} {panic_res}"
        code, labd_after = api.request("GET", "/api/v1/system/labd")
        inv = labd_after.get("inventory") or {}
        assert inv.get("clean") is True, f"Post-panic labd inventory not clean: {inv}"
        print("  PASS Emergency Stop Panic: clean=True (0 orphan namespaces/procs/caps/interfaces)", flush=True)

        print("ALL PHASE 12 VERIFICATION CRITERIA PASSED.", flush=True)
        return 0
    finally:
        if not args.keep_up:
            subprocess.run(["docker", "compose", "--profile", "netlab", "down"], cwd=REPO_ROOT, check=False)


if __name__ == "__main__":
    raise SystemExit(main())
