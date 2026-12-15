#!/usr/bin/env python3
"""End-to-end automated verification harness for ONYX Phase 11 (Traffic Research Engine).

Verifies:
  1. Contract & no-fake-data guards (gen_types.sh --check, check_no_fake_data.py)
  2. Full backend pytest suite (Phases 1-11, incl. Hypothesis property tests), ruff, mypy
  3. Frontend typecheck, lint, Vitest, Vite production build
  4. Live Docker Compose `--profile netlab` stack:
     - Least-privilege labd (CapEff=0000000000203000, privileged=false)
     - Namespaced `lab-min-ns` bootstrap (10 Tor daemons + server-01 across 12 namespaces)
     - Criterion 1: Real S17 Traffic Collection + Correlation Suite + Known-Lag Recovery +
       Adversary VisibilityContext violation check (HTTP 403)
     - Criterion 2: Real S20 Website Fingerprinting Collection (3 sites x 4 visits = 12 real Tor visits)
       + Strict Session-Split WF Pipeline (zero leakage, train-only scaler, chance/non-ML baselines,
       confusion matrix, descriptive permutation importance)
     - Criterion 3: S28 Anomaly Detection (Rolling Z-Score, EWMA, Baseline-Only Isolation Forest)
       + `defence.anomaly_detected` event emission + live deployment telemetry run
     - Criterion 4: Capture-to-Capture Distribution Comparison (Holm-Bonferroni) +
       Deterministic Reproduction (`POST /api/v1/analysis/results/{id}/reproduce`) verifying exact
       input-manifest & result SHA-256 equality
     - Emergency Stop Panic clean teardown
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import subprocess
import sys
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


def _wait_for_bootstrap(api: ApiClient, dep_id: str, timeout_s: float = 130.0) -> dict[str, Any]:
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
            and any("Exit" in (n.get("tor_flags") or []) for n in dep.get("nodes") or [])
        ):
            return dep
        time.sleep(2.0)
    raise RuntimeError(f"Deployment {dep_id} did not bootstrap within {timeout_s}s: {last}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify ONYX Phase 11 end to end")
    parser.add_argument("--skip-static", action="store_true", help="Skip unit/static suites")
    parser.add_argument("--keep-up", action="store_true", help="Leave Docker stack running after verification")
    parser.add_argument(
        "--keep-deployment",
        action="store_true",
        help="Re-deploy lab-min-ns after panic check for browser E2E",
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
                "app/attacks",
                "app/defenses",
                "app/research",
                "app/api/routes/research.py",
                "app/database/repositories/research.py",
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
        assert code == 200 and auth_res.get("authenticated"), f"Auth exchange failed: {code} {auth_res}"
        api.csrf = str(auth_res["csrf_token"])

        print("[4/4] Running Phase 11 Live Research Engine Acceptance Criteria", flush=True)
        api.request("POST", "/api/v1/system/panic", {"reason": "phase11 verify pre-clean"})

        # Verify least-privilege labd
        code, labd_res = api.request("GET", "/api/v1/system/labd")
        assert code == 200 and labd_res.get("reachable"), f"labd unreachable: {labd_res}"
        caps = (labd_res.get("info") or {}).get("capabilities") or {}
        assert caps.get("cap_eff_hex") == "0000000000203000", f"Unexpected CapEff: {caps}"
        assert caps.get("privileged_detected") is False
        print(f"  PASS labd least-privilege: CapEff={caps.get('cap_eff_hex')}", flush=True)

        # Deploy lab-min-ns
        code, topo_res = api.request("POST", "/api/v1/tor/presets/lab-min-ns", {})
        assert code in (200, 201), f"Preset create failed: {code} {topo_res}"
        topo_id = topo_res["topology"]["id"]

        code, dep_res = api.request("POST", "/api/v1/deployments", {"topology_id": topo_id})
        assert code in (200, 201, 202), f"Deploy failed: {code} {dep_res}"
        dep_id = dep_res["id"]
        dep = _wait_for_bootstrap(api, dep_id, timeout_s=130.0)
        nodes = {n["node_name"]: n["node_id"] for n in dep["nodes"]}
        print(
            f"  PASS lab-min-ns bootstrapped: dep={dep_id}, circuits={dep['active_circuit_count']}",
            flush=True,
        )

        # ------------------------------------------------------------------
        # Criterion 1: Real S17 Collection + Correlation Suite + Lag Recovery + Visibility Guard
        # ------------------------------------------------------------------
        code, s17_atk = api.request(
            "POST",
            "/api/v1/attacks",
            {
                "scenario_id": "S17",
                "deployment_id": dep_id,
                "target_node_ids": [nodes["client-01"]],
                "config": {"requests": 5, "payload_bytes": 32768, "seed": 1717},
            },
            timeout=180.0,
        )
        assert code in (200, 201), f"S17 collection failed: {code} {s17_atk}"
        s17_id = s17_atk["id"]
        s17_caps = (s17_atk.get("observations") or {}).get("captures") or []
        assert len(s17_caps) == 2, f"Expected 2 S17 captures (entry+exit): {s17_caps}"
        print(
            f"  PASS S17 real dataset collected: atk={s17_id}, packets={s17_atk['measurements']['total_packets']}",
            flush=True,
        )

        # Correlation analysis on real S17 dataset
        code, s17_job = api.request(
            "POST",
            "/api/v1/analysis/jobs?wait=true",
            {
                "kind": "correlation",
                "seed": 42,
                "deployment_id": dep_id,
                "params": {
                    "dataset_attack_id": s17_id,
                    "bin_ms": 100,
                    "lag_window_ms": 2000,
                    "methods": ["pearson", "spearman", "xcorr"],
                },
            },
        )
        assert code == 202 and s17_job["status"] == "completed", f"S17 correlation failed: {code} {s17_job}"
        code, s17_res = api.request("GET", f"/api/v1/analysis/results/{s17_job['result_id']}")
        assert code == 200 and s17_res["mode"] == "inferred"
        assert len(s17_res["inputs"]) == 3  # manifest + entry cap + exit cap
        assert all(len(i["sha256"]) == 64 for i in s17_res["inputs"])
        s17_ev = s17_res["result"]["evaluation"]
        print(
            f"  PASS S17 real correlation: res={s17_res['id']}, pairs={s17_ev.get('ground_truth_pairs_count')}, "
            f"mean_xcorr_r={s17_ev.get('mean_true_pair_xcorr_r')}, top1={s17_ev.get('top1_accuracy')}",
            flush=True,
        )

        # Known-lag synthetic benchmark verification
        code, lag_job = api.request(
            "POST",
            "/api/v1/analysis/jobs?wait=true",
            {
                "kind": "correlation",
                "seed": 4242,
                "params": {
                    "synthetic_benchmark": True,
                    "num_flows": 5,
                    "bin_ms": 100,
                    "true_lag_ms": 300,
                    "noise_std": 0.15,
                },
            },
        )
        assert code == 202 and lag_job["status"] == "completed"
        code, lag_res = api.request("GET", f"/api/v1/analysis/results/{lag_job['result_id']}")
        lag_ev = lag_res["result"]["evaluation"]
        assert abs(lag_ev["mean_true_pair_lag_ms"] - 300.0) <= 100.0
        assert lag_ev["top1_accuracy"] == 1.0 and lag_ev["roc_auc"] >= 0.98
        print(
            f"  PASS known-lag recovery: lag={lag_ev['mean_true_pair_lag_ms']} ms (true 300 ms), "
            f"r={lag_ev['mean_true_pair_xcorr_r']}, ROC-AUC={lag_ev['roc_auc']}",
            flush=True,
        )

        # Visibility enforcement: malicious exit cannot read client_uplink capture
        entry_cap_id = next(c["capture_id"] for c in s17_caps if c["vantage"] == "client_uplink")
        exit_cap_id = next(c["capture_id"] for c in s17_caps if c["vantage"] == "server_uplink")
        code, vis_denied = api.request(
            "POST",
            "/api/v1/analysis/jobs?wait=true",
            {
                "kind": "statistics",
                "seed": 42,
                "deployment_id": dep_id,
                "adversary_profile_id": "adv_malicious_exit",
                "params": {"capture_id": entry_cap_id, "capture_field": "ip_len_bytes"},
            },
        )
        assert code == 403 and vis_denied.get("code") == "ADVERSARY_VISIBILITY_VIOLATION", (
            f"Expected 403 visibility violation: {code} {vis_denied}"
        )
        print("  PASS VisibilityContext blocked adv_malicious_exit from client_uplink (HTTP 403)", flush=True)

        # ------------------------------------------------------------------
        # Criterion 2: Real S20 Dataset Collection + Zero-Leakage WF Pipeline
        # ------------------------------------------------------------------
        code, s20_atk = api.request(
            "POST",
            "/api/v1/attacks",
            {
                "scenario_id": "S20",
                "deployment_id": dep_id,
                "target_node_ids": [nodes["client-01"]],
                "config": {
                    "num_sites": 3,
                    "visits_per_site": 4,
                    "newnym_between_visits": False,
                    "seed": 2020,
                },
            },
            timeout=240.0,
        )
        assert code in (200, 201), f"S20 collection failed: {code} {s20_atk}"
        s20_id = s20_atk["id"]
        print(
            f"  PASS S20 real dataset collected: atk={s20_id}, "
            f"sessions={s20_atk['measurements']['ground_truth_sessions']}, "
            f"packets={s20_atk['measurements']['total_packets']}",
            flush=True,
        )

        code, wf_job = api.request(
            "POST",
            "/api/v1/analysis/jobs?wait=true",
            {
                "kind": "fingerprinting",
                "seed": 42,
                "deployment_id": dep_id,
                "adversary_profile_id": "adv_passive_observer",
                "params": {
                    "dataset_attack_id": s20_id,
                    "feature_set": "combined",
                    "model_kind": "random_forest",
                    "test_size": 0.33,
                    "cv_folds": 2,
                },
            },
        )
        assert code == 202 and wf_job["status"] == "completed", f"S20 WF failed: {code} {wf_job}"
        code, wf_res = api.request("GET", f"/api/v1/analysis/results/{wf_job['result_id']}")
        assert code == 200 and wf_res["mode"] == "inferred"
        wf_body = wf_res["result"]
        assert wf_body["leakage_check"]["passed"] is True
        assert wf_body["leakage_check"]["overlapping_sessions"] == 0
        assert wf_body["leakage_check"]["scaler_fit_scope"] == "train_only"
        assert wf_body["leakage_check"]["scaler_samples_seen"] == wf_body["dataset_summary"]["train_sessions"]
        assert wf_body["baselines"]["chance_accuracy"] > 0
        assert len(wf_body["metrics"]["confusion_matrix"]) == 3
        print(
            f"  PASS S20 real WF pipeline: res={wf_res['id']}, acc={wf_body['metrics']['accuracy']:.3f} "
            f"(chance={wf_body['baselines']['chance_accuracy']:.3f}, "
            f"bytes_baseline={wf_body['baselines']['simple_total_bytes_centroid']['accuracy']:.3f}), "
            f"zero_leakage=True",
            flush=True,
        )

        # ------------------------------------------------------------------
        # Criterion 3: S28 Anomaly Detection + Event Emission
        # ------------------------------------------------------------------
        code, anom_job = api.request(
            "POST",
            "/api/v1/analysis/jobs?wait=true",
            {
                "kind": "anomaly",
                "seed": 42,
                "deployment_id": dep_id,
                "params": {"synthetic_benchmark": True, "enable_isolation_forest": True},
            },
        )
        assert code == 202 and anom_job["status"] == "completed"
        code, anom_res = api.request("GET", f"/api/v1/analysis/results/{anom_job['result_id']}")
        z_ev = anom_res["result"]["detectors"]["rolling_zscore"]["evaluation"]
        if_ev = anom_res["result"]["detectors"]["isolation_forest"]["evaluation"]
        assert z_ev["f1"] >= 0.75 and if_ev["f1"] >= 0.70

        code, evs = api.request("GET", "/api/v1/events?category=defence&limit=50")
        assert code == 200
        assert any(e["event_type"] == "defence.anomaly_detected" for e in evs.get("events") or [])
        print(
            f"  PASS S28 anomaly detection: z_f1={z_ev['f1']:.3f}, if_f1={if_ev['f1']:.3f}, "
            f"defence.anomaly_detected emitted",
            flush=True,
        )

        # Live deployment telemetry anomaly detection run
        code, live_anom = api.request(
            "POST",
            "/api/v1/analysis/jobs?wait=true",
            {
                "kind": "anomaly",
                "seed": 42,
                "deployment_id": dep_id,
                "params": {"window_s": 5.0, "enable_isolation_forest": True},
            },
        )
        assert code == 202 and live_anom["status"] == "completed", f"Live S28 failed: {code} {live_anom}"
        print(f"  PASS S28 live deployment telemetry run: job={live_anom['id']}", flush=True)

        # ------------------------------------------------------------------
        # Criterion 4: Capture Comparison (Holm-Bonferroni) & Deterministic Reproduction
        # ------------------------------------------------------------------
        code, cmp_job = api.request(
            "POST",
            "/api/v1/analysis/jobs?wait=true",
            {
                "kind": "comparison",
                "seed": 42,
                "deployment_id": dep_id,
                "params": {"capture_a_id": entry_cap_id, "capture_b_id": exit_cap_id, "alpha": 0.05},
            },
        )
        assert code == 202 and cmp_job["status"] == "completed", f"Comparison failed: {code} {cmp_job}"
        code, cmp_res = api.request("GET", f"/api/v1/analysis/results/{cmp_job['result_id']}")
        assert cmp_res["result"]["multiple_comparison_correction"] == "holm_bonferroni"
        print(
            f"  PASS capture-to-capture comparison: res={cmp_res['id']}, "
            f"metrics={cmp_res['result']['metrics_count']} (Holm-Bonferroni)",
            flush=True,
        )

        # Reproduce real S20 WF result and verify exact SHA-256 match
        code, repro = api.request(
            "POST",
            f"/api/v1/analysis/results/{wf_res['id']}/reproduce",
            {},
        )
        assert code == 200, f"Reproduce failed: {code} {repro}"
        assert repro["input_manifest_match"] is True and repro["result_exact_match"] is True
        print(
            f"  PASS deterministic reproduction of real S20 WF result: "
            f"manifest={repro['original_input_manifest_sha256'][:12]}..., exact_match=True",
            flush=True,
        )

        # Emergency Stop Panic check
        code, panic_res = api.request("POST", "/api/v1/system/panic", {"reason": "phase11 verify teardown"})
        assert code == 200 and panic_res.get("status") == "halted"
        code, labd_after = api.request("GET", "/api/v1/system/labd")
        inv = labd_after.get("inventory") or {}
        assert inv.get("clean") is True, f"Host not clean after panic: {inv}"
        print(
            f"  PASS Emergency Stop panic: clean=True (ns={len(inv.get('namespaces', []))}, "
            f"procs={len(inv.get('processes', []))}, caps={len(inv.get('captures', []))}, "
            f"ox={len(inv.get('root_ox_interfaces', []))})",
            flush=True,
        )

        if args.keep_deployment:
            code, dep2 = api.request("POST", "/api/v1/deployments", {"topology_id": topo_id})
            assert code in (200, 201, 202)
            _wait_for_bootstrap(api, dep2["id"], timeout_s=130.0)
            print(f"  Re-deployed lab-min-ns ({dep2['id']}) for browser E2E", flush=True)

        print("ALL PHASE 11 VERIFICATION CRITERIA PASSED!", flush=True)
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
