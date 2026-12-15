"""Anomaly detection research engine (S28) for ONYX Phase 11.

Implements DEFENCE_LABORATORY.md §2.5 and RESEARCH_METHODOLOGY.md §2 & §4:
  - Baseline non-ML detectors (always executed):
      1. Rolling z-score detector (parameters estimated strictly from baseline windows)
      2. EWMA control chart detector (control limits UCL/LCL computed strictly from baseline windows)
  - Optional ML detector:
      3. Isolation Forest (scikit-learn) trained ONLY on baseline-phase windows (hashed & verified)
  - Evaluation against known laboratory ground-truth attack windows:
      * Per-window TP, FP, TN, FN, precision, recall, F1, FPR, ROC/AUC, PR/AUC
      * Detection latency (seconds & windows from first attack window to first detection,
        right-censored cleanly when undetected)
  - Strict `mode="inferred"` provenance and mandatory laboratory limitations.
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

import numpy as np
import sklearn
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from app.research.statistics import evaluate_binary_detection

ANOMALY_LIMITATIONS: list[str] = [
    (
        "Ground-truth attack window labels exist only inside the controlled ONYX laboratory. "
        "Precision, recall, and detection latency do not directly transfer to public Tor relays."
    ),
    (
        "All detectors are calibrated strictly on laboratory baseline-phase windows; non-stationary "
        "traffic shifts outside the lab can elevate false-positive rates."
    ),
    (
        "Anomaly alerts are mode=inferred statistical indicators and require operator/corroborating "
        "telemetry verification before isolating a relay."
    ),
]


def _sha256_canonical(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def generate_synthetic_anomaly_windows(
    *,
    baseline_windows: int = 24,
    attack_windows: int = 12,
    post_windows: int = 12,
    window_s: float = 5.0,
    attack_shift_sigma: float = 4.5,
    seed: int = 42,
) -> list[dict[str, Any]]:
    """Generate deterministic multivariate node-telemetry windows for S28 detector validation."""
    rng = np.random.default_rng(seed)
    total = baseline_windows + attack_windows + post_windows
    rows: list[dict[str, Any]] = []
    for i in range(total):
        in_attack = baseline_windows <= i < (baseline_windows + attack_windows)
        phase = "baseline" if i < baseline_windows else ("attack" if in_attack else "recovery")
        conn_count = float(max(0.0, rng.normal(18.0 + (attack_shift_sigma * 3.0 if in_attack else 0.0), 3.0)))
        new_conn_rate = float(
            max(0.0, rng.normal(2.5 + (attack_shift_sigma * 0.9 if in_attack else 0.0), 0.7))
        )
        bytes_in = float(
            max(0.0, rng.normal(42_000.0 + (attack_shift_sigma * 9_000.0 if in_attack else 0.0), 6_000.0))
        )
        bytes_out = float(
            max(0.0, rng.normal(40_000.0 + (attack_shift_sigma * 8_500.0 if in_attack else 0.0), 5_800.0))
        )
        circ_fail_rate = float(min(1.0, max(0.0, rng.normal(0.03 + (0.28 if in_attack else 0.0), 0.02))))
        cpu_pct = float(
            min(100.0, max(0.0, rng.normal(14.0 + (attack_shift_sigma * 5.0 if in_attack else 0.0), 2.5)))
        )
        rss_mb = float(max(10.0, rng.normal(72.0 + (18.0 if in_attack else 0.0), 4.0)))
        rows.append(
            {
                "window_index": i,
                "ts_s": round(i * window_s, 3),
                "phase": phase,
                "is_attack": in_attack,
                "features": {
                    "connection_count": round(conn_count, 4),
                    "new_connection_rate": round(new_conn_rate, 4),
                    "bytes_in": round(bytes_in, 2),
                    "bytes_out": round(bytes_out, 2),
                    "circuit_failure_rate": round(circ_fail_rate, 4),
                    "cpu_pct": round(cpu_pct, 3),
                    "rss_mb": round(rss_mb, 3),
                },
            }
        )
    return rows


def _compute_detection_latency(
    windows: list[dict[str, Any]],
    y_true: list[int],
    y_pred: list[int],
) -> dict[str, Any]:
    """Compute detection latency from first true attack window to first flagged window inside attack."""
    attack_indices = [i for i, y in enumerate(y_true) if y == 1]
    if not attack_indices:
        return {
            "has_attack_window": False,
            "detected": False,
            "censored": False,
            "latency_windows": None,
            "latency_s": None,
            "display": "No attack window in ground truth",
        }
    first_atk = attack_indices[0]
    first_atk_ts = float(windows[first_atk].get("ts_s", first_atk))
    last_atk_ts = float(windows[attack_indices[-1]].get("ts_s", attack_indices[-1]))
    window_span_s = max(0.0, last_atk_ts - first_atk_ts)

    for idx in attack_indices:
        if y_pred[idx] == 1:
            det_ts = float(windows[idx].get("ts_s", idx))
            lat_s = max(0.0, det_ts - first_atk_ts)
            lat_w = idx - first_atk
            return {
                "has_attack_window": True,
                "detected": True,
                "censored": False,
                "first_attack_window": first_atk,
                "first_detected_window": idx,
                "latency_windows": lat_w,
                "latency_s": round(lat_s, 4),
                "display": f"{lat_s:.2f} s ({lat_w} window(s))",
            }

    return {
        "has_attack_window": True,
        "detected": False,
        "censored": True,
        "first_attack_window": first_atk,
        "first_detected_window": None,
        "latency_windows": None,
        "latency_s": None,
        "display": f"> {window_span_s:.2f} s (undetected)",
    }


def run_anomaly_detection(
    windows: list[dict[str, Any]],
    *,
    feature_keys: list[str] | None = None,
    baseline_count: int | None = None,
    z_threshold: float = 3.0,
    rolling_window: int = 5,
    ewma_alpha: float = 0.3,
    ewma_sigma_L: float = 3.0,
    enable_isolation_forest: bool = True,
    if_contamination: float = 0.05,
    seed: int = 42,
    input_source: str = "real_telemetry",
) -> dict[str, Any]:
    """Run Rolling Z-score, EWMA control chart, and optional baseline-only Isolation Forest (S28)."""
    if len(windows) < 6:
        raise ValueError(f"Anomaly detection requires at least 6 time windows (got {len(windows)}).")

    # Resolve feature columns
    first_feats = windows[0].get("features") or {}
    keys = list(feature_keys) if feature_keys else sorted(str(k) for k in first_feats.keys())
    if not keys:
        raise ValueError("No numeric feature keys found in anomaly detection windows.")

    n = len(windows)
    x_mat = np.zeros((n, len(keys)), dtype=np.float64)
    y_true: list[int] = []
    has_ground_truth = False
    baseline_indices: list[int] = []

    for i, w in enumerate(windows):
        feats = w.get("features") or {}
        for j, k in enumerate(keys):
            val = feats.get(k, 0.0)
            x_mat[i, j] = float(val) if (val is not None and math.isfinite(float(val))) else 0.0
        if "is_attack" in w and w["is_attack"] is not None:
            has_ground_truth = True
            y_true.append(1 if bool(w["is_attack"]) else 0)
        else:
            y_true.append(0)
        if str(w.get("phase") or "").lower() == "baseline":
            baseline_indices.append(i)

    # Determine strictly baseline-only training indices
    if baseline_count is not None and baseline_count >= 3:
        b_idx = list(range(min(int(baseline_count), n - 1)))
    elif len(baseline_indices) >= 3:
        b_idx = baseline_indices
    else:
        b_idx = list(range(max(3, n // 3)))

    x_base = x_mat[b_idx]
    baseline_train_sha256 = _sha256_canonical(
        {"baseline_indices": b_idx, "features": keys, "rows": np.round(x_base, 6).tolist()}
    )

    # Fit mean/std strictly on baseline windows
    mu = np.mean(x_base, axis=0)
    sigma = np.std(x_base, axis=0, ddof=1)
    sigma = np.where(sigma < 1e-6, 1.0, sigma)

    # 1. Rolling Z-score detector (multivariate max-abs rolling standardized score)
    r_win = max(1, min(int(rolling_window), len(b_idx)))
    z_scores: list[float] = []
    z_preds: list[int] = []
    for i in range(n):
        sl = x_mat[max(0, i - r_win + 1) : i + 1]
        rolling_mean = np.mean(sl, axis=0)
        # Scale by sqrt(len) for rolling mean vs baseline single-window std
        eff_std = sigma / math.sqrt(float(sl.shape[0]))
        z_vec = np.abs((rolling_mean - mu) / eff_std)
        score = float(np.max(z_vec))
        z_scores.append(round(score, 6))
        z_preds.append(1 if score > float(z_threshold) else 0)

    # 2. EWMA control chart detector (Montgomery formula: sigma_ewma = sigma * sqrt(a/(2-a)))
    alpha = max(0.05, min(0.95, float(ewma_alpha)))
    ewma_scale = sigma * math.sqrt(alpha / (2.0 - alpha))
    ewma_state = mu.copy()
    ewma_scores: list[float] = []
    ewma_preds: list[int] = []
    for i in range(n):
        ewma_state = alpha * x_mat[i] + (1.0 - alpha) * ewma_state
        dev = np.abs(ewma_state - mu) / ewma_scale
        score = float(np.max(dev))
        ewma_scores.append(round(score, 6))
        ewma_preds.append(1 if score > float(ewma_sigma_L) else 0)

    detectors: dict[str, Any] = {}

    def _pack_detector(
        name: str,
        kind: str,
        scores: list[float],
        preds: list[int],
        params: dict[str, Any],
    ) -> dict[str, Any]:
        flagged_indices = [i for i, p in enumerate(preds) if p == 1]
        entry: dict[str, Any] = {
            "name": name,
            "kind": kind,
            "params": params,
            "flagged_count": len(flagged_indices),
            "flagged_window_indices": flagged_indices,
            "scores": scores,
            "predictions": preds,
        }
        if has_ground_truth:
            # Evaluate on non-baseline evaluation windows AND full series
            eval_indices = [i for i in range(n) if i not in set(b_idx)]
            if eval_indices and any(y_true[i] == 1 for i in eval_indices):
                yt_ev = [y_true[i] for i in eval_indices]
                yp_ev = [preds[i] for i in eval_indices]
                ys_ev = [scores[i] for i in eval_indices]
                entry["evaluation"] = evaluate_binary_detection(yt_ev, yp_ev, ys_ev)
            else:
                entry["evaluation"] = evaluate_binary_detection(y_true, preds, scores)
            entry["detection_latency"] = _compute_detection_latency(windows, y_true, preds)
        else:
            entry["evaluation"] = None
            entry["detection_latency"] = None
        return entry

    detectors["rolling_zscore"] = _pack_detector(
        "Rolling Z-Score (Baseline-Calibrated)",
        "non_ml_baseline",
        z_scores,
        z_preds,
        {"z_threshold": z_threshold, "rolling_window": r_win},
    )
    detectors["ewma_control_chart"] = _pack_detector(
        "EWMA Control Chart",
        "non_ml_baseline",
        ewma_scores,
        ewma_preds,
        {"ewma_alpha": alpha, "sigma_multiplier_L": ewma_sigma_L},
    )

    # 3. Optional Isolation Forest trained STRICTLY on baseline windows
    if enable_isolation_forest and len(b_idx) >= 5:
        scaler = StandardScaler()
        x_base_scaled = scaler.fit_transform(x_base)
        x_all_scaled = scaler.transform(x_mat)
        iso = IsolationForest(
            n_estimators=100,
            contamination=max(0.005, min(0.25, float(if_contamination))),
            random_state=seed,
            n_jobs=1,
        )
        iso.fit(x_base_scaled)
        # decision_function > 0 means inlier; negate so higher score = more anomalous
        raw_scores = (-iso.decision_function(x_all_scaled)).tolist()
        if_scores = [round(float(s), 6) for s in raw_scores]
        if_preds = [1 if int(p) == -1 else 0 for p in iso.predict(x_all_scaled).tolist()]
        detectors["isolation_forest"] = _pack_detector(
            "Isolation Forest (Baseline-Only ML)",
            "optional_ml",
            if_scores,
            if_preds,
            {
                "contamination": if_contamination,
                "n_estimators": 100,
                "seed": seed,
                "trained_on_baseline_only": True,
                "baseline_samples": len(b_idx),
                "scaler_fit_scope": "baseline_only",
            },
        )

    # Per-window timeline table for UI charting
    timeline: list[dict[str, Any]] = []
    if_det = detectors.get("isolation_forest")
    for i, w in enumerate(windows):
        row: dict[str, Any] = {
            "window_index": i,
            "ts_s": float(w.get("ts_s", i)),
            "phase": str(w.get("phase") or ("baseline" if i in set(b_idx) else "monitor")),
            "is_attack": bool(y_true[i]) if has_ground_truth else None,
            "z_score": z_scores[i],
            "z_flagged": bool(z_preds[i]),
            "ewma_score": ewma_scores[i],
            "ewma_flagged": bool(ewma_preds[i]),
        }
        if if_det is not None:
            row["if_score"] = if_det["scores"][i]
            row["if_flagged"] = bool(if_det["predictions"][i])
        timeline.append(row)

    limitations = list(ANOMALY_LIMITATIONS)
    if input_source == "synthetic_validation":
        limitations.insert(
            0,
            "Synthetic benchmark windows used for deterministic S28 detector validation; "
            "not derived from live deployment telemetry.",
        )

    return {
        "mode": "inferred",
        "input_source": input_source,
        "feature_keys": keys,
        "total_windows": n,
        "baseline_window_count": len(b_idx),
        "baseline_train_sha256": baseline_train_sha256,
        "has_ground_truth": has_ground_truth,
        "ground_truth_attack_windows": int(sum(y_true)) if has_ground_truth else 0,
        "seed": seed,
        "library_versions": {"scikit_learn": sklearn.__version__, "numpy": np.__version__},
        "detectors": detectors,
        "timeline": timeline,
        "limitations": limitations,
    }
