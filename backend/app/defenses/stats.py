"""Statistical comparison helpers for Phase 10 Attack-vs-Defence evaluation (S29).

Implements seeded percentile bootstrap confidence intervals, Cliff's delta, Cohen's d,
Mann-Whitney U, Welch's t-test, and pre-set hypothesis threshold evaluation per
DEFENCE_LABORATORY.md §3 and RESEARCH_METHODOLOGY.md §2.
"""

from __future__ import annotations

import math
from typing import Any, Literal

import numpy as np
from scipy.stats import mannwhitneyu, ttest_ind

MIN_RECOMMENDED_REPETITIONS = 5


def _safe_float(val: float | np.floating[Any]) -> float | None:
    f = float(val)
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, 6)


def bootstrap_ci(
    values: list[float],
    *,
    stat: Literal["mean", "median"] = "mean",
    confidence: float = 0.95,
    n_resamples: int = 2000,
    seed: int = 42,
) -> tuple[float, float]:
    """Deterministic percentile bootstrap CI for mean or median."""
    if not values:
        return (0.0, 0.0)
    arr = np.asarray(values, dtype=np.float64)
    if arr.size == 1 or float(np.ptp(arr)) == 0.0:
        v = round(float(arr[0]), 6)
        return (v, v)

    rng = np.random.default_rng(seed)
    idx = rng.integers(0, arr.size, size=(n_resamples, arr.size))
    samples = arr[idx]
    stats = np.mean(samples, axis=1) if stat == "mean" else np.median(samples, axis=1)
    alpha = 1.0 - confidence
    lo, hi = np.percentile(stats, [100.0 * alpha / 2.0, 100.0 * (1.0 - alpha / 2.0)])
    return (round(float(lo), 6), round(float(hi), 6))


def bootstrap_diff_ci(
    group_a: list[float],
    group_b: list[float],
    *,
    confidence: float = 0.95,
    n_resamples: int = 2000,
    seed: int = 42,
) -> tuple[float, float]:
    """Seeded percentile bootstrap CI for `mean(group_b) - mean(group_a)`."""
    if not group_a or not group_b:
        return (0.0, 0.0)
    a = np.asarray(group_a, dtype=np.float64)
    b = np.asarray(group_b, dtype=np.float64)
    if float(np.ptp(a)) == 0.0 and float(np.ptp(b)) == 0.0:
        d = round(float(b[0] - a[0]), 6)
        return (d, d)

    rng = np.random.default_rng(seed)
    idx_a = rng.integers(0, a.size, size=(n_resamples, a.size))
    idx_b = rng.integers(0, b.size, size=(n_resamples, b.size))
    diffs = np.mean(b[idx_b], axis=1) - np.mean(a[idx_a], axis=1)
    alpha = 1.0 - confidence
    lo, hi = np.percentile(diffs, [100.0 * alpha / 2.0, 100.0 * (1.0 - alpha / 2.0)])
    return (round(float(lo), 6), round(float(hi), 6))


def cliffs_delta(group_a: list[float], group_b: list[float]) -> tuple[float, str]:
    """Non-parametric Cliff's delta measuring how often values in `group_b` exceed `group_a`.

    Returns `(delta, magnitude_label)` where `delta in [-1.0, 1.0]` (positive means B > A).
    Romano et al. (2006) magnitude thresholds: <0.147 negligible, <0.33 small, <0.474 medium, else large.
    """
    if not group_a or not group_b:
        return (0.0, "negligible")
    a = np.asarray(group_a, dtype=np.float64)
    b = np.asarray(group_b, dtype=np.float64)
    # Pairwise comparison matrix (len(b) x len(a))
    diff = b[:, None] - a[None, :]
    greater = int(np.sum(diff > 0.0))
    less = int(np.sum(diff < 0.0))
    delta = (greater - less) / float(a.size * b.size)
    abs_d = abs(delta)
    if abs_d < 0.147:
        mag = "negligible"
    elif abs_d < 0.33:
        mag = "small"
    elif abs_d < 0.474:
        mag = "medium"
    else:
        mag = "large"
    return (round(delta, 6), mag)


def cohens_d(group_a: list[float], group_b: list[float]) -> float | None:
    """Parametric Cohen's d = (mean(B) - mean(A)) / s_pooled using ddof=1."""
    if len(group_a) < 2 or len(group_b) < 2:
        return None
    a = np.asarray(group_a, dtype=np.float64)
    b = np.asarray(group_b, dtype=np.float64)
    mean_diff = float(np.mean(b) - np.mean(a))
    var_a = float(np.var(a, ddof=1))
    var_b = float(np.var(b, ddof=1))
    denom_df = (a.size - 1) + (b.size - 1)
    if denom_df <= 0:
        return None
    pooled_var = ((a.size - 1) * var_a + (b.size - 1) * var_b) / float(denom_df)
    if pooled_var <= 0.0:
        if mean_diff == 0.0:
            return 0.0
        return None
    return round(mean_diff / math.sqrt(pooled_var), 6)


def summarize_series(
    values: list[float],
    *,
    seed: int = 42,
    n_resamples: int = 2000,
) -> dict[str, Any]:
    """Compute descriptive statistics and seeded percentile bootstrap 95% CIs."""
    clean = [float(v) for v in values if v is not None and not math.isnan(float(v))]
    n = len(clean)
    if n == 0:
        return {
            "n": 0,
            "mean": None,
            "median": None,
            "std": None,
            "min": None,
            "max": None,
            "p5": None,
            "p25": None,
            "p75": None,
            "p95": None,
            "mean_ci_95": None,
            "median_ci_95": None,
            "ci_method": "percentile_bootstrap",
            "n_resamples": n_resamples,
        }

    arr = np.asarray(clean, dtype=np.float64)
    mean_ci = bootstrap_ci(clean, stat="mean", n_resamples=n_resamples, seed=seed)
    med_ci = bootstrap_ci(clean, stat="median", n_resamples=n_resamples, seed=seed + 1)
    p5, p25, p75, p95 = np.percentile(arr, [5, 25, 75, 95])
    return {
        "n": n,
        "mean": round(float(np.mean(arr)), 6),
        "median": round(float(np.median(arr)), 6),
        "std": round(float(np.std(arr, ddof=1)), 6) if n >= 2 else 0.0,
        "min": round(float(np.min(arr)), 6),
        "max": round(float(np.max(arr)), 6),
        "p5": round(float(p5), 6),
        "p25": round(float(p25), 6),
        "p75": round(float(p75), 6),
        "p95": round(float(p95), 6),
        "mean_ci_95": [mean_ci[0], mean_ci[1]],
        "median_ci_95": [med_ci[0], med_ci[1]],
        "ci_method": "percentile_bootstrap",
        "n_resamples": n_resamples,
    }


def compare_phase_samples(
    group_a: list[float],
    group_b: list[float],
    *,
    seed: int = 42,
    n_resamples: int = 2000,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Compare two experimental phases (B minus A) with CIs, effect sizes, and hypothesis tests."""
    clean_a = [float(v) for v in group_a if v is not None and not math.isnan(float(v))]
    clean_b = [float(v) for v in group_b if v is not None and not math.isnan(float(v))]
    if not clean_a or not clean_b:
        return {
            "n_a": len(clean_a),
            "n_b": len(clean_b),
            "delta_mean": None,
            "delta_median": None,
            "delta_mean_ci_95": None,
            "cliffs_delta": None,
            "cliffs_magnitude": "negligible",
            "cohens_d": None,
            "mann_whitney_u": None,
            "mann_whitney_p": None,
            "welch_t": None,
            "welch_p": None,
            "alpha": alpha,
            "statistically_significant": False,
        }

    arr_a = np.asarray(clean_a, dtype=np.float64)
    arr_b = np.asarray(clean_b, dtype=np.float64)
    delta_mean = round(float(np.mean(arr_b) - np.mean(arr_a)), 6)
    delta_median = round(float(np.median(arr_b) - np.median(arr_a)), 6)
    ci_lo, ci_hi = bootstrap_diff_ci(clean_a, clean_b, n_resamples=n_resamples, seed=seed)
    c_delta, c_mag = cliffs_delta(clean_a, clean_b)
    d_val = cohens_d(clean_a, clean_b)

    mw_u: float | None = None
    mw_p: float | None = None
    if len(clean_a) >= 2 and len(clean_b) >= 2:
        try:
            res_mw = mannwhitneyu(arr_b, arr_a, alternative="two-sided")
            mw_u = _safe_float(res_mw.statistic)
            mw_p = _safe_float(res_mw.pvalue)
        except ValueError:
            mw_u, mw_p = None, 1.0

    wt: float | None = None
    wp: float | None = None
    if len(clean_a) >= 2 and len(clean_b) >= 2:
        if float(np.ptp(arr_a)) == 0.0 and float(np.ptp(arr_b)) == 0.0:
            if delta_mean == 0.0:
                wt, wp = 0.0, 1.0
            else:
                # Zero-variance distinct constant distributions: non-parametric test governs
                wt, wp = None, None
        else:
            res_t = ttest_ind(arr_b, arr_a, equal_var=False)
            wt = _safe_float(res_t.statistic)
            wp = _safe_float(res_t.pvalue)

    primary_p = mw_p if mw_p is not None else wp
    sig = bool(primary_p is not None and primary_p < alpha)
    return {
        "n_a": len(clean_a),
        "n_b": len(clean_b),
        "delta_mean": delta_mean,
        "delta_median": delta_median,
        "delta_mean_ci_95": [ci_lo, ci_hi],
        "cliffs_delta": c_delta,
        "cliffs_magnitude": c_mag,
        "cohens_d": d_val,
        "mann_whitney_u": mw_u,
        "mann_whitney_p": mw_p,
        "welch_t": wt,
        "welch_p": wp,
        "alpha": alpha,
        "statistically_significant": sig,
    }


def evaluate_hypothesis(
    *,
    metric: str,
    direction: Literal["decrease", "increase"],
    min_effect_delta: float,
    alpha: float,
    repetitions: int,
    comparison: dict[str, Any],
    statement: str = "",
) -> dict[str, Any]:
    """Generate conclusion strictly against pre-set thresholds (DEFENCE_LABORATORY.md §3).

    Never asserts effectiveness unless R >= 5, p < alpha, and observed delta meets the pre-set
    threshold in the hypothesized direction; otherwise returns 'inconclusive'.
    """
    delta_mean = comparison.get("delta_mean")
    mw_p = comparison.get("mann_whitney_p")
    welch_p = comparison.get("welch_p")
    p_val = mw_p if mw_p is not None else welch_p
    p_source = "mann_whitney_u" if mw_p is not None else "welch_t"

    if repetitions < MIN_RECOMMENDED_REPETITIONS:
        return {
            "verdict": "inconclusive",
            "metric": metric,
            "direction": direction,
            "min_effect_delta": min_effect_delta,
            "alpha": alpha,
            "observed_delta_mean": delta_mean,
            "p_value": p_val,
            "p_test": p_source,
            "repetitions": repetitions,
            "statement": statement,
            "summary": (
                f"Inconclusive: repetitions R={repetitions} is below the recommended minimum "
                f"R >= {MIN_RECOMMENDED_REPETITIONS} required to support a statistical claim "
                f"(observed Δ {metric} = {delta_mean})."
            ),
        }

    if delta_mean is None or p_val is None:
        return {
            "verdict": "inconclusive",
            "metric": metric,
            "direction": direction,
            "min_effect_delta": min_effect_delta,
            "alpha": alpha,
            "observed_delta_mean": delta_mean,
            "p_value": p_val,
            "p_test": p_source,
            "repetitions": repetitions,
            "statement": statement,
            "summary": f"Inconclusive: insufficient numeric samples for '{metric}' to compute p-value.",
        }

    meets_direction = (
        (delta_mean <= -abs(min_effect_delta))
        if direction == "decrease"
        else (delta_mean >= abs(min_effect_delta))
    )
    opposite_direction = (
        (delta_mean >= abs(min_effect_delta))
        if direction == "decrease"
        else (delta_mean <= -abs(min_effect_delta))
    )

    if p_val < alpha and meets_direction:
        verdict = "hypothesis_supported"
        summary = (
            f"Pre-set threshold met: delta {metric} = {delta_mean:+.3f} "
            f"(target {direction} >= {abs(min_effect_delta):.3f}), "
            f"{p_source} p = {p_val:.6f} < alpha = {alpha} across R = {repetitions} repetitions."
        )
    elif p_val < alpha and opposite_direction:
        verdict = "regression"
        summary = (
            f"Opposite-direction significant shift: delta {metric} = {delta_mean:+.3f} "
            f"(expected {direction} >= {abs(min_effect_delta):.3f}), "
            f"{p_source} p = {p_val:.6f} < alpha = {alpha}."
        )
    else:
        verdict = "inconclusive"
        reasons: list[str] = []
        if p_val >= alpha:
            reasons.append(f"{p_source} p = {p_val:.6f} >= alpha = {alpha}")
        if not meets_direction:
            reasons.append(
                f"delta {metric} = {delta_mean:+.3f} did not meet pre-set "
                f"{direction} >= {abs(min_effect_delta):.3f}"
            )
        summary = f"Inconclusive: {'; '.join(reasons)} (R = {repetitions})."

    return {
        "verdict": verdict,
        "metric": metric,
        "direction": direction,
        "min_effect_delta": min_effect_delta,
        "alpha": alpha,
        "observed_delta_mean": delta_mean,
        "p_value": p_val,
        "p_test": p_source,
        "repetitions": repetitions,
        "statement": statement,
        "summary": summary,
    }
