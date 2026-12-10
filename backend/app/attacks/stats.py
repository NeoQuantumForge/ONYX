"""Statistical helpers for S22 selective drop significance testing and binomial CIs."""

from __future__ import annotations

import math
from typing import Any

from scipy.stats import fisher_exact, norm


def wilson_ci(successes: int, total: int, *, confidence: float = 0.95) -> tuple[float, float]:
    """Exact Wilson score confidence interval for a binomial proportion."""
    if total <= 0:
        return (0.0, 0.0)
    z = float(norm.ppf(1.0 - (1.0 - confidence) / 2.0))
    p = max(0.0, min(1.0, successes / total))
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return (max(0.0, round(center - half, 6)), min(1.0, round(center + half, 6)))


def compare_failure_rates(
    *,
    baseline_failures: int,
    baseline_total: int,
    attack_failures: int,
    attack_total: int,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Compare baseline vs attack failure proportions via Fisher's exact test, z-test, and Wilson CIs."""
    b_rate = (baseline_failures / baseline_total) if baseline_total > 0 else 0.0
    a_rate = (attack_failures / attack_total) if attack_total > 0 else 0.0
    b_ci = wilson_ci(baseline_failures, baseline_total)
    a_ci = wilson_ci(attack_failures, attack_total)

    b_succ = max(0, baseline_total - baseline_failures)
    a_succ = max(0, attack_total - attack_failures)

    odds_ratio = None
    p_value_two_sided = 1.0
    p_value_greater = 1.0
    if baseline_total > 0 and attack_total > 0:
        table = [[attack_failures, a_succ], [baseline_failures, b_succ]]
        fe_two = fisher_exact(table, alternative="two-sided")
        fe_gt = fisher_exact(table, alternative="greater")
        raw_or = float(fe_two.statistic)
        odds_ratio = None if (math.isnan(raw_or) or math.isinf(raw_or)) else round(raw_or, 6)
        p_value_two_sided = round(float(fe_two.pvalue), 8)
        p_value_greater = round(float(fe_gt.pvalue), 8)

    # Pooled two-proportion z-statistic
    z_stat = 0.0
    if baseline_total > 0 and attack_total > 0:
        pooled = (baseline_failures + attack_failures) / (baseline_total + attack_total)
        se = math.sqrt(max(0.0, pooled * (1.0 - pooled) * (1.0 / baseline_total + 1.0 / attack_total)))
        if se > 0.0:
            z_stat = (a_rate - b_rate) / se

    return {
        "baseline_failures": baseline_failures,
        "baseline_total": baseline_total,
        "baseline_failure_rate": round(b_rate, 6),
        "baseline_ci_95": [b_ci[0], b_ci[1]],
        "attack_failures": attack_failures,
        "attack_total": attack_total,
        "attack_failure_rate": round(a_rate, 6),
        "attack_ci_95": [a_ci[0], a_ci[1]],
        "failure_rate_delta": round(a_rate - b_rate, 6),
        "test_method": "fisher_exact_and_two_proportion_z",
        "alpha": alpha,
        "fisher_odds_ratio": odds_ratio,
        "p_value_two_sided": p_value_two_sided,
        "p_value_one_sided_increase": p_value_greater,
        "z_statistic": round(z_stat, 4),
        "statistically_significant": bool(p_value_greater < alpha and a_rate > b_rate),
    }
