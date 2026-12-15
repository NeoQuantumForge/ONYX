#!/usr/bin/env python3
"""Repeatable scripted end-to-end research demos for ONYX (Phase 13 / Spec §36).

Executes four curated demonstrations against a live ONYX instance (Docker `--profile netlab`
on http://127.0.0.1:8080 by default, or native backend via `--base-url`):
  Demo 1 — S02 Private Tor Circuit Construction + Recorded Playback
  Demo 2 — S06 Kernel tc/netem +100ms Latency Emulation + 18-Section PDF/JSON/CSV Report + PCAP Bundle
  Demo 3 — Security Boundary, Sybil Monte Carlo Model, and WebTunnel Offline Lab-CA PKI
  Demo 4 — Research Analytics (Known-Lag Cross-Correlation) + Clean Emergency Stop Panic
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


class DemoClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.host_header = self.base_url.split("://", 1)[1]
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
    ) -> tuple[int, dict[str, Any], dict[str, str]]:
        url = f"{self.base_url}{path}"
        headers = {
            "Accept": "application/json",
            "Origin": self.base_url,
            "Host": self.host_header,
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
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return resp.status, (json.loads(raw) if raw else {}), hdrs
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            hdrs = {k.lower(): v for k, v in exc.headers.items()}
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                parsed = {"raw": raw}
            return exc.code, parsed, hdrs

    def download(self, path: str, *, timeout: float = 120.0) -> tuple[int, bytes, dict[str, str]]:
        url = f"{self.base_url}{path}"
        headers = {"Origin": self.base_url, "Host": self.host_header}
        req = urllib.request.Request(url, headers=headers, method="GET")
        with self.opener.open(req, timeout=timeout) as resp:  # noqa: S310
            return resp.status, resp.read(), {k.lower(): v for k, v in resp.headers.items()}


def _resolve_bootstrap_token(token_arg: str | None, docker_mode: bool) -> str:
    if token_arg:
        return token_arg.strip()
    if docker_mode:
        proc = subprocess.run(
            ["docker", "compose", "exec", "-T", "backend", "python", "-m", "app.cli", "token"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        return proc.stdout.strip().splitlines()[-1].strip()
    proc = subprocess.run(
        [str(REPO_ROOT / "backend" / ".venv" / "bin" / "python"), "-m", "app.cli", "token"],
        cwd=REPO_ROOT / "backend",
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip().splitlines()[-1].strip()


def _wait_run(api: DemoClient, run_id: str, timeout_s: float = 240.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        code, run, _ = api.request("GET", f"/api/v1/runs/{run_id}")
        assert code == 200, f"GET run failed: {code} {run}"
        if run["status"] in ("completed", "completed_with_cleanup_errors", "failed", "refused", "stopped"):
            return run
        time.sleep(1.5)
    raise RuntimeError(f"Run {run_id} did not finish within {timeout_s}s")


def run_demos(*, base_url: str, token: str | None, docker_mode: bool) -> dict[str, Any]:
    api = DemoClient(base_url)
    summary: dict[str, Any] = {"base_url": base_url, "demos": {}}

    # Authenticate & verify security headers
    code, health, hdrs = api.request("GET", "/api/v1/system/health")
    assert code == 200 and health["status"] == "ok", f"Health failed: {code} {health}"
    assert hdrs.get("x-content-type-options") == "nosniff", f"Missing nosniff: {hdrs}"
    assert hdrs.get("x-frame-options") == "DENY", f"Missing X-Frame-Options: {hdrs}"

    raw_token = _resolve_bootstrap_token(token, docker_mode)
    code, ex, ex_hdrs = api.request("POST", "/api/v1/auth/exchange", {"token": raw_token})
    assert code == 200 and ex.get("authenticated"), f"Auth exchange failed: {code} {ex}"
    assert ex_hdrs.get("cache-control") == "no-store", f"Expected Cache-Control: no-store, got {ex_hdrs}"
    api.csrf = ex["csrf_token"]

    code, caps, _ = api.request("GET", "/api/v1/system/capabilities")
    assert code == 200
    labd_ok = bool(caps.get("labd_reachable"))
    summary["labd_reachable"] = labd_ok

    # Switch to Research profile so ML & full experiments are admitted
    code, _, _ = api.request("PUT", "/api/v1/system/profile", {"profile": "research"})
    assert code == 200

    # --- DEMO 1: S02 Normal Operation (Private Tor Circuit Construction + Playback) ---
    print("[Demo 1] S02 Private Tor Circuit Construction + Recorded Playback...", flush=True)
    code, s02_exp, _ = api.request(
        "POST",
        "/api/v1/experiments/from-template",
        {
            "scenario_ref": "S02",
            "name": "Phase13 Demo — S02 Circuit Construction",
            "repetitions": 1,
            "seed": 1302,
            "phase_duration_override_s": 8,
        },
    )
    assert code == 201, f"S02 create failed: {code} {s02_exp}"
    code, s02_batch, _ = api.request(
        "POST", f"/api/v1/experiments/{s02_exp['id']}/runs", {"repetitions": 1}
    )
    assert code == 202, f"S02 start failed: {code} {s02_batch}"
    s02_run_id = s02_batch["runs"][0]["id"]
    s02_run = _wait_run(api, s02_run_id, timeout_s=240.0)
    assert s02_run["status"] == "completed", f"S02 run failed: {s02_run}"
    assert s02_run["cleanup_status"] == "ok", f"S02 cleanup error: {s02_run}"

    code, pb, _ = api.request("GET", f"/api/v1/runs/{s02_run_id}/playback")
    assert code == 200 and len(pb["events"]) >= 3, f"Playback invalid: {pb}"
    summary["demos"]["demo1_s02_tor_playback"] = {
        "experiment_id": s02_exp["id"],
        "run_id": s02_run_id,
        "status": s02_run["status"],
        "cleanup_status": s02_run["cleanup_status"],
        "seed": s02_run["seed"],
        "playback_events": len(pb["events"]),
        "playback_measurements": len(pb["measurements"]),
    }
    print(f"  OK: {s02_run_id} completed ({len(pb['events'])} playback events)", flush=True)

    # --- DEMO 2: S06 Network Emulation (+100ms tc netem) + 18-Section PDF/JSON/CSV + PCAP Bundle ---
    if labd_ok:
        print("[Demo 2] S06 Kernel +100ms Netem Emulation + 18-Section Reports...", flush=True)
        code, s06_exp, _ = api.request(
            "POST",
            "/api/v1/experiments/from-template",
            {
                "scenario_ref": "S06",
                "name": "Phase13 Demo — S06 High Latency (+100ms)",
                "repetitions": 1,
                "seed": 1306,
                "phase_duration_override_s": 8,
            },
        )
        assert code == 201, f"S06 create failed: {code} {s06_exp}"
        code, s06_batch, _ = api.request(
            "POST", f"/api/v1/experiments/{s06_exp['id']}/runs", {"repetitions": 1}
        )
        assert code == 202, f"S06 start failed: {code} {s06_batch}"
        s06_run_id = s06_batch["runs"][0]["id"]
        s06_run = _wait_run(api, s06_run_id, timeout_s=240.0)
        assert s06_run["status"] == "completed", f"S06 run failed: {s06_run}"
        assert s06_run["cleanup_status"] == "ok", f"S06 cleanup error: {s06_run}"

        code, meas, _ = api.request("GET", f"/api/v1/runs/{s06_run_id}/measurements?metric=rtt_ms")
        assert code == 200
        by_phase: dict[str, list[float]] = {}
        for m in meas["measurements"]:
            by_phase.setdefault(str(m.get("phase")), []).append(float(m["value"]))
        base_rtt = sum(by_phase.get("baseline", [0.0])) / max(1, len(by_phase.get("baseline", [])))
        cond_key = next((k for k in by_phase if k not in ("baseline", "restore")), "high_latency")
        cond_rtt = sum(by_phase.get(cond_key, [0.0])) / max(1, len(by_phase.get(cond_key, [])))
        delta_ms = round(cond_rtt - base_rtt, 2)
        assert 85.0 <= delta_ms <= 125.0, f"Unexpected netem delta: {delta_ms}ms ({by_phase})"

        # Generate 18-section PDF, JSON, CSV + PCAP ZIP bundle
        report_ids: dict[str, str] = {}
        for fmt in ("pdf", "json", "csv"):
            code, rep, _ = api.request(
                "POST",
                "/api/v1/reports?wait=true",
                {
                    "run_ids": [s06_run_id],
                    "format": fmt,
                    "title": f"Phase 13 Demo S06 Report ({fmt.upper()})",
                },
            )
            assert code == 202 and rep["status"] == "completed", f"Report {fmt} failed: {rep}"
            report_ids[fmt] = rep["id"]

        st_pdf, pdf_bytes, pdf_hdrs = api.download(f"/api/v1/reports/{report_ids['pdf']}/download")
        assert st_pdf == 200 and pdf_hdrs.get("x-onyx-artifact-sha256")
        reader = PdfReader(io.BytesIO(pdf_bytes))
        pdf_text = "\n".join(p.extract_text() or "" for p in reader.pages)
        for sec in REPORT_SECTIONS_SPEC:
            assert sec["title"] in pdf_text, f"Missing PDF section: {sec['title']}"

        st_json, json_bytes, _ = api.download(f"/api/v1/reports/{report_ids['json']}/download")
        assert st_json == 200
        validate_report_json(json.loads(json_bytes.decode("utf-8")))

        st_csv, csv_bytes, _ = api.download(f"/api/v1/reports/{report_ids['csv']}/download")
        assert st_csv == 200
        validate_report_csv(csv_bytes.decode("utf-8"))

        st_zip, zip_bytes, _ = api.download(f"/api/v1/reports/{report_ids['pdf']}/pcap-bundle")
        assert st_zip == 200
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            assert "MANIFEST.json" in zf.namelist()

        summary["demos"]["demo2_s06_emulation_and_reports"] = {
            "experiment_id": s06_exp["id"],
            "run_id": s06_run_id,
            "baseline_rtt_ms": round(base_rtt, 2),
            "emulated_rtt_ms": round(cond_rtt, 2),
            "delta_ms": delta_ms,
            "pdf_pages": len(reader.pages),
            "pdf_bytes": len(pdf_bytes),
            "report_ids": report_ids,
        }
        print(
            f"  OK: {s06_run_id} RTT {base_rtt:.2f} -> {cond_rtt:.2f} ms (+{delta_ms:.2f} ms), "
            f"{len(reader.pages)}-page 18-section PDF verified",
            flush=True,
        )
    else:
        summary["demos"]["demo2_s06_emulation_and_reports"] = {
            "skipped": True,
            "reason": "labd not reachable in unprivileged mode",
        }

    # --- DEMO 3: Sybil Monte Carlo + WebTunnel Lab-CA PKI + Security Containment ---
    print("[Demo 3] Sybil Monte Carlo + WebTunnel Lab-CA PKI + Containment...", flush=True)
    code, sybil, _ = api.request(
        "POST",
        "/api/v1/models/sybil",
        {
            "network_size": 500,
            "malicious_guard_share": 0.15,
            "malicious_exit_share": 0.15,
            "trials": 2000,
            "seed": 42,
        },
    )
    assert code == 200 and sybil["mode"] == "simulated", f"Sybil model failed: {code} {sybil}"

    code, wt_plan, _ = api.request(
        "POST",
        "/api/v1/protocols/webtunnel/plan",
        {"bridge_ip": "10.66.0.99", "https_port": 8443, "backend_port": 15000, "provision_pki": True},
    )
    assert code == 200 and wt_plan["leaf_cert_verified"] is True, f"WebTunnel plan failed: {wt_plan}"

    code, wt_pub, _ = api.request(
        "POST",
        "/api/v1/protocols/webtunnel/plan",
        {"bridge_ip": "8.8.8.8", "https_port": 8443, "backend_port": 15000},
    )
    assert code == 422 and wt_pub.get("code") == "PUBLIC_ADDRESS_FORBIDDEN"

    summary["demos"]["demo3_sybil_and_webtunnel"] = {
        "sybil_mode": sybil["mode"],
        "sybil_mc_prob": sybil.get("monte_carlo", {}).get("p_both_guard_and_exit"),
        "webtunnel_ca_verified": wt_plan["leaf_cert_verified"],
        "webtunnel_fronting_proxy_ready": wt_plan["fronting_proxy_ready"],
        "webtunnel_live_deployable": wt_plan["live_deployable"],
        "public_ip_rejected": True,
    }
    print("  OK: Sybil MC + WebTunnel Lab-CA PKI + public IP containment verified", flush=True)

    # --- DEMO 4: Research Synthetic Lag Correlation + Emergency Stop Panic ---
    print("[Demo 4] Research Correlation Lag Recovery + Emergency Stop Panic...", flush=True)
    code, corr_job, _ = api.request(
        "POST",
        "/api/v1/analysis/jobs",
        {
            "kind": "correlation",
            "params": {
                "synthetic_benchmark": True,
                "num_flows": 3,
                "duration_s": 10.0,
                "bin_ms": 100.0,
                "true_lag_ms": 300.0,
                "noise_std": 0.15,
            },
            "seed": 42,
        },
    )
    assert code in (200, 201, 202), f"Correlation job failed: {code} {corr_job}"
    job_id = corr_job["id"]
    deadline = time.monotonic() + 30.0
    corr_result_id = corr_job.get("result_id")
    while not corr_result_id and time.monotonic() < deadline:
        c2, job_state, _ = api.request("GET", f"/api/v1/analysis/jobs/{job_id}")
        assert c2 == 200
        if job_state["status"] == "completed":
            corr_result_id = job_state["result_id"]
            break
        if job_state["status"] == "failed":
            raise RuntimeError(f"Correlation job failed: {job_state}")
        time.sleep(0.5)
    assert corr_result_id, "Correlation job timed out"
    code, corr_res, _ = api.request("GET", f"/api/v1/analysis/results/{corr_result_id}")
    assert code == 200 and corr_res["mode"] == "inferred"

    code, panic, _ = api.request("POST", "/api/v1/system/panic", {"reason": "Phase 13 demo cleanup"})
    assert code == 200 and panic["status"] == "halted", f"Panic failed: {code} {panic}"

    inv_clean = True
    if labd_ok:
        code, labd_status, _ = api.request("GET", "/api/v1/system/labd")
        assert code == 200 and labd_status["reachable"]
        inv = labd_status.get("inventory") or {}
        inv_clean = (
            len(inv.get("namespaces", [])) == 0
            and len(inv.get("processes", [])) == 0
            and len(inv.get("captures", [])) == 0
        )
        assert inv_clean, f"Leftover labd resources after panic: {inv}"

    summary["demos"]["demo4_research_and_panic"] = {
        "correlation_result_id": corr_result_id,
        "correlation_mode": corr_res["mode"],
        "panic_status": panic["status"],
        "labd_inventory_clean": inv_clean,
    }
    print("  OK: Correlation inferred result + clean panic teardown verified", flush=True)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ONYX Phase 13 end-to-end scripted demos.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--token", default=None)
    parser.add_argument("--native", action="store_true", help="Resolve token from native backend venv")
    args = parser.parse_args()
    result = run_demos(base_url=args.base_url, token=args.token, docker_mode=not args.native)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
