"""Phase 11 Research Engine tests: Hypothesis property tests, correlation lag recovery,
WF session-split zero-leakage, S28 anomaly detection, visibility enforcement, and reproducibility.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from scipy import stats as scipy_stats

from app.core.config import Settings
from app.main import create_app
from app.research.anomaly_detection import (
    generate_synthetic_anomaly_windows,
    run_anomaly_detection,
)
from app.research.comparison import run_multi_metric_comparison
from app.research.correlation import (
    generate_synthetic_correlation_benchmark,
    run_correlation_analysis,
)
from app.research.fingerprinting import (
    VisitSessionTrace,
    run_fingerprinting_pipeline,
)
from app.research.statistics import (
    base_rate_precision,
    bootstrap_ci,
    cliffs_delta,
    cohens_d,
    compare_distributions,
    cusum_changepoints,
    descriptive_stats,
    holm_bonferroni,
    normalized_cross_correlation,
    pearson_with_ci,
    recovery_time_summary,
    spearman_with_ci,
    t_confidence_interval,
    wilson_score_ci,
)

FIXTURE_PCAP = Path(__file__).parent / "fixtures" / "real_tor_client_uplink.pcapng"


# ---------------------------------------------------------------------------
# 1. Hypothesis Property Tests Against SciPy / NumPy Reference Values
# ---------------------------------------------------------------------------


@given(
    xs=st.lists(
        st.floats(min_value=-1e4, max_value=1e4, allow_nan=False, allow_infinity=False),
        min_size=5,
        max_size=40,
    )
)
@settings(max_examples=35, deadline=None)
def test_property_descriptive_stats_matches_numpy_and_scipy(xs: list[float]) -> None:
    arr = np.asarray(xs, dtype=np.float64)
    res = descriptive_stats(xs, seed=42, n_resamples=300)

    assert res["n"] == len(xs)
    assert res["missing_count"] == 0
    assert math.isclose(res["mean"], float(np.mean(arr)), rel_tol=1e-5, abs_tol=1e-5)
    assert math.isclose(res["median"], float(np.median(arr)), rel_tol=1e-5, abs_tol=1e-5)
    assert math.isclose(res["std"], float(np.std(arr, ddof=1)), rel_tol=1e-5, abs_tol=1e-5)
    assert math.isclose(res["variance"], float(np.var(arr, ddof=1)), rel_tol=1e-4, abs_tol=1e-4)
    assert math.isclose(res["p95"], float(np.percentile(arr, 95)), rel_tol=1e-5, abs_tol=1e-5)

    t_ci = t_confidence_interval(xs, confidence=0.95)
    assert t_ci is not None
    if float(np.std(arr, ddof=1)) > 1e-8:
        ref_lo, ref_hi = scipy_stats.t.interval(
            0.95, df=len(xs) - 1, loc=float(np.mean(arr)), scale=float(scipy_stats.sem(arr))
        )
        assert math.isclose(t_ci[0], float(ref_lo), rel_tol=1e-4, abs_tol=1e-4)
        assert math.isclose(t_ci[1], float(ref_hi), rel_tol=1e-4, abs_tol=1e-4)
        assert t_ci[0] <= res["mean"] <= t_ci[1]


@given(
    pairs=st.lists(
        st.tuples(
            st.floats(min_value=-500.0, max_value=500.0, allow_nan=False, allow_infinity=False),
            st.floats(min_value=-500.0, max_value=500.0, allow_nan=False, allow_infinity=False),
        ),
        min_size=8,
        max_size=35,
    )
)
@settings(max_examples=25, deadline=None)
def test_property_pearson_and_spearman_match_scipy(pairs: list[tuple[float, float]]) -> None:
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    if float(np.std(xs)) < 1e-6 or float(np.std(ys)) < 1e-6:
        return
    p_res = pearson_with_ci(xs, ys, seed=7, n_resamples=200)
    s_res = spearman_with_ci(xs, ys, seed=7, n_resamples=200)

    ref_p = scipy_stats.pearsonr(xs, ys)
    ref_s = scipy_stats.spearmanr(xs, ys)
    assert p_res["r"] is not None
    assert math.isclose(p_res["r"], float(ref_p.statistic), abs_tol=1e-5)
    assert math.isclose(p_res["p_value"], float(ref_p.pvalue), abs_tol=1e-5)
    assert s_res["rho"] is not None
    assert math.isclose(s_res["rho"], float(ref_s.statistic), abs_tol=1e-5)
    assert -1.0 <= p_res["r"] <= 1.0
    assert -1.0 <= s_res["rho"] <= 1.0


@given(
    p_vals=st.lists(
        st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
        min_size=1,
        max_size=15,
    )
)
@settings(max_examples=30, deadline=None)
def test_property_holm_bonferroni_invariants(p_vals: list[float]) -> None:
    adj = holm_bonferroni(p_vals)
    assert len(adj) == len(p_vals)
    for raw, a in zip(p_vals, adj, strict=True):
        assert a is not None
        assert 0.0 <= a <= 1.0
        assert a + 1e-6 >= raw


def test_statistics_known_datasets_and_bootstrap_coverage() -> None:
    # Exact textbook Holm-Bonferroni check
    adj = holm_bonferroni([0.01, 0.04, 0.03, 0.005, None])
    assert adj == [0.03, 0.06, 0.06, 0.02, None]

    # Missing values are never silently imputed
    d = descriptive_stats([10.0, None, float("nan"), 20.0, 30.0], seed=42, n_resamples=500)
    assert d["n"] == 3
    assert d["missing_count"] == 2
    assert d["mean"] == 20.0

    # Wilson score CI & censored recovery time
    w = wilson_score_ci(5, 100)
    assert w["rate_per_100"] == 5.0
    assert w["ci_95"][0] < 0.05 < w["ci_95"][1]
    rec_cens = recovery_time_summary(fault_cleared_s=10.0, first_success_s=None, window_s=30.0)
    assert rec_cens["censored"] is True and "> 30.00 s" in rec_cens["display"]
    rec_ok = recovery_time_summary(fault_cleared_s=10.0, first_success_s=12.4, window_s=30.0)
    assert rec_ok["censored"] is False and math.isclose(rec_ok["recovery_s"], 2.4, abs_tol=1e-4)

    # Bootstrap 95% CI empirical coverage simulation (TESTING_STRATEGY.md §5)
    rng = np.random.default_rng(2026)
    true_mu = 10.0
    covered = 0
    trials = 150
    for i in range(trials):
        sample = rng.normal(true_mu, 2.0, size=35).tolist()
        ci = bootstrap_ci(sample, stat="mean", n_resamples=600, seed=100 + i)
        assert ci is not None
        if ci[0] <= true_mu <= ci[1]:
            covered += 1
    coverage = covered / float(trials)
    assert 0.86 <= coverage <= 0.99, f"Unexpected bootstrap coverage: {coverage:.3f}"

    # Distribution comparison & effect sizes
    a = [10.0, 11.0, 12.0, 10.5, 11.5, 12.5]
    b = [20.0, 21.0, 22.0, 20.5, 21.5, 22.5]
    cmp_res = compare_distributions(a, b, seed=42, n_resamples=500)
    assert cmp_res["cliffs_delta"] == 1.0
    assert cmp_res["cliffs_magnitude"] == "large"
    assert cmp_res["ks_stat"] == 1.0 and cmp_res["ks_p"] < 0.01
    assert cmp_res["mann_whitney_p"] < 0.01
    assert cohens_d(a, b) is not None and cohens_d(a, b) > 5.0
    assert cliffs_delta(a, a) == (0.0, "negligible")

    # CUSUM detects sharp step change
    step_series = [10.0] * 15 + [25.0] * 15
    cs = cusum_changepoints(step_series, threshold_sigma=3.0, baseline_len=12)
    assert len(cs["changepoint_indices"]) >= 1
    assert cs["changepoint_indices"][0] >= 15


# ---------------------------------------------------------------------------
# 2. Correlation Suite Known-Lag Recovery & Base-Rate Precision
# ---------------------------------------------------------------------------


def test_correlation_recovers_known_lag_and_r_within_tolerance() -> None:
    bench = generate_synthetic_correlation_benchmark(
        num_flows=5,
        duration_s=12.0,
        bin_ms=100.0,
        true_lag_ms=300.0,
        noise_std=0.15,
        seed=1234,
    )
    res = run_correlation_analysis(
        entry_flows=bench["entry_flows"],
        exit_flows=bench["exit_flows"],
        ground_truth_pairs=bench["ground_truth_pairs"],
        bin_ms=100.0,
        lag_window_ms=1500.0,
        methods=["pearson", "spearman", "xcorr", "dtw"],
        concurrent_flows_for_base_rate=5,
        seed=1234,
        input_source="synthetic_validation",
    )
    assert res["mode"] == "inferred"
    ev = res["evaluation"]
    assert ev["has_ground_truth"] is True
    assert ev["top1_accuracy"] == 1.0
    assert ev["roc_auc"] >= 0.98
    assert abs(ev["mean_true_pair_lag_ms"] - 300.0) <= 100.0
    assert ev["mean_true_pair_xcorr_r"] >= 0.80

    # Single-pair xcorr surrogate p-value check
    xc = normalized_cross_correlation(
        bench["entry_flows"][0]["values"],
        bench["exit_flows"][0]["values"],
        max_lag=15,
        n_surrogates=200,
        seed=42,
    )
    assert abs(xc["best_lag"] - 3) <= 1
    assert xc["peak_r"] >= 0.80
    assert xc["surrogate_p_value"] < 0.05

    # Base-rate precision monotonically declines as base rate shrinks
    ppv_high = base_rate_precision(0.9, 0.05, 0.5)
    ppv_low = base_rate_precision(0.9, 0.05, 0.01)
    assert ppv_high > ppv_low


# ---------------------------------------------------------------------------
# 3. Website Fingerprinting: Zero Session Leakage & Baselines
# ---------------------------------------------------------------------------


def _make_synthetic_wf_sessions(seed: int = 42) -> list[VisitSessionTrace]:
    rng = np.random.default_rng(seed)
    sessions: list[VisitSessionTrace] = []
    profiles = {
        "site_1": (20, 600, 0.02),
        "site_2": (45, 1100, 0.03),
        "site_3": (75, 1400, 0.015),
        "site_4": (110, 900, 0.04),
    }
    v_counter = 1
    for site_id, (base_pkts, base_sz, iat_scale) in profiles.items():
        for _rep in range(10):
            n_pkts = max(8, int(rng.normal(base_pkts, 3)))
            t = 0.0
            pkts: list[dict[str, Any]] = []
            for k in range(n_pkts):
                t += float(rng.exponential(iat_scale))
                direction = -1 if (k % 5 == 0) else 1
                sz = int(max(64, rng.normal(base_sz if direction > 0 else 280, 90)))
                pkts.append({"time_s": t, "size": sz, "direction": direction})
            sessions.append(VisitSessionTrace(visit_id=f"v{v_counter:04d}", site_id=site_id, packets=pkts))
            v_counter += 1
    return sessions


def test_fingerprinting_pipeline_prevents_leakage_and_reports_baselines() -> None:
    sessions = _make_synthetic_wf_sessions(seed=77)
    res_rf = run_fingerprinting_pipeline(
        sessions,
        feature_set="combined",
        model_kind="random_forest",
        test_size=0.3,
        cv_folds=3,
        seed=42,
    )
    assert res_rf["mode"] == "inferred"
    assert res_rf["leakage_check"]["passed"] is True
    assert res_rf["leakage_check"]["split_unit"] == "visit_session"
    assert res_rf["leakage_check"]["overlapping_sessions"] == 0
    assert res_rf["leakage_check"]["scaler_fit_scope"] == "train_only"
    assert res_rf["leakage_check"]["scaler_samples_seen"] == res_rf["dataset_summary"]["train_sessions"]
    assert res_rf["dataset_summary"]["train_sessions"] + res_rf["dataset_summary"]["test_sessions"] == 40
    assert len(res_rf["dataset_summary"]["train_split_sha256"]) == 64
    assert len(res_rf["dataset_summary"]["test_split_sha256"]) == 64
    assert res_rf["dataset_summary"]["train_split_sha256"] != res_rf["dataset_summary"]["test_split_sha256"]

    # Mandatory metrics + chance & non-ML baselines
    assert res_rf["metrics"]["accuracy"] >= 0.75
    assert res_rf["baselines"]["chance_accuracy"] == 0.25
    assert "majority_class" in res_rf["baselines"]
    assert "simple_total_bytes_centroid" in res_rf["baselines"]
    assert len(res_rf["metrics"]["confusion_matrix"]) == 4
    assert len(res_rf["feature_importance"]["top_features"]) > 0
    assert "NOT causal" in res_rf["feature_importance"]["caveat"]

    # Deterministic repeat produces identical split hashes and metrics
    res_rf_2 = run_fingerprinting_pipeline(
        sessions,
        feature_set="combined",
        model_kind="random_forest",
        test_size=0.3,
        cv_folds=3,
        seed=42,
    )
    assert (
        res_rf_2["dataset_summary"]["train_split_sha256"] == res_rf["dataset_summary"]["train_split_sha256"]
    )
    assert res_rf_2["metrics"]["accuracy"] == res_rf["metrics"]["accuracy"]

    # k-NN + Open-World evaluation
    res_ow = run_fingerprinting_pipeline(
        sessions,
        feature_set="cumul",
        model_kind="knn",
        test_size=0.3,
        cv_folds=3,
        seed=42,
        unmonitored_site_ids=["site_4"],
    )
    assert res_ow["world"] == "open_world"
    assert res_ow["open_world"] is not None
    assert len(res_ow["open_world"]["base_rate_precisions"]) >= 3

    # Duplicate visit_id must be rejected to prevent session leakage
    dup_sessions = [*sessions, sessions[0]]
    with pytest.raises(ValueError, match="Duplicate visit_id"):
        run_fingerprinting_pipeline(dup_sessions, seed=42)


# ---------------------------------------------------------------------------
# 4. Anomaly Detection (S28) & Multi-Metric Comparison
# ---------------------------------------------------------------------------


def test_anomaly_detection_baseline_detectors_and_isolation_forest() -> None:
    windows = generate_synthetic_anomaly_windows(
        baseline_windows=24,
        attack_windows=12,
        post_windows=12,
        attack_shift_sigma=4.5,
        seed=99,
    )
    res = run_anomaly_detection(
        windows, z_threshold=3.0, ewma_sigma_L=3.0, enable_isolation_forest=True, seed=99
    )
    assert res["mode"] == "inferred"
    assert res["baseline_window_count"] == 24
    assert len(res["baseline_train_sha256"]) == 64
    for key in ("rolling_zscore", "ewma_control_chart", "isolation_forest"):
        det = res["detectors"][key]
        ev = det["evaluation"]
        assert ev is not None
        assert ev["f1"] >= 0.70, f"{key} F1 too low: {ev}"
        assert ev["roc_auc"] is not None and ev["roc_auc"] >= 0.85
        assert det["detection_latency"]["detected"] is True
        assert det["detection_latency"]["censored"] is False
    assert res["detectors"]["isolation_forest"]["params"]["trained_on_baseline_only"] is True


def test_multi_metric_comparison_holm_and_verdict() -> None:
    res = run_multi_metric_comparison(
        group_a_label="Baseline",
        group_b_label="Padded",
        metrics_a={
            "rtt_ms": [20.0, 21.0, 19.5, 20.5, 22.0, 19.8],
            "bytes": [1000, 1050, 980, 1010, 990, 1020],
        },
        metrics_b={
            "rtt_ms": [20.2, 20.8, 19.9, 20.1, 21.5, 20.0],
            "bytes": [4200, 4350, 4100, 4250, 4180, 4300],
        },
        units={"rtt_ms": "ms", "bytes": "bytes"},
        alpha=0.05,
        seed=42,
        n_resamples=500,
        hypothesis={"metric": "bytes", "direction": "increase", "min_effect_delta": 1000.0, "alpha": 0.05},
    )
    assert res["multiple_comparison_correction"] == "holm_bonferroni"
    by_metric = {m["metric"]: m for m in res["metrics"]}
    assert by_metric["bytes"]["comparison"]["significant_after_holm"] is True
    assert by_metric["rtt_ms"]["comparison"]["significant_after_holm"] is False
    assert res["hypothesis_verdict"]["verdict"] == "hypothesis_supported"


# ---------------------------------------------------------------------------
# 5. FastAPI Integration Tests: Jobs, Input Hashes, Visibility & Reproducibility
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_phase11_research_rest_api_visibility_and_reproduction(tmp_path: Path) -> None:
    rt_dir = tmp_path / "rt"
    rt_dir.mkdir()
    settings_obj = Settings(
        runtime_dir=rt_dir,
        data_dir=tmp_path / "data",
        capture_dir=tmp_path / "captures",
        report_dir=tmp_path / "reports",
        log_dir=tmp_path / "logs",
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'data' / 'onyx.db'}",
        allowed_hosts=["127.0.0.1", "localhost", "testserver"],
    )
    app = create_app(settings_obj)

    async with app.router.lifespan_context(app):
        token = (rt_dir / "api-token").read_text(encoding="utf-8").strip()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://127.0.0.1:8000",
            headers={"Origin": "http://127.0.0.1:5173"},
        ) as client:
            auth_resp = await client.post("/api/v1/auth/exchange", json={"token": token})
            assert auth_resp.status_code == 200
            csrf = auth_resp.json()["csrf_token"]
            headers = {"X-ONYX-CSRF": csrf}

            # 1. Submit synthetic correlation job (202 Accepted, wait=true)
            corr_resp = await client.post(
                "/api/v1/analysis/jobs?wait=true",
                json={
                    "kind": "correlation",
                    "seed": 4242,
                    "params": {
                        "synthetic_benchmark": True,
                        "num_flows": 4,
                        "bin_ms": 100,
                        "true_lag_ms": 200,
                        "noise_std": 0.15,
                    },
                },
                headers=headers,
            )
            assert corr_resp.status_code == 202, corr_resp.text
            corr_job = corr_resp.json()
            assert corr_job["status"] == "completed"
            assert corr_job["result_id"] is not None
            assert len(corr_job["input_manifest_sha256"]) == 64

            res_resp = await client.get(f"/api/v1/analysis/results/{corr_job['result_id']}")
            assert res_resp.status_code == 200
            res_body = res_resp.json()
            assert res_body["mode"] == "inferred"
            assert res_body["result"]["evaluation"]["top1_accuracy"] == 1.0
            assert len(res_body["inputs"]) == 1
            assert len(res_body["inputs"][0]["sha256"]) == 64

            # 2. Reproduce stored result and verify exact SHA-256 match
            repro_resp = await client.post(
                f"/api/v1/analysis/results/{corr_job['result_id']}/reproduce",
                json={},
                headers=headers,
            )
            assert repro_resp.status_code == 200, repro_resp.text
            repro = repro_resp.json()
            assert repro["input_manifest_match"] is True
            assert repro["result_exact_match"] is True

            # 3. Submit S28 anomaly detection job and verify `defence.anomaly_detected` event emission
            anom_resp = await client.post(
                "/api/v1/analysis/jobs?wait=true",
                json={
                    "kind": "anomaly",
                    "seed": 77,
                    "params": {"synthetic_benchmark": True, "enable_isolation_forest": True},
                },
                headers=headers,
            )
            assert anom_resp.status_code == 202
            anom_job = anom_resp.json()
            assert anom_job["status"] == "completed"

            ev_resp = await client.get("/api/v1/events?category=defence&limit=50")
            assert ev_resp.status_code == 200
            ev_types = [e["event_type"] for e in ev_resp.json()["events"]]
            assert "defence.anomaly_detected" in ev_types

            # 4. Import real Tor PCAPNG fixture & test Adversary VisibilityContext enforcement
            if FIXTURE_PCAP.is_file():
                with FIXTURE_PCAP.open("rb") as fh:
                    imp_resp = await client.post(
                        "/api/v1/captures/import",
                        data={"vantage": "client_uplink", "node_name": "client-01"},
                        files={"file": ("real_tor_client_uplink.pcapng", fh, "application/octet-stream")},
                        headers=headers,
                    )
                assert imp_resp.status_code in (200, 201), imp_resp.text
                cap_id = imp_resp.json()["id"]
                cap_sha = imp_resp.json()["sha256"]

                # Tag imported real Tor fixture as client-01:client_uplink to test built-in profiles
                from app.database.models import CaptureRecord

                async with app.state.db.write_session() as db_sess:
                    cap_row = await db_sess.get(CaptureRecord, cap_id)
                    assert cap_row is not None
                    cap_row.node_name = "client-01"
                    cap_row.vantage = "client_uplink"

                # Malicious Exit profile MUST be denied access to client-01:client_uplink (403)
                denied = await client.post(
                    "/api/v1/analysis/jobs?wait=true",
                    json={
                        "kind": "statistics",
                        "seed": 42,
                        "adversary_profile_id": "adv_malicious_exit",
                        "params": {"capture_id": cap_id, "capture_field": "ip_len_bytes"},
                    },
                    headers=headers,
                )
                assert denied.status_code == 403, denied.text
                assert denied.json()["code"] == "ADVERSARY_VISIBILITY_VIOLATION"

                # Built-in Passive Observer profile IS authorized for client-01:client_uplink
                allowed = await client.post(
                    "/api/v1/analysis/jobs?wait=true",
                    json={
                        "kind": "statistics",
                        "seed": 42,
                        "adversary_profile_id": "adv_passive_observer",
                        "params": {"capture_id": cap_id, "capture_field": "ip_len_bytes"},
                    },
                    headers=headers,
                )
                assert allowed.status_code == 202, allowed.text
                allowed_job = allowed.json()
                assert allowed_job["status"] == "completed"
                allowed_res = (
                    await client.get(f"/api/v1/analysis/results/{allowed_job['result_id']}")
                ).json()
                assert allowed_res["inputs"][0]["sha256"] == cap_sha
                assert allowed_res["result"]["descriptive"]["n"] > 0

            # 5. Datasets discovery endpoint lists imported capture cleanly
            ds_resp = await client.get("/api/v1/analysis/datasets")
            assert ds_resp.status_code == 200
            assert ds_resp.json()["captures_count"] >= (1 if FIXTURE_PCAP.is_file() else 0)
