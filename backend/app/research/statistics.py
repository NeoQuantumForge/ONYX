"""Core statistical analysis engine for ONYX Phase 11 Research Engine.

Implements every statistical primitive specified in RESEARCH_METHODOLOGY.md §2-§3:
  - Descriptive statistics (mean, median, ddof=1 std/variance, p5..p99, min/max, n - no silent imputation)
  - Confidence intervals: Student t-interval, seeded percentile bootstrap (mean/median/p95/ratios/diffs),
    and Wilson score CI for proportions / connection stability
  - Censored recovery time summarization
  - Correlation: Pearson r + Fisher-z CI (raw & autocorrelation-adjusted n_eff) + block bootstrap CI;
    Spearman rho + bootstrap / block bootstrap CI
  - Cross-correlation: normalized mean-removed over lags ±L with circular-shift surrogate significance test
  - Optional banded Dynamic Time Warping (DTW) distance
  - Time-series utilities: fixed-bin resampling, rolling stats, EWMA, two-sided CUSUM change-point detection
  - Distribution comparison: 2-sample KS, Mann-Whitney U, Welch's t, Cliff's delta, Cohen's d,
    and Holm-Bonferroni multiple-comparison p-value adjustment
  - Detection & classification evaluation: TP/FP/TN/FN, precision, recall, F1, FPR, confusion matrix,
    ROC/AUC, PR/AP curves, and base-rate-adjusted precision
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any, Literal

import numpy as np
from scipy import stats as scipy_stats
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    precision_recall_curve,
    precision_recall_fscore_support,
    roc_auc_score,
    roc_curve,
)


def _safe_float(val: float | int | np.floating[Any] | None, digits: int = 6) -> float | None:
    if val is None:
        return None
    f = float(val)
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, digits)


def _clean_values(values: Sequence[float | int | None]) -> tuple[np.ndarray, int]:
    """Filter None/NaN/Inf without silent imputation; return `(clean_array, missing_count)`."""
    clean: list[float] = []
    missing = 0
    for v in values:
        if v is None:
            missing += 1
            continue
        f = float(v)
        if math.isnan(f) or math.isinf(f):
            missing += 1
            continue
        clean.append(f)
    return np.asarray(clean, dtype=np.float64), missing


def t_confidence_interval(
    values: Sequence[float | int | None],
    *,
    confidence: float = 0.95,
) -> tuple[float, float] | None:
    """Two-sided Student t confidence interval for the sample mean (ddof=1)."""
    arr, _ = _clean_values(values)
    n = int(arr.size)
    if n < 2:
        return None
    mean = float(np.mean(arr))
    std = float(np.std(arr, ddof=1))
    if std == 0.0:
        r = round(mean, 6)
        return (r, r)
    se = std / math.sqrt(n)
    alpha = 1.0 - confidence
    t_crit = float(scipy_stats.t.ppf(1.0 - alpha / 2.0, df=n - 1))
    return (round(mean - t_crit * se, 6), round(mean + t_crit * se, 6))


def bootstrap_ci(
    values: Sequence[float | int | None],
    *,
    stat: Literal["mean", "median", "p95", "p99", "std"] = "mean",
    confidence: float = 0.95,
    n_resamples: int = 2000,
    seed: int = 42,
) -> tuple[float, float] | None:
    """Deterministic seeded percentile bootstrap confidence interval."""
    arr, _ = _clean_values(values)
    n = int(arr.size)
    if n == 0:
        return None
    if n == 1 or float(np.ptp(arr)) == 0.0:
        if stat == "std":
            return (0.0, 0.0)
        v = round(float(arr[0]), 6)
        return (v, v)

    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_resamples, n))
    samples = arr[idx]
    if stat == "mean":
        dist = np.mean(samples, axis=1)
    elif stat == "median":
        dist = np.median(samples, axis=1)
    elif stat == "p95":
        dist = np.percentile(samples, 95, axis=1)
    elif stat == "p99":
        dist = np.percentile(samples, 99, axis=1)
    elif stat == "std":
        dist = np.std(samples, axis=1, ddof=1)
    else:  # pragma: no cover - guarded by Literal
        dist = np.mean(samples, axis=1)

    alpha = 1.0 - confidence
    lo, hi = np.percentile(dist, [100.0 * alpha / 2.0, 100.0 * (1.0 - alpha / 2.0)])
    return (round(float(lo), 6), round(float(hi), 6))


def bootstrap_diff_ci(
    group_a: Sequence[float | int | None],
    group_b: Sequence[float | int | None],
    *,
    stat: Literal["mean", "median"] = "mean",
    confidence: float = 0.95,
    n_resamples: int = 2000,
    seed: int = 42,
) -> tuple[float, float] | None:
    """Seeded percentile bootstrap CI for `stat(group_b) - stat(group_a)`."""
    a, _ = _clean_values(group_a)
    b, _ = _clean_values(group_b)
    if a.size == 0 or b.size == 0:
        return None
    if float(np.ptp(a)) == 0.0 and float(np.ptp(b)) == 0.0:
        d = round(float(b[0] - a[0]), 6)
        return (d, d)

    rng = np.random.default_rng(seed)
    idx_a = rng.integers(0, a.size, size=(n_resamples, a.size))
    idx_b = rng.integers(0, b.size, size=(n_resamples, b.size))
    if stat == "median":
        diffs = np.median(b[idx_b], axis=1) - np.median(a[idx_a], axis=1)
    else:
        diffs = np.mean(b[idx_b], axis=1) - np.mean(a[idx_a], axis=1)
    alpha = 1.0 - confidence
    lo, hi = np.percentile(diffs, [100.0 * alpha / 2.0, 100.0 * (1.0 - alpha / 2.0)])
    return (round(float(lo), 6), round(float(hi), 6))


def bootstrap_ratio_ci(
    numerator: Sequence[float | int | None],
    denominator: Sequence[float | int | None],
    *,
    confidence: float = 0.95,
    n_resamples: int = 2000,
    seed: int = 42,
) -> tuple[float, float] | None:
    """Seeded percentile bootstrap CI for `mean(numerator) / mean(denominator)`."""
    num, _ = _clean_values(numerator)
    den, _ = _clean_values(denominator)
    if num.size == 0 or den.size == 0:
        return None
    rng = np.random.default_rng(seed)
    idx_n = rng.integers(0, num.size, size=(n_resamples, num.size))
    idx_d = rng.integers(0, den.size, size=(n_resamples, den.size))
    mean_n = np.mean(num[idx_n], axis=1)
    mean_d = np.mean(den[idx_d], axis=1)
    valid = np.abs(mean_d) > 1e-12
    if not np.any(valid):
        return None
    ratios = mean_n[valid] / mean_d[valid]
    alpha = 1.0 - confidence
    lo, hi = np.percentile(ratios, [100.0 * alpha / 2.0, 100.0 * (1.0 - alpha / 2.0)])
    return (round(float(lo), 6), round(float(hi), 6))


def wilson_score_ci(
    successes: int,
    total: int,
    *,
    confidence: float = 0.95,
) -> dict[str, Any]:
    """Wilson score interval for binomial proportions (connection stability per RESEARCH_METHODOLOGY §3)."""
    if total <= 0:
        return {
            "successes": successes,
            "total": total,
            "proportion": None,
            "ci_95": None,
            "rate_per_100": None,
            "rate_per_100_ci_95": None,
            "method": "wilson_score",
        }
    k = max(0, min(int(successes), int(total)))
    n = float(total)
    p = k / n
    z = float(scipy_stats.norm.ppf(1.0 - (1.0 - confidence) / 2.0))
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)) / denom
    lo = max(0.0, center - half)
    hi = min(1.0, center + half)
    return {
        "successes": k,
        "total": int(total),
        "proportion": round(p, 6),
        "ci_95": [round(lo, 6), round(hi, 6)],
        "rate_per_100": round(p * 100.0, 4),
        "rate_per_100_ci_95": [round(lo * 100.0, 4), round(hi * 100.0, 4)],
        "method": "wilson_score",
    }


def recovery_time_summary(
    *,
    fault_cleared_s: float,
    first_success_s: float | None,
    window_s: float,
) -> dict[str, Any]:
    """Summarize recovery time with strict right-censoring (RESEARCH_METHODOLOGY.md §3)."""
    if first_success_s is None or (first_success_s - fault_cleared_s) > window_s:
        return {
            "recovered": False,
            "censored": True,
            "recovery_s": None,
            "window_s": round(window_s, 4),
            "display": f"> {window_s:.2f} s",
        }
    delta = max(0.0, first_success_s - fault_cleared_s)
    return {
        "recovered": True,
        "censored": False,
        "recovery_s": round(delta, 4),
        "window_s": round(window_s, 4),
        "display": f"{delta:.3f} s",
    }


def descriptive_stats(
    values: Sequence[float | int | None],
    *,
    seed: int = 42,
    n_resamples: int = 2000,
    confidence: float = 0.95,
) -> dict[str, Any]:
    """Full descriptive summary with explicit n, missing_count, t-CI, and seeded bootstrap CIs."""
    arr, missing = _clean_values(values)
    n = int(arr.size)
    if n == 0:
        return {
            "n": 0,
            "missing_count": missing,
            "mean": None,
            "median": None,
            "std": None,
            "variance": None,
            "min": None,
            "max": None,
            "p5": None,
            "p25": None,
            "p50": None,
            "p75": None,
            "p95": None,
            "p99": None,
            "mean_t_ci": None,
            "mean_bootstrap_ci": None,
            "median_bootstrap_ci": None,
            "confidence": confidence,
            "ci_methods": {"mean_parametric": "t_interval", "nonparametric": "percentile_bootstrap"},
            "n_resamples": n_resamples,
            "seed": seed,
        }

    p5, p25, p50, p75, p95, p99 = np.percentile(arr, [5, 25, 50, 75, 95, 99])
    t_ci = t_confidence_interval(arr.tolist(), confidence=confidence)
    b_mean_ci = bootstrap_ci(
        arr.tolist(), stat="mean", confidence=confidence, n_resamples=n_resamples, seed=seed
    )
    b_med_ci = bootstrap_ci(
        arr.tolist(), stat="median", confidence=confidence, n_resamples=n_resamples, seed=seed + 1
    )
    std_val = round(float(np.std(arr, ddof=1)), 6) if n >= 2 else None
    var_val = round(float(np.var(arr, ddof=1)), 6) if n >= 2 else None

    return {
        "n": n,
        "missing_count": missing,
        "mean": round(float(np.mean(arr)), 6),
        "median": round(float(np.median(arr)), 6),
        "std": std_val,
        "variance": var_val,
        "min": round(float(np.min(arr)), 6),
        "max": round(float(np.max(arr)), 6),
        "p5": round(float(p5), 6),
        "p25": round(float(p25), 6),
        "p50": round(float(p50), 6),
        "p75": round(float(p75), 6),
        "p95": round(float(p95), 6),
        "p99": round(float(p99), 6),
        "mean_t_ci": [t_ci[0], t_ci[1]] if t_ci is not None else None,
        "mean_bootstrap_ci": [b_mean_ci[0], b_mean_ci[1]] if b_mean_ci is not None else None,
        "median_bootstrap_ci": [b_med_ci[0], b_med_ci[1]] if b_med_ci is not None else None,
        "confidence": confidence,
        "ci_methods": {"mean_parametric": "t_interval", "nonparametric": "percentile_bootstrap"},
        "n_resamples": n_resamples,
        "seed": seed,
    }


def lag1_autocorrelation(values: np.ndarray) -> float:
    """Compute sample lag-1 autocorrelation for effective-sample-size correction."""
    if values.size < 3:
        return 0.0
    x0 = values[:-1]
    x1 = values[1:]
    if float(np.std(x0)) == 0.0 or float(np.std(x1)) == 0.0:
        return 0.0
    r = float(np.corrcoef(x0, x1)[0, 1])
    if math.isnan(r) or math.isinf(r):
        return 0.0
    return max(-0.99, min(0.99, r))


def _moving_block_indices(n: int, block_size: int, n_resamples: int, rng: np.random.Generator) -> np.ndarray:
    """Generate moving-block bootstrap index matrix of shape `(n_resamples, n)`."""
    b = max(1, min(block_size, n))
    n_blocks = math.ceil(n / b)
    max_start = max(1, n - b + 1)
    starts = rng.integers(0, max_start, size=(n_resamples, n_blocks))
    offsets = np.arange(b, dtype=np.int64)[None, None, :]
    idx = (starts[:, :, None] + offsets).reshape(n_resamples, n_blocks * b)[:, :n]
    return idx


def _fisher_z_ci(r: float, n_eff: float, confidence: float) -> tuple[float, float] | None:
    if n_eff <= 3.0 or math.isnan(r):
        return None
    clamped = max(-0.999999, min(0.999999, r))
    z = math.atanh(clamped)
    z_crit = float(scipy_stats.norm.ppf(1.0 - (1.0 - confidence) / 2.0))
    se = 1.0 / math.sqrt(n_eff - 3.0)
    lo = math.tanh(z - z_crit * se)
    hi = math.tanh(z + z_crit * se)
    return (round(lo, 6), round(hi, 6))


def _paired_clean(
    x: Sequence[float | int | None], y: Sequence[float | int | None]
) -> tuple[np.ndarray, np.ndarray, int]:
    """Filter paired lists without silent imputation (drop pair if either entry is missing/NaN)."""
    m = min(len(x), len(y))
    xs: list[float] = []
    ys: list[float] = []
    dropped = abs(len(x) - len(y))
    for i in range(m):
        xi = x[i]
        yi = y[i]
        if xi is None or yi is None:
            dropped += 1
            continue
        fx = float(xi)
        fy = float(yi)
        if not (math.isfinite(fx) and math.isfinite(fy)):
            dropped += 1
            continue
        xs.append(fx)
        ys.append(fy)
    return np.asarray(xs, dtype=np.float64), np.asarray(ys, dtype=np.float64), dropped


def pearson_with_ci(
    x: Sequence[float | int | None],
    y: Sequence[float | int | None],
    *,
    confidence: float = 0.95,
    seed: int = 42,
    n_resamples: int = 1000,
    block_size: int | None = None,
) -> dict[str, Any]:
    """Pearson r with Fisher-z CI, autocorrelation-adjusted n_eff CI, and moving-block bootstrap CI."""
    ax, ay, dropped = _paired_clean(x, y)
    n = int(ax.size)
    if n < 3 or float(np.std(ax)) == 0.0 or float(np.std(ay)) == 0.0:
        return {
            "n": n,
            "dropped_pairs": dropped,
            "r": None,
            "p_value": None,
            "fisher_z_ci": None,
            "effective_n": float(n),
            "effective_fisher_z_ci": None,
            "block_bootstrap_ci": None,
            "block_size": block_size or max(1, round(n ** (1.0 / 3.0))),
            "lag1_autocorr_x": 0.0,
            "lag1_autocorr_y": 0.0,
            "ci_method": "fisher_z_and_moving_block_bootstrap",
            "autocorrelation_caveat": "Insufficient variance or sample size (n < 3) for Pearson correlation.",
        }

    res = scipy_stats.pearsonr(ax, ay)
    r_val = float(res.statistic)
    p_val = float(res.pvalue)
    r1_x = lag1_autocorrelation(ax)
    r1_y = lag1_autocorrelation(ay)
    prod = r1_x * r1_y
    n_eff = float(n) * (1.0 - prod) / max(1e-6, (1.0 + prod))
    n_eff = max(3.01, min(float(n), n_eff))

    raw_ci = _fisher_z_ci(r_val, float(n), confidence)
    eff_ci = _fisher_z_ci(r_val, n_eff, confidence)

    b_size = (
        block_size if (block_size is not None and block_size >= 1) else max(2, round(n ** (1.0 / 3.0)))
    )
    rng = np.random.default_rng(seed)
    idx = _moving_block_indices(n, b_size, n_resamples, rng)
    bx = ax[idx]
    by = ay[idx]
    bx_c = bx - np.mean(bx, axis=1, keepdims=True)
    by_c = by - np.mean(by, axis=1, keepdims=True)
    denom = np.sqrt(np.sum(bx_c * bx_c, axis=1) * np.sum(by_c * by_c, axis=1))
    valid = denom > 1e-12
    bb_ci: tuple[float, float] | None = None
    if np.any(valid):
        rs = np.sum(bx_c[valid] * by_c[valid], axis=1) / denom[valid]
        alpha = 1.0 - confidence
        lo, hi = np.percentile(rs, [100.0 * alpha / 2.0, 100.0 * (1.0 - alpha / 2.0)])
        bb_ci = (round(float(lo), 6), round(float(hi), 6))

    return {
        "n": n,
        "dropped_pairs": dropped,
        "r": _safe_float(r_val),
        "p_value": _safe_float(p_val),
        "fisher_z_ci": [raw_ci[0], raw_ci[1]] if raw_ci is not None else None,
        "effective_n": round(n_eff, 2),
        "effective_fisher_z_ci": [eff_ci[0], eff_ci[1]] if eff_ci is not None else None,
        "block_bootstrap_ci": [bb_ci[0], bb_ci[1]] if bb_ci is not None else None,
        "block_size": b_size,
        "lag1_autocorr_x": round(r1_x, 4),
        "lag1_autocorr_y": round(r1_y, 4),
        "ci_method": "fisher_z_and_moving_block_bootstrap",
        "autocorrelation_caveat": (
            f"Raw Fisher-z assumes i.i.d. bins; lag-1 autocorrelation (r1_x={r1_x:.2f}, r1_y={r1_y:.2f}) "
            f"reduces effective sample size from n={n} to n_eff={n_eff:.1f}. Use block-bootstrap CI "
            f"(block={b_size}) for time-series inference."
        ),
    }


def spearman_with_ci(
    x: Sequence[float | int | None],
    y: Sequence[float | int | None],
    *,
    confidence: float = 0.95,
    seed: int = 42,
    n_resamples: int = 1000,
    block_size: int | None = None,
) -> dict[str, Any]:
    """Spearman rank correlation with seeded i.i.d. and moving-block bootstrap CIs."""
    ax, ay, dropped = _paired_clean(x, y)
    n = int(ax.size)
    if n < 3 or float(np.std(ax)) == 0.0 or float(np.std(ay)) == 0.0:
        return {
            "n": n,
            "dropped_pairs": dropped,
            "rho": None,
            "p_value": None,
            "bootstrap_ci": None,
            "block_bootstrap_ci": None,
            "block_size": block_size or max(1, round(n ** (1.0 / 3.0))),
            "ci_method": "percentile_and_moving_block_bootstrap",
        }

    res = scipy_stats.spearmanr(ax, ay)
    rho = float(res.statistic)
    p_val = float(res.pvalue)
    rng = np.random.default_rng(seed)

    def _batch_spearman(indices: np.ndarray) -> tuple[float, float] | None:
        vals: list[float] = []
        for row_idx in indices:
            sx = ax[row_idx]
            sy = ay[row_idx]
            if float(np.std(sx)) == 0.0 or float(np.std(sy)) == 0.0:
                continue
            rx = scipy_stats.rankdata(sx)
            ry = scipy_stats.rankdata(sy)
            rxc = rx - np.mean(rx)
            ryc = ry - np.mean(ry)
            den = math.sqrt(float(np.sum(rxc * rxc) * np.sum(ryc * ryc)))
            if den > 1e-12:
                vals.append(float(np.sum(rxc * ryc)) / den)
        if not vals:
            return None
        alpha = 1.0 - confidence
        lo, hi = np.percentile(vals, [100.0 * alpha / 2.0, 100.0 * (1.0 - alpha / 2.0)])
        return (round(float(lo), 6), round(float(hi), 6))

    # Bound rank bootstrap iterations to keep latency interactive while retaining precision
    eff_resamples = min(n_resamples, 1000)
    iid_idx = rng.integers(0, n, size=(eff_resamples, n))
    b_size = (
        block_size if (block_size is not None and block_size >= 1) else max(2, round(n ** (1.0 / 3.0)))
    )
    blk_idx = _moving_block_indices(n, b_size, eff_resamples, rng)

    iid_ci = _batch_spearman(iid_idx)
    blk_ci = _batch_spearman(blk_idx)
    return {
        "n": n,
        "dropped_pairs": dropped,
        "rho": _safe_float(rho),
        "p_value": _safe_float(p_val),
        "bootstrap_ci": [iid_ci[0], iid_ci[1]] if iid_ci is not None else None,
        "block_bootstrap_ci": [blk_ci[0], blk_ci[1]] if blk_ci is not None else None,
        "block_size": b_size,
        "ci_method": "percentile_and_moving_block_bootstrap",
    }


def normalized_cross_correlation(
    x: Sequence[float | int | None],
    y: Sequence[float | int | None],
    *,
    max_lag: int = 20,
    n_surrogates: int = 500,
    seed: int = 42,
) -> dict[str, Any]:
    """Normalized, mean-removed cross-correlation over lags [-L, +L].

    Convention: positive lag `k > 0` means `y[t + k]` aligns with `x[t]`
    (i.e. exit series `y` lags entry series `x` by `+k` bins).
    Significance is evaluated via circular-shift surrogate test preserving each series' autocorrelation.
    """
    ax, ay, dropped = _paired_clean(x, y)
    n = int(ax.size)
    eff_max_lag = max(0, min(int(max_lag), max(0, n - 3)))
    if n < 4 or float(np.std(ax)) == 0.0 or float(np.std(ay)) == 0.0:
        return {
            "n": n,
            "dropped_pairs": dropped,
            "max_lag": eff_max_lag,
            "lags": [],
            "values": [],
            "peak_r": None,
            "best_lag": 0,
            "surrogate_p_value": None,
            "n_surrogates": n_surrogates,
            "method": "normalized_mean_removed_xcorr_circular_surrogate",
        }

    xc = ax - np.mean(ax)
    yc = ay - np.mean(ay)
    denom_full = math.sqrt(float(np.sum(xc * xc) * np.sum(yc * yc)))

    def _xcorr_curve(u: np.ndarray, v: np.ndarray) -> tuple[list[int], list[float]]:
        lags: list[int] = []
        vals: list[float] = []
        for lag in range(-eff_max_lag, eff_max_lag + 1):
            if lag > 0:
                us = u[:-lag]
                vs = v[lag:]
            elif lag < 0:
                us = u[-lag:]
                vs = v[:lag]
            else:
                us = u
                vs = v
            if us.size < 2:
                vals.append(0.0)
                lags.append(lag)
                continue
            us_c = us - np.mean(us)
            vs_c = vs - np.mean(vs)
            d = math.sqrt(float(np.sum(us_c * us_c) * np.sum(vs_c * vs_c)))
            r_lag = float(np.sum(us_c * vs_c)) / d if d > 1e-12 else 0.0
            lags.append(lag)
            vals.append(round(r_lag, 6))
        return lags, vals

    lags, vals = _xcorr_curve(xc, yc)
    if not vals or denom_full <= 1e-12:
        return {
            "n": n,
            "dropped_pairs": dropped,
            "max_lag": eff_max_lag,
            "lags": lags,
            "values": vals,
            "peak_r": 0.0,
            "best_lag": 0,
            "surrogate_p_value": 1.0,
            "n_surrogates": n_surrogates,
            "method": "normalized_mean_removed_xcorr_circular_surrogate",
        }

    # Pick maximum positive correlation (entry -> exit traffic correlation is positively signed);
    # also report peak_abs_r for completeness.
    best_idx = int(np.argmax(vals))
    peak_r = float(vals[best_idx])
    best_lag = int(lags[best_idx])
    peak_abs_idx = int(np.argmax(np.abs(vals)))
    peak_abs_r = float(vals[peak_abs_idx])

    # Circular-shift surrogate null test preserving autocorrelation structure
    rng = np.random.default_rng(seed)
    min_shift = min(n // 2, max(eff_max_lag + 1, 2))
    high_shift = max(min_shift + 1, n - min_shift)
    exceed = 0
    if n_surrogates > 0 and high_shift > min_shift:
        shifts = rng.integers(min_shift, high_shift, size=n_surrogates)
        for sh in shifts:
            rolled_y = np.roll(yc, int(sh))
            _, s_vals = _xcorr_curve(xc, rolled_y)
            if s_vals and max(s_vals) >= peak_r:
                exceed += 1
        p_surr = (exceed + 1.0) / float(n_surrogates + 1.0)
    else:
        p_surr = 1.0

    return {
        "n": n,
        "dropped_pairs": dropped,
        "max_lag": eff_max_lag,
        "lags": lags,
        "values": vals,
        "peak_r": round(peak_r, 6),
        "best_lag": best_lag,
        "peak_abs_r": round(peak_abs_r, 6),
        "peak_abs_lag": int(lags[peak_abs_idx]),
        "surrogate_p_value": round(p_surr, 6),
        "n_surrogates": n_surrogates,
        "method": "normalized_mean_removed_xcorr_circular_surrogate",
    }


def dtw_distance(
    x: Sequence[float | int | None],
    y: Sequence[float | int | None],
    *,
    window: int | None = None,
    max_len: int = 250,
) -> float | None:
    """Normalized Sakoe-Chiba banded Dynamic Time Warping distance on z-scored series."""
    ax, _ = _clean_values(x)
    ay, _ = _clean_values(y)
    if ax.size < 2 or ay.size < 2:
        return None
    if ax.size > max_len:
        ax = np.interp(np.linspace(0, ax.size - 1, max_len), np.arange(ax.size), ax)
    if ay.size > max_len:
        ay = np.interp(np.linspace(0, ay.size - 1, max_len), np.arange(ay.size), ay)
    sx = float(np.std(ax))
    sy = float(np.std(ay))
    zx = (ax - float(np.mean(ax))) / sx if sx > 1e-12 else np.zeros_like(ax)
    zy = (ay - float(np.mean(ay))) / sy if sy > 1e-12 else np.zeros_like(ay)

    n, m = int(zx.size), int(zy.size)
    w = max(abs(n - m), window if window is not None else max(10, int(0.2 * max(n, m))))
    dp = np.full((n + 1, m + 1), np.inf, dtype=np.float64)
    dp[0, 0] = 0.0
    for i in range(1, n + 1):
        j_start = max(1, i - w)
        j_end = min(m, i + w)
        zi = float(zx[i - 1])
        for j in range(j_start, j_end + 1):
            cost = abs(zi - float(zy[j - 1]))
            dp[i, j] = cost + min(dp[i - 1, j], dp[i, j - 1], dp[i - 1, j - 1])
    dist = float(dp[n, m]) / float(n + m)
    return _safe_float(dist)


def resample_to_bins(
    timestamps_s: list[float],
    weights: list[float] | None = None,
    *,
    bin_ms: float = 100.0,
    t_start: float | None = None,
    t_end: float | None = None,
) -> tuple[list[float], list[float]]:
    """Resample event/packet timestamps into uniform bins of width `bin_ms`."""
    if bin_ms <= 0:
        raise ValueError("bin_ms must be positive")
    if not timestamps_s and (t_start is None or t_end is None):
        return ([], [])
    ts = np.asarray(timestamps_s, dtype=np.float64)
    w = np.ones_like(ts) if weights is None else np.asarray(weights, dtype=np.float64)
    start = float(t_start) if t_start is not None else float(np.min(ts))
    end = float(t_end) if t_end is not None else float(np.max(ts))
    bin_s = bin_ms / 1000.0
    n_bins = max(1, math.ceil(max(end - start, bin_s) / bin_s))
    edges = start + np.arange(n_bins + 1, dtype=np.float64) * bin_s
    hist, _ = np.histogram(ts, bins=edges, weights=w)
    centers = [round(float(edges[i] - start), 6) for i in range(n_bins)]
    return (centers, [round(float(v), 6) for v in hist])


def rolling_stats(values: list[float], *, window: int = 5) -> dict[str, list[float]]:
    """Causal rolling mean and sample standard deviation (ddof=1 where window >= 2)."""
    w = max(1, int(window))
    arr = np.asarray(values, dtype=np.float64)
    means: list[float] = []
    stds: list[float] = []
    for i in range(arr.size):
        slice_arr = arr[max(0, i - w + 1) : i + 1]
        means.append(round(float(np.mean(slice_arr)), 6))
        stds.append(round(float(np.std(slice_arr, ddof=1)), 6) if slice_arr.size >= 2 else 0.0)
    return {"window": [float(w)], "rolling_mean": means, "rolling_std": stds}


def ewma_series(values: list[float], *, alpha: float = 0.3) -> list[float]:
    """Exponentially Weighted Moving Average."""
    if not values:
        return []
    a = max(0.01, min(1.0, float(alpha)))
    out = [round(float(values[0]), 6)]
    prev = float(values[0])
    for v in values[1:]:
        prev = a * float(v) + (1.0 - a) * prev
        out.append(round(prev, 6))
    return out


def cusum_changepoints(
    values: list[float],
    *,
    threshold_sigma: float = 4.0,
    drift_sigma: float = 0.5,
    baseline_len: int | None = None,
) -> dict[str, Any]:
    """Two-sided standardized CUSUM change-point detector (RESEARCH_METHODOLOGY.md §2)."""
    if not values:
        return {
            "baseline_mean": None,
            "baseline_std": None,
            "threshold_sigma": threshold_sigma,
            "drift_sigma": drift_sigma,
            "pos_cusum": [],
            "neg_cusum": [],
            "changepoint_indices": [],
        }
    arr = np.asarray(values, dtype=np.float64)
    b_len = baseline_len if (baseline_len is not None and baseline_len >= 2) else max(2, arr.size // 3)
    b_slice = arr[: min(b_len, arr.size)]
    mu = float(np.mean(b_slice))
    sigma = float(np.std(b_slice, ddof=1)) if b_slice.size >= 2 else 1.0
    if sigma < 1e-9:
        sigma = max(1e-6, float(np.std(arr, ddof=1)) if arr.size >= 2 else 1.0)
    if sigma < 1e-9:
        sigma = 1.0

    pos: list[float] = []
    neg: list[float] = []
    cps: list[int] = []
    s_pos = 0.0
    s_neg = 0.0
    for idx, val in enumerate(arr):
        z = (float(val) - mu) / sigma
        s_pos = max(0.0, s_pos + z - drift_sigma)
        s_neg = max(0.0, s_neg - z - drift_sigma)
        pos.append(round(s_pos, 6))
        neg.append(round(s_neg, 6))
        if s_pos > threshold_sigma or s_neg > threshold_sigma:
            cps.append(idx)
            s_pos = 0.0
            s_neg = 0.0

    return {
        "baseline_mean": round(mu, 6),
        "baseline_std": round(sigma, 6),
        "threshold_sigma": threshold_sigma,
        "drift_sigma": drift_sigma,
        "pos_cusum": pos,
        "neg_cusum": neg,
        "changepoint_indices": cps,
    }


def cliffs_delta(
    group_a: Sequence[float | int | None], group_b: Sequence[float | int | None]
) -> tuple[float, str]:
    """Non-parametric Cliff's delta (B vs A) with Romano et al. (2006) magnitude bands."""
    a, _ = _clean_values(group_a)
    b, _ = _clean_values(group_b)
    if a.size == 0 or b.size == 0:
        return (0.0, "negligible")
    # Vectorized exact computation for moderate sizes; sort-based O((n+m)log m) for large captures
    if a.size * b.size <= 1_000_000:
        diff = b[:, None] - a[None, :]
        greater = int(np.sum(diff > 0.0))
        less = int(np.sum(diff < 0.0))
    else:
        a_sorted = np.sort(a)
        less_count = int(np.sum(np.searchsorted(a_sorted, b, side="left")))
        le_count = int(np.sum(np.searchsorted(a_sorted, b, side="right")))
        greater = less_count
        less = int(a.size * b.size) - le_count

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


def cohens_d(
    group_a: Sequence[float | int | None], group_b: Sequence[float | int | None]
) -> float | None:
    """Parametric Cohen's d = (mean(B) - mean(A)) / s_pooled using ddof=1."""
    a, _ = _clean_values(group_a)
    b, _ = _clean_values(group_b)
    if a.size < 2 or b.size < 2:
        return None
    mean_diff = float(np.mean(b) - np.mean(a))
    var_a = float(np.var(a, ddof=1))
    var_b = float(np.var(b, ddof=1))
    denom_df = (a.size - 1) + (b.size - 1)
    if denom_df <= 0:
        return None
    pooled_var = ((a.size - 1) * var_a + (b.size - 1) * var_b) / float(denom_df)
    if pooled_var <= 0.0:
        return 0.0 if mean_diff == 0.0 else None
    return round(mean_diff / math.sqrt(pooled_var), 6)


def holm_bonferroni(p_values: list[float | None]) -> list[float | None]:
    """Holm-Bonferroni step-down multiple-comparison p-value adjustment.

    Preserves input ordering and leaves None entries as None.
    """
    indexed = [(i, float(p)) for i, p in enumerate(p_values) if p is not None and math.isfinite(float(p))]
    m = len(indexed)
    if m == 0:
        return [None for _ in p_values]
    indexed.sort(key=lambda pair: pair[1])
    adjusted: list[float | None] = [None for _ in p_values]
    running_max = 0.0
    for rank, (orig_idx, p_val) in enumerate(indexed):
        mult = m - rank
        adj = min(1.0, max(running_max, p_val * mult))
        running_max = adj
        adjusted[orig_idx] = round(adj, 6)
    return adjusted


def compare_distributions(
    group_a: Sequence[float | int | None],
    group_b: Sequence[float | int | None],
    *,
    alpha: float = 0.05,
    seed: int = 42,
    n_resamples: int = 2000,
) -> dict[str, Any]:
    """Compare two distributions (B minus A) via KS, Mann-Whitney U, Welch's t, Cliff's delta, Cohen's d."""
    a, missing_a = _clean_values(group_a)
    b, missing_b = _clean_values(group_b)
    if a.size == 0 or b.size == 0:
        return {
            "n_a": int(a.size),
            "n_b": int(b.size),
            "missing_a": missing_a,
            "missing_b": missing_b,
            "delta_mean": None,
            "delta_median": None,
            "delta_mean_ci_95": None,
            "ks_stat": None,
            "ks_p": None,
            "mann_whitney_u": None,
            "mann_whitney_p": None,
            "welch_t": None,
            "welch_p": None,
            "cliffs_delta": None,
            "cliffs_magnitude": "negligible",
            "cohens_d": None,
            "alpha": alpha,
            "statistically_significant": False,
        }

    delta_mean = round(float(np.mean(b) - np.mean(a)), 6)
    delta_median = round(float(np.median(b) - np.median(a)), 6)
    diff_ci = bootstrap_diff_ci(a.tolist(), b.tolist(), n_resamples=n_resamples, seed=seed)
    c_delta, c_mag = cliffs_delta(a.tolist(), b.tolist())
    d_val = cohens_d(a.tolist(), b.tolist())

    ks_stat: float | None = None
    ks_p: float | None = None
    if a.size >= 2 and b.size >= 2:
        ks_res = scipy_stats.ks_2samp(a, b, alternative="two-sided")
        ks_stat = _safe_float(ks_res.statistic)
        ks_p = _safe_float(ks_res.pvalue)

    mw_u: float | None = None
    mw_p: float | None = None
    if a.size >= 2 and b.size >= 2:
        try:
            mw_res = scipy_stats.mannwhitneyu(b, a, alternative="two-sided")
            mw_u = _safe_float(mw_res.statistic)
            mw_p = _safe_float(mw_res.pvalue)
        except ValueError:
            mw_u, mw_p = None, 1.0

    wt: float | None = None
    wp: float | None = None
    if a.size >= 2 and b.size >= 2:
        if float(np.ptp(a)) == 0.0 and float(np.ptp(b)) == 0.0:
            wt, wp = (0.0, 1.0) if delta_mean == 0.0 else (None, None)
        else:
            t_res = scipy_stats.ttest_ind(b, a, equal_var=False)
            wt = _safe_float(t_res.statistic)
            wp = _safe_float(t_res.pvalue)

    primary_p = mw_p if mw_p is not None else (ks_p if ks_p is not None else wp)
    return {
        "n_a": int(a.size),
        "n_b": int(b.size),
        "missing_a": missing_a,
        "missing_b": missing_b,
        "delta_mean": delta_mean,
        "delta_median": delta_median,
        "delta_mean_ci_95": [diff_ci[0], diff_ci[1]] if diff_ci is not None else None,
        "ks_stat": ks_stat,
        "ks_p": ks_p,
        "mann_whitney_u": mw_u,
        "mann_whitney_p": mw_p,
        "welch_t": wt,
        "welch_p": wp,
        "cliffs_delta": c_delta,
        "cliffs_magnitude": c_mag,
        "cohens_d": d_val,
        "alpha": alpha,
        "statistically_significant": bool(primary_p is not None and primary_p < alpha),
    }


def base_rate_precision(tpr: float, fpr: float, base_rate: float) -> float:
    """Bayesian positive predictive value under prior base rate pi = P(positive)."""
    pi = max(0.0, min(1.0, float(base_rate)))
    num = float(tpr) * pi
    den = num + float(fpr) * (1.0 - pi)
    if den <= 1e-12:
        return 0.0
    return round(num / den, 6)


def evaluate_binary_detection(
    y_true: list[int],
    y_pred: list[int],
    y_score: list[float] | None = None,
    *,
    base_rates: list[float] | None = None,
    max_curve_points: int = 60,
) -> dict[str, Any]:
    """Binary detection evaluation: TP/FP/TN/FN, precision, recall, F1, FPR, ROC/AUC, PR/AP."""
    yt = np.asarray(y_true, dtype=np.int64)
    yp = np.asarray(y_pred, dtype=np.int64)
    n = int(yt.size)
    if n == 0:
        return {
            "n": 0,
            "tp": 0,
            "fp": 0,
            "tn": 0,
            "fn": 0,
            "accuracy": 0.0,
            "precision": 0.0,
            "recall": 0.0,
            "f1": 0.0,
            "fpr": 0.0,
            "confusion_matrix": [[0, 0], [0, 0]],
            "roc_auc": None,
            "roc_curve": [],
            "pr_auc": None,
            "pr_curve": [],
            "base_rate_precisions": [],
        }

    cm = confusion_matrix(yt, yp, labels=[0, 1])
    tn, fp, fn, tp = int(cm[0, 0]), int(cm[0, 1]), int(cm[1, 0]), int(cm[1, 1])
    acc = (tp + tn) / float(n)
    prec = tp / float(tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / float(tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2.0 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    fpr = fp / float(fp + tn) if (fp + tn) > 0 else 0.0

    roc_auc: float | None = None
    roc_pts: list[dict[str, float]] = []
    pr_auc: float | None = None
    pr_pts: list[dict[str, float]] = []
    tpr_at_fpr_05: float | None = None
    tpr_at_fpr_10: float | None = None

    if y_score is not None and len(y_score) == n and len(set(yt.tolist())) == 2:
        ys = np.asarray(y_score, dtype=np.float64)
        roc_auc = _safe_float(roc_auc_score(yt, ys))
        pr_auc = _safe_float(average_precision_score(yt, ys))
        fprs, tprs, thresholds = roc_curve(yt, ys)
        step = max(1, len(fprs) // max_curve_points)
        for i in range(0, len(fprs), step):
            th = float(thresholds[i])
            roc_pts.append(
                {
                    "fpr": round(float(fprs[i]), 6),
                    "tpr": round(float(tprs[i]), 6),
                    "threshold": round(th, 6) if math.isfinite(th) else 1e9,
                }
            )
        if roc_pts and (roc_pts[-1]["fpr"] != round(float(fprs[-1]), 6)):
            roc_pts.append(
                {"fpr": round(float(fprs[-1]), 6), "tpr": round(float(tprs[-1]), 6), "threshold": 0.0}
            )

        mask05 = fprs <= 0.05
        if np.any(mask05):
            tpr_at_fpr_05 = round(float(np.max(tprs[mask05])), 6)
        mask10 = fprs <= 0.10
        if np.any(mask10):
            tpr_at_fpr_10 = round(float(np.max(tprs[mask10])), 6)

        precs, recs, _ = precision_recall_curve(yt, ys)
        p_step = max(1, len(precs) // max_curve_points)
        for i in range(0, len(precs), p_step):
            pr_pts.append({"recall": round(float(recs[i]), 6), "precision": round(float(precs[i]), 6)})

    rates = base_rates if base_rates is not None else [0.001, 0.01, 0.05, 0.1, 0.5]
    br_table = [
        {"base_rate": round(float(r), 6), "precision": base_rate_precision(rec, fpr, r)}
        for r in rates
        if 0.0 < float(r) <= 1.0
    ]

    return {
        "n": n,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "accuracy": round(acc, 6),
        "precision": round(prec, 6),
        "recall": round(rec, 6),
        "f1": round(f1, 6),
        "fpr": round(fpr, 6),
        "confusion_matrix": [[tn, fp], [fn, tp]],
        "roc_auc": roc_auc,
        "roc_curve": roc_pts,
        "pr_auc": pr_auc,
        "pr_curve": pr_pts,
        "tpr_at_fpr_05": tpr_at_fpr_05,
        "tpr_at_fpr_10": tpr_at_fpr_10,
        "base_rate_precisions": br_table,
    }


def evaluate_multiclass_classification(
    y_true: Sequence[int | str],
    y_pred: Sequence[int | str],
    labels: Sequence[int | str],
) -> dict[str, Any]:
    """Multiclass classification report with per-class P/R/F1/FPR, confusion matrix, and baselines."""
    n = len(y_true)
    n_classes = len(labels)
    if n == 0 or n_classes == 0:
        return {
            "n": 0,
            "labels": [str(lbl) for lbl in labels],
            "accuracy": 0.0,
            "macro_precision": 0.0,
            "macro_recall": 0.0,
            "macro_f1": 0.0,
            "macro_fpr": 0.0,
            "chance_baseline": round(1.0 / n_classes, 6) if n_classes > 0 else 0.0,
            "majority_baseline": 0.0,
            "confusion_matrix": [],
            "per_class": [],
        }

    cm = confusion_matrix(y_true, y_pred, labels=labels)
    prec, rec, f1, sup = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, average=None, zero_division=0
    )
    correct = sum(1 for a, b in zip(y_true, y_pred, strict=True) if a == b)
    acc = correct / float(n)

    per_class: list[dict[str, Any]] = []
    fprs: list[float] = []
    counts_by_class: list[int] = []
    total_cm = int(np.sum(cm))
    for i, lbl in enumerate(labels):
        tp = int(cm[i, i])
        fn = int(np.sum(cm[i, :]) - tp)
        fp = int(np.sum(cm[:, i]) - tp)
        tn = int(total_cm - tp - fn - fp)
        fpr_i = fp / float(fp + tn) if (fp + tn) > 0 else 0.0
        fprs.append(fpr_i)
        counts_by_class.append(int(sup[i]))
        per_class.append(
            {
                "label": str(lbl),
                "precision": round(float(prec[i]), 6),
                "recall": round(float(rec[i]), 6),
                "f1": round(float(f1[i]), 6),
                "fpr": round(fpr_i, 6),
                "support": int(sup[i]),
            }
        )

    majority = max(counts_by_class) / float(n) if counts_by_class else 0.0
    return {
        "n": n,
        "labels": [str(lbl) for lbl in labels],
        "accuracy": round(acc, 6),
        "macro_precision": round(float(np.mean(prec)), 6),
        "macro_recall": round(float(np.mean(rec)), 6),
        "macro_f1": round(float(np.mean(f1)), 6),
        "macro_fpr": round(float(np.mean(fprs)), 6),
        "chance_baseline": round(1.0 / float(n_classes), 6),
        "majority_baseline": round(majority, 6),
        "confusion_matrix": [[int(v) for v in row] for row in cm.tolist()],
        "per_class": per_class,
    }
