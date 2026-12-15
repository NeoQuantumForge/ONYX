"""Website Fingerprinting (S20) ML & baseline evaluation pipeline for ONYX Phase 11.

Implements ATTACK_LABORATORY.md §4.4 and RESEARCH_METHODOLOGY.md §4:
  - Extracts real packet-level features per visit session:
      * k-FP style statistical features (Hayes & Danezis, USENIX Security 2016)
      * CUMUL style cumulative signed byte features (Panchenko et al., NDSS 2016)
  - Strict anti-leakage guarantees enforced in code:
      * Independent sampling unit is strictly the visit session (`visit_id`), NEVER individual packets.
      * Stratified train/test split is performed BEFORE any feature scaling or CV.
      * Disjointness assertion (`set(train_visit_ids).isdisjoint(set(test_visit_ids))`).
      * Frozen SHA-256 hashes of dataset, train split, and test split recorded before model fit.
      * `StandardScaler` lives inside a `sklearn.pipeline.Pipeline` so scaling is fitted ONLY on
        training folds (during CV) and ONLY on the training split (for final evaluation).
      * Test set is evaluated once per reported result.
  - Always pairs ML models (Random Forest, k-NN) with non-ML baselines:
      * Chance baseline (`1 / n_classes`), majority-class baseline, and simple total-bytes centroid baseline.
  - Reports accuracy, macro & per-class precision/recall/F1, FPR, confusion matrix, optional open-world
    metrics (monitored TPR, unmonitored FPR, ROC/AUC, base-rate-adjusted precision), and descriptive
    (non-causal) permutation importance on the test set.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
import scipy
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import StratifiedKFold, StratifiedShuffleSplit
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.research.statistics import (
    evaluate_binary_detection,
    evaluate_multiclass_classification,
)

FINGERPRINTING_LIMITATIONS: list[str] = [
    (
        "Laboratory dataset uses synthetic pages, scripted client fetches, a tiny private Tor network, "
        "and stable host conditions. Classifier performance in this lab substantially overstates "
        "real-world website fingerprinting feasibility (Juarez et al., CCS 2014)."
    ),
    (
        "Classifier predictions are strictly mode=inferred and do not imply identification of real-world "
        "Tor users or generalization to the public Tor network."
    ),
    (
        "Permutation feature importance on the held-out test set is descriptive of model reliance only, "
        "not causal."
    ),
]


@dataclass(frozen=True)
class VisitSessionTrace:
    """Single independent page-visit session (the atomic unit for train/test splitting)."""

    visit_id: str
    site_id: str
    packets: list[dict[str, Any]]  # Each dict: {"time_s": float, "size": int, "direction": +1|-1}
    monitored: bool = True


def _sha256_canonical(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def extract_session_features(
    session: VisitSessionTrace,
    *,
    feature_set: Literal["kfp", "cumul", "combined"] = "combined",
    cumul_points: int = 20,
) -> tuple[list[str], list[float]]:
    """Extract deterministic k-FP and/or CUMUL packet-metadata features from a single visit session."""
    pkts = sorted(session.packets, key=lambda p: float(p.get("time_s", 0.0)))
    n_total = len(pkts)

    times = np.asarray([float(p.get("time_s", 0.0)) for p in pkts], dtype=np.float64)
    sizes = np.asarray([max(0.0, float(p.get("size", 0))) for p in pkts], dtype=np.float64)
    dirs = np.asarray([1 if int(p.get("direction", 1)) >= 0 else -1 for p in pkts], dtype=np.int64)

    in_mask = dirs > 0
    out_mask = dirs < 0
    n_in = int(np.sum(in_mask))
    n_out = int(np.sum(out_mask))
    frac_in = n_in / float(n_total) if n_total > 0 else 0.0
    frac_out = n_out / float(n_total) if n_total > 0 else 0.0

    bytes_total = float(np.sum(sizes)) if n_total > 0 else 0.0
    bytes_in = float(np.sum(sizes[in_mask])) if n_in > 0 else 0.0
    bytes_out = float(np.sum(sizes[out_mask])) if n_out > 0 else 0.0
    bytes_ratio = bytes_in / max(1.0, bytes_out)
    duration_s = float(times[-1] - times[0]) if n_total >= 2 else 0.0

    # Packet-size distribution stats
    size_mean = float(np.mean(sizes)) if n_total > 0 else 0.0
    size_std = float(np.std(sizes, ddof=1)) if n_total >= 2 else 0.0
    size_max = float(np.max(sizes)) if n_total > 0 else 0.0

    # Inter-arrival times (ms)
    if n_total >= 2:
        iats_ms = np.maximum(0.0, np.diff(times) * 1000.0)
        iat_mean = float(np.mean(iats_ms))
        iat_std = float(np.std(iats_ms, ddof=1)) if iats_ms.size >= 2 else 0.0
        iat_p25, iat_p50, iat_p75, iat_p95 = [float(x) for x in np.percentile(iats_ms, [25, 50, 75, 95])]
    else:
        iat_mean = iat_std = iat_p25 = iat_p50 = iat_p75 = iat_p95 = 0.0

    # Directional bursts (contiguous runs of same direction)
    in_bursts: list[int] = []
    out_bursts: list[int] = []
    if n_total > 0:
        cur_dir = int(dirs[0])
        cur_len = 1
        for d in dirs[1:]:
            di = int(d)
            if di == cur_dir:
                cur_len += 1
            else:
                if cur_dir > 0:
                    in_bursts.append(cur_len)
                else:
                    out_bursts.append(cur_len)
                cur_dir = di
                cur_len = 1
        if cur_dir > 0:
            in_bursts.append(cur_len)
        else:
            out_bursts.append(cur_len)

    in_burst_count = float(len(in_bursts))
    out_burst_count = float(len(out_bursts))
    in_burst_mean = float(np.mean(in_bursts)) if in_bursts else 0.0
    in_burst_max = float(np.max(in_bursts)) if in_bursts else 0.0
    out_burst_mean = float(np.mean(out_bursts)) if out_bursts else 0.0
    out_burst_max = float(np.max(out_bursts)) if out_bursts else 0.0

    # Concentration in first / last 20 packets (k-FP hallmark)
    first_20_in = float(np.sum(dirs[:20] > 0)) if n_total > 0 else 0.0
    first_20_out = float(np.sum(dirs[:20] < 0)) if n_total > 0 else 0.0
    last_20_in = float(np.sum(dirs[-20:] > 0)) if n_total > 0 else 0.0
    last_20_out = float(np.sum(dirs[-20:] < 0)) if n_total > 0 else 0.0

    kfp_names = [
        "pkt_count_total",
        "pkt_count_in",
        "pkt_count_out",
        "pkt_frac_in",
        "pkt_frac_out",
        "bytes_total",
        "bytes_in",
        "bytes_out",
        "bytes_in_out_ratio",
        "duration_s",
        "size_mean",
        "size_std",
        "size_max",
        "iat_mean_ms",
        "iat_std_ms",
        "iat_p25_ms",
        "iat_p50_ms",
        "iat_p75_ms",
        "iat_p95_ms",
        "in_burst_count",
        "out_burst_count",
        "in_burst_mean",
        "in_burst_max",
        "out_burst_mean",
        "out_burst_max",
        "first20_in",
        "first20_out",
        "last20_in",
        "last20_out",
    ]
    kfp_vals = [
        float(n_total),
        float(n_in),
        float(n_out),
        frac_in,
        frac_out,
        bytes_total,
        bytes_in,
        bytes_out,
        bytes_ratio,
        duration_s,
        size_mean,
        size_std,
        size_max,
        iat_mean,
        iat_std,
        iat_p25,
        iat_p50,
        iat_p75,
        iat_p95,
        in_burst_count,
        out_burst_count,
        in_burst_mean,
        in_burst_max,
        out_burst_mean,
        out_burst_max,
        first_20_in,
        first_20_out,
        last_20_in,
        last_20_out,
    ]

    # CUMUL cumulative signed byte curve interpolated at `cumul_points` evenly spaced indices
    k_pts = max(5, min(int(cumul_points), 100))
    cumul_names = ["cumul_total_in_bytes", "cumul_total_out_bytes", "cumul_pkt_in", "cumul_pkt_out"] + [
        f"cumul_pt_{i + 1:02d}" for i in range(k_pts)
    ]
    if n_total > 0:
        signed_sizes = sizes * dirs.astype(np.float64)
        cum_trace = np.cumsum(signed_sizes)
        xs_orig = np.linspace(0.0, 1.0, n_total)
        xs_grid = np.linspace(0.0, 1.0, k_pts)
        sampled_curve = np.interp(xs_grid, xs_orig, cum_trace).tolist()
    else:
        sampled_curve = [0.0] * k_pts
    cumul_vals = [bytes_in, bytes_out, float(n_in), float(n_out)] + [float(v) for v in sampled_curve]

    if feature_set == "kfp":
        return kfp_names, kfp_vals
    if feature_set == "cumul":
        return cumul_names, cumul_vals
    return (kfp_names + cumul_names, kfp_vals + cumul_vals)


def slice_sessions_from_s20_manifest(
    *,
    manifest: dict[str, Any],
    packets: list[dict[str, Any]],
    capture_wall_start_s: float | None,
    capture_mono_start_ns: int | None,
    client_ip: str | None = None,
) -> list[VisitSessionTrace]:
    """Map real S20 `evaluation_only_ground_truth` visit windows onto captured client_uplink packets.

    Aligns each visit's `[start_mono_ns, end_mono_ns]` to packet `time_epoch` using the capture's
    recorded `(wall_start, mono_start)` clock pair (TECHNICAL_DESIGN.md §1).
    """
    gt_rows = manifest.get("evaluation_only_ground_truth") or []
    if not gt_rows:
        return []

    # Sort packets once by epoch
    sorted_pkts = sorted(
        (p for p in packets if p.get("time_epoch") is not None),
        key=lambda p: float(p["time_epoch"]),
    )
    epochs = np.asarray([float(p["time_epoch"]) for p in sorted_pkts], dtype=np.float64)

    # Determine clock offset: epoch ~= wall_start + (mono_ns - mono_start) / 1e9
    if capture_wall_start_s is not None and capture_mono_start_ns is not None:
        base_wall = float(capture_wall_start_s)
        base_mono = int(capture_mono_start_ns)
    else:
        # Fallback alignment if capture lacks mono_start (e.g. offline import): align first visit to first pkt
        first_mono = min(int(r.get("start_mono_ns") or 0) for r in gt_rows)
        base_mono = first_mono
        base_wall = float(epochs[0]) if epochs.size > 0 else 0.0

    # Infer client IP from most frequent source/dest IP if not provided
    inferred_ip = client_ip
    if not inferred_ip and sorted_pkts:
        counts: dict[str, int] = {}
        for p in sorted_pkts:
            for key in ("ip_src", "ip_dst"):
                ip = str(p.get(key) or "")
                if ip:
                    counts[ip] = counts.get(ip, 0) + 1
        if counts:
            inferred_ip = max(counts.items(), key=lambda kv: kv[1])[0]

    sessions: list[VisitSessionTrace] = []
    for idx, row in enumerate(gt_rows, start=1):
        visit_id = str(row.get("visit_id") or f"v{idx:04d}")
        site_id = f"site_{row.get('site_id', 'unknown')}"
        t0_mono = row.get("start_mono_ns")
        t1_mono = row.get("end_mono_ns")
        if t0_mono is None or t1_mono is None:
            continue
        t0_epoch = base_wall + (int(t0_mono) - base_mono) / 1e9 - 0.05
        t1_epoch = base_wall + (int(t1_mono) - base_mono) / 1e9 + 0.05

        lo = int(np.searchsorted(epochs, t0_epoch, side="left"))
        hi = int(np.searchsorted(epochs, t1_epoch, side="right"))
        visit_pkts: list[dict[str, Any]] = []
        for p in sorted_pkts[lo:hi]:
            ip_src = str(p.get("ip_src") or "")
            direction = -1 if (inferred_ip and ip_src == inferred_ip) else 1
            sz = p.get("ip_len")
            if sz is None:
                sz = p.get("frame_len") or 0
            visit_pkts.append(
                {
                    "time_s": float(p["time_epoch"]),
                    "size": int(sz),
                    "direction": direction,
                }
            )
        sessions.append(
            VisitSessionTrace(
                visit_id=visit_id,
                site_id=site_id,
                packets=visit_pkts,
                monitored=True,
            )
        )
    return sessions


def _simple_bytes_centroid_predict(
    x_train_bytes: np.ndarray,
    y_train: list[str],
    x_test_bytes: np.ndarray,
    labels: list[str],
) -> list[str]:
    """Non-ML 1D baseline: classify each test visit by nearest training-class mean total bytes."""
    centroids: dict[str, float] = {}
    for lbl in labels:
        vals = [float(x_train_bytes[i]) for i, y in enumerate(y_train) if y == lbl]
        if vals:
            centroids[lbl] = float(np.mean(vals))
    if not centroids:
        return [labels[0] for _ in range(len(x_test_bytes))]
    preds: list[str] = []
    for val in x_test_bytes:
        best_lbl = min(centroids.items(), key=lambda kv: abs(float(val) - kv[1]))[0]
        preds.append(best_lbl)
    return preds


def run_fingerprinting_pipeline(
    sessions: list[VisitSessionTrace],
    *,
    feature_set: Literal["kfp", "cumul", "combined"] = "combined",
    model_kind: Literal["random_forest", "knn"] = "random_forest",
    test_size: float = 0.3,
    cv_folds: int = 3,
    cumul_points: int = 20,
    seed: int = 42,
    unmonitored_site_ids: list[str] | None = None,
    open_world_base_rates: list[float] | None = None,
    n_estimators: int = 100,
    knn_neighbors: int = 3,
) -> dict[str, Any]:
    """Execute the strict session-split Website Fingerprinting pipeline (S20).

    Guarantees:
      1. Atomic split unit = `visit_id` (unique per session); never splits by packet.
      2. Split happens BEFORE feature scaling (`StandardScaler` is strictly inside `Pipeline`).
      3. Train and test session sets are verified disjoint and SHA-256 hashed before fitting.
      4. k-fold CV runs ONLY on the training split; test split is evaluated ONCE.
      5. Reports chance baseline, majority baseline, and simple total-bytes centroid baseline alongside ML.
    """
    if len(sessions) < 4:
        raise ValueError(f"Fingerprinting pipeline requires at least 4 visit sessions (got {len(sessions)}).")

    # Ensure unique visit_ids so session-level splitting cannot alias two rows to the same visit
    seen_ids: set[str] = set()
    for s in sessions:
        if s.visit_id in seen_ids:
            raise ValueError(f"Duplicate visit_id '{s.visit_id}' detected; session IDs must be unique.")
        seen_ids.add(s.visit_id)

    unmon_set = {str(u) for u in (unmonitored_site_ids or [])}
    open_world = bool(unmon_set)

    # Build feature matrix per independent visit session
    feature_names: list[str] = []
    rows_x: list[list[float]] = []
    labels_raw: list[str] = []
    visit_ids: list[str] = []
    total_bytes_col: list[float] = []
    packet_counts: list[int] = []

    for s in sessions:
        f_names, f_vals = extract_session_features(s, feature_set=feature_set, cumul_points=cumul_points)
        if not feature_names:
            feature_names = f_names
        rows_x.append(f_vals)
        lbl = "unmonitored" if (open_world and s.site_id in unmon_set) else str(s.site_id)
        labels_raw.append(lbl)
        visit_ids.append(s.visit_id)
        total_bytes_col.append(float(sum(int(p.get("size", 0)) for p in s.packets)))
        packet_counts.append(len(s.packets))

    x_all = np.asarray(rows_x, dtype=np.float64)
    y_all = np.asarray(labels_raw)
    unique_labels = sorted(set(labels_raw))
    if len(unique_labels) < 2:
        raise ValueError(f"Fingerprinting requires at least 2 distinct site classes (got {unique_labels}).")

    class_counts = {lbl: int(np.sum(y_all == lbl)) for lbl in unique_labels}
    min_class_count = min(class_counts.values())
    if min_class_count < 2:
        raise ValueError(
            f"Each site class needs at least 2 visit sessions for stratified session splitting "
            f"(minimum count observed: {min_class_count}, counts={class_counts})."
        )

    # Guarantee test set has at least 1 sample per class and train set has at least 1 sample per class
    n_sessions = len(sessions)
    n_classes = len(unique_labels)
    requested_test_n = round(n_sessions * max(0.1, min(0.5, float(test_size))))
    test_n = max(n_classes, min(n_sessions - n_classes, requested_test_n))

    splitter = StratifiedShuffleSplit(n_splits=1, test_size=test_n, random_state=seed)
    train_idx, test_idx = next(splitter.split(x_all, y_all))
    train_idx = np.sort(train_idx)
    test_idx = np.sort(test_idx)

    train_visit_ids = [visit_ids[int(i)] for i in train_idx]
    test_visit_ids = [visit_ids[int(i)] for i in test_idx]
    overlap = sorted(set(train_visit_ids) & set(test_visit_ids))
    if overlap:  # pragma: no cover - defensive invariant
        raise RuntimeError(f"DATA LEAKAGE DETECTED: overlapping visit_ids {overlap}")

    # Freeze and hash splits BEFORE fitting any scaler or classifier
    dataset_sha256 = _sha256_canonical(
        [
            {"visit_id": visit_ids[i], "label": labels_raw[i], "pkt_count": packet_counts[i]}
            for i in range(n_sessions)
        ]
    )
    train_split_sha256 = _sha256_canonical(
        [{"visit_id": visit_ids[int(i)], "label": labels_raw[int(i)]} for i in train_idx]
    )
    test_split_sha256 = _sha256_canonical(
        [{"visit_id": visit_ids[int(i)], "label": labels_raw[int(i)]} for i in test_idx]
    )

    x_train, y_train = x_all[train_idx], y_all[train_idx]
    x_test, y_test = x_all[test_idx], y_all[test_idx]

    def _build_pipeline() -> Pipeline:
        if model_kind == "knn":
            k_eff = max(1, min(int(knn_neighbors), int(x_train.shape[0]) - 1))
            clf: Any = KNeighborsClassifier(n_neighbors=k_eff, weights="distance")
        else:
            clf = RandomForestClassifier(
                n_estimators=max(10, min(int(n_estimators), 500)),
                random_state=seed,
                n_jobs=1,
            )
        return Pipeline([("scaler", StandardScaler()), ("clf", clf)])

    # Stratified k-fold CV strictly inside training set (scaler refitted per fold)
    train_class_counts = {lbl: int(np.sum(y_train == lbl)) for lbl in unique_labels}
    max_feasible_folds = min(train_class_counts.values())
    eff_folds = min(max(2, int(cv_folds)), max_feasible_folds) if max_feasible_folds >= 2 else 0

    cv_scores: list[float] = []
    cv_fold_hashes: list[str] = []
    if eff_folds >= 2:
        skf = StratifiedKFold(n_splits=eff_folds, shuffle=True, random_state=seed)
        for tr_sub, va_sub in skf.split(x_train, y_train):
            cv_fold_hashes.append(
                _sha256_canonical(
                    {
                        "train": [train_visit_ids[int(i)] for i in tr_sub],
                        "val": [train_visit_ids[int(i)] for i in va_sub],
                    }
                )
            )
            pipe_cv = _build_pipeline()
            pipe_cv.fit(x_train[tr_sub], y_train[tr_sub])
            preds_va = pipe_cv.predict(x_train[va_sub])
            acc_va = float(np.mean(preds_va == y_train[va_sub]))
            cv_scores.append(round(acc_va, 6))

    # Final model fit on training split ONLY; test split evaluated ONCE
    final_pipeline = _build_pipeline()
    final_pipeline.fit(x_train, y_train)
    scaler: StandardScaler = final_pipeline.named_steps["scaler"]
    scaler_n_samples_seen = int(getattr(scaler, "n_samples_seen_", 0))
    if scaler_n_samples_seen != int(x_train.shape[0]):  # pragma: no cover - defensive invariant
        raise RuntimeError(
            f"Scaler leakage check failed: saw {scaler_n_samples_seen} samples, expected {x_train.shape[0]}."
        )

    y_pred_test = [str(v) for v in final_pipeline.predict(x_test).tolist()]
    y_test_list = [str(v) for v in y_test.tolist()]
    y_train_list = [str(v) for v in y_train.tolist()]

    ml_report = evaluate_multiclass_classification(y_test_list, y_pred_test, unique_labels)

    # Mandatory non-ML baselines (RESEARCH_METHODOLOGY.md §4.1)
    bytes_train = np.asarray([total_bytes_col[int(i)] for i in train_idx], dtype=np.float64)
    bytes_test = np.asarray([total_bytes_col[int(i)] for i in test_idx], dtype=np.float64)
    y_pred_bytes = _simple_bytes_centroid_predict(bytes_train, y_train_list, bytes_test, unique_labels)
    bytes_baseline_report = evaluate_multiclass_classification(y_test_list, y_pred_bytes, unique_labels)

    # Majority-class baseline fitted on train set
    maj_label = max(train_class_counts.items(), key=lambda kv: kv[1])[0]
    y_pred_maj = [maj_label for _ in y_test_list]
    maj_baseline_report = evaluate_multiclass_classification(y_test_list, y_pred_maj, unique_labels)

    # Descriptive permutation importance on test set (never causal).
    # Batched single predict() over all (feature x repeat) permutations avoids joblib dispatch overhead.
    perm_items: list[dict[str, Any]] = []
    if x_test.shape[0] >= 2:
        n_repeats = 5
        n_test, n_feat = x_test.shape
        x_test_scaled = scaler.transform(x_test)
        clf_step = final_pipeline.named_steps["clf"]
        base_acc = float(np.mean(clf_step.predict(x_test_scaled) == y_test))
        rng_perm = np.random.default_rng(seed)

        active_feat_idx = [j for j in range(n_feat) if np.ptp(x_test_scaled[:, j]) > 0.0]
        imp_means = np.zeros(n_feat, dtype=np.float64)
        imp_stds = np.zeros(n_feat, dtype=np.float64)

        if active_feat_idx:
            blocks: list[np.ndarray] = []
            for j in active_feat_idx:
                for _ in range(n_repeats):
                    x_perm = x_test_scaled.copy()
                    x_perm[:, j] = x_test_scaled[rng_perm.permutation(n_test), j]
                    blocks.append(x_perm)
            batched_x = np.vstack(blocks)
            batched_preds = clf_step.predict(batched_x).reshape(len(active_feat_idx), n_repeats, n_test)
            matches = batched_preds == y_test[None, None, :]
            perm_accs = np.mean(matches, axis=2)
            drops = base_acc - perm_accs
            for pos, j in enumerate(active_feat_idx):
                imp_means[j] = float(np.mean(drops[pos]))
                imp_stds[j] = float(np.std(drops[pos]))

        ranked_idx = np.argsort(imp_means)[::-1][:12]
        for idx in ranked_idx:
            m_val = float(imp_means[int(idx)])
            s_val = float(imp_stds[int(idx)])
            perm_items.append(
                {
                    "feature": feature_names[int(idx)],
                    "importance_mean": round(m_val, 6) if math.isfinite(m_val) else 0.0,
                    "importance_std": round(s_val, 6) if math.isfinite(s_val) else 0.0,
                }
            )

    # Optional open-world binary evaluation (monitored vs unmonitored)
    open_world_eval: dict[str, Any] | None = None
    if open_world and "unmonitored" in unique_labels:
        y_bin_true = [0 if y == "unmonitored" else 1 for y in y_test_list]
        y_bin_pred = [0 if y == "unmonitored" else 1 for y in y_pred_test]
        y_bin_score: list[float] | None = None
        if hasattr(final_pipeline, "predict_proba"):
            proba = final_pipeline.predict_proba(x_test)
            classes_list = [str(c) for c in final_pipeline.classes_.tolist()]
            if "unmonitored" in classes_list:
                un_idx = classes_list.index("unmonitored")
                y_bin_score = [round(float(1.0 - row[un_idx]), 6) for row in proba]
        open_world_eval = evaluate_binary_detection(
            y_bin_true,
            y_bin_pred,
            y_bin_score,
            base_rates=open_world_base_rates or [0.001, 0.01, 0.05, 0.1, 0.5],
        )
        open_world_eval["unmonitored_site_ids"] = sorted(unmon_set)

    hyperparams: dict[str, Any] = {
        "model_kind": model_kind,
        "feature_set": feature_set,
        "cumul_points": cumul_points,
        "test_size": test_size,
        "cv_folds_requested": cv_folds,
        "cv_folds_executed": eff_folds,
        "seed": seed,
    }
    if model_kind == "random_forest":
        hyperparams["n_estimators"] = max(10, min(int(n_estimators), 500))
    else:
        hyperparams["n_neighbors"] = max(1, min(int(knn_neighbors), int(x_train.shape[0]) - 1))

    return {
        "mode": "inferred",
        "world": "open_world" if open_world else "closed_world",
        "model_kind": model_kind,
        "feature_set": feature_set,
        "feature_count": len(feature_names),
        "feature_names": feature_names,
        "hyperparameters": hyperparams,
        "library_versions": {
            "scikit_learn": sklearn.__version__,
            "numpy": np.__version__,
            "scipy": scipy.__version__,
        },
        "dataset_summary": {
            "total_sessions": n_sessions,
            "train_sessions": int(x_train.shape[0]),
            "test_sessions": int(x_test.shape[0]),
            "num_classes": n_classes,
            "class_counts": class_counts,
            "empty_packet_sessions": sum(1 for c in packet_counts if c == 0),
            "total_packets_analyzed": int(sum(packet_counts)),
            "dataset_sha256": dataset_sha256,
            "train_split_sha256": train_split_sha256,
            "test_split_sha256": test_split_sha256,
            "cv_fold_hashes": cv_fold_hashes,
        },
        "leakage_check": {
            "passed": True,
            "split_unit": "visit_session",
            "overlapping_sessions": 0,
            "scaler_fit_scope": "train_only",
            "scaler_samples_seen": scaler_n_samples_seen,
            "train_samples": int(x_train.shape[0]),
            "test_evaluated_once": True,
        },
        "cross_validation": {
            "folds": eff_folds,
            "fold_accuracies": cv_scores,
            "mean_accuracy": round(float(np.mean(cv_scores)), 6) if cv_scores else None,
            "std_accuracy": round(float(np.std(cv_scores, ddof=1)), 6) if len(cv_scores) >= 2 else 0.0,
        },
        "metrics": ml_report,
        "baselines": {
            "chance_accuracy": ml_report["chance_baseline"],
            "majority_class": {
                "label": maj_label,
                "accuracy": maj_baseline_report["accuracy"],
                "macro_f1": maj_baseline_report["macro_f1"],
            },
            "simple_total_bytes_centroid": {
                "accuracy": bytes_baseline_report["accuracy"],
                "macro_f1": bytes_baseline_report["macro_f1"],
                "macro_fpr": bytes_baseline_report["macro_fpr"],
            },
        },
        "open_world": open_world_eval,
        "feature_importance": {
            "method": "permutation_importance_test_set",
            "caveat": "Descriptive of test-set model reliance only; NOT causal.",
            "top_features": perm_items,
        },
        "limitations": list(FINGERPRINTING_LIMITATIONS),
    }
