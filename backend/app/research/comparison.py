"""Generalized statistical comparison engine for ONYX Phase 11 Research Engine.

Supports:
  1. Multi-metric group comparison (baseline vs treatment / condition A vs condition B) with:
       - Descriptive stats + Student t-CI + seeded percentile bootstrap 95% CIs
       - 2-sample Kolmogorov-Smirnov, Mann-Whitney U, Welch's t-test
       - Cliff's delta (Romano magnitude) and Cohen's d
       - Holm-Bonferroni multiple-comparison p-value correction across all tested metrics
       - Pre-set threshold hypothesis verdict (`hypothesis_supported` / `regression` / `inconclusive`)
  2. Capture-to-capture packet-size & timing distribution comparison (S18/S19/S25/S26/S27):
       - Explicitly separates `ip.len`, `tcp.len`, `tls.record.length`, `iat_ms`, and `burst_bytes`
         per PACKET_INTELLIGENCE.md and ATTACK_LABORATORY.md §4.3.
"""

from __future__ import annotations

from typing import Any, Literal

import numpy as np

from app.defenses.stats import evaluate_hypothesis
from app.research.statistics import (
    compare_distributions,
    descriptive_stats,
    holm_bonferroni,
)

COMPARISON_LIMITATIONS: list[str] = [
    (
        "Statistical comparisons apply strictly to the compared laboratory conditions/captures. "
        "Holm-Bonferroni adjusted p-values control family-wise error across tested metrics."
    ),
    (
        "Packet-size comparisons explicitly separate IP packet length (ip.len), TCP segment payload "
        "(tcp.len), and TLS record length (tls.record.length); NIC offload settings affect TCP sizes."
    ),
]


def extract_capture_feature_distributions(
    packets: list[dict[str, Any]],
    *,
    burst_gap_ms: float = 50.0,
    max_samples: int = 20_000,
) -> dict[str, list[float]]:
    """Extract separate IP, TCP, TLS record, inter-arrival time, and burst-size samples from packets."""
    ip_lens: list[float] = []
    tcp_lens: list[float] = []
    tls_lens: list[float] = []
    times: list[float] = []
    burst_bytes: list[float] = []

    sorted_pkts = sorted(
        (p for p in packets if p.get("time_epoch") is not None),
        key=lambda p: float(p["time_epoch"]),
    )

    cur_burst = 0.0
    prev_t: float | None = None
    gap_s = max(0.001, float(burst_gap_ms) / 1000.0)

    for p in sorted_pkts:
        t = float(p["time_epoch"])
        times.append(t)
        ip_l = p.get("ip_len")
        if ip_l is not None:
            ip_lens.append(float(ip_l))
        tcp_l = p.get("tcp_len")
        if tcp_l is not None and int(tcp_l) > 0:
            tcp_lens.append(float(tcp_l))

        raw_tls = p.get("tls_record_lengths")
        if isinstance(raw_tls, list):
            for tl in raw_tls:
                if isinstance(tl, (int, float)) and tl > 0:
                    tls_lens.append(float(tl))
        else:
            csv_tls = str(p.get("tls_record_lengths_csv") or "").strip()
            if csv_tls:
                for tok in csv_tls.split(","):
                    tok = tok.strip()
                    if tok.isdigit() and int(tok) > 0:
                        tls_lens.append(float(int(tok)))

        sz = float(ip_l if ip_l is not None else (p.get("frame_len") or 0))
        if prev_t is None:
            cur_burst = sz
        elif (t - prev_t) <= gap_s:
            cur_burst += sz
        else:
            burst_bytes.append(cur_burst)
            cur_burst = sz
        prev_t = t

    if cur_burst > 0.0:
        burst_bytes.append(cur_burst)

    iats_ms: list[float] = []
    if len(times) >= 2:
        diffs = np.maximum(0.0, np.diff(np.asarray(times, dtype=np.float64)) * 1000.0)
        iats_ms = [round(float(v), 4) for v in diffs[:max_samples].tolist()]

    return {
        "ip_len_bytes": ip_lens[:max_samples],
        "tcp_len_bytes": tcp_lens[:max_samples],
        "tls_record_length_bytes": tls_lens[:max_samples],
        "iat_ms": iats_ms[:max_samples],
        "burst_bytes": burst_bytes[:max_samples],
    }


def run_multi_metric_comparison(
    *,
    group_a_label: str,
    group_b_label: str,
    metrics_a: dict[str, list[float | None]],
    metrics_b: dict[str, list[float | None]],
    units: dict[str, str] | None = None,
    alpha: float = 0.05,
    seed: int = 42,
    n_resamples: int = 2000,
    hypothesis: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compare two groups across multiple metrics with Holm-Bonferroni correction and effect sizes."""
    metric_names = sorted(set(metrics_a.keys()) | set(metrics_b.keys()))
    units_map = units or {}

    rows: list[dict[str, Any]] = []
    raw_mw_ps: list[float | None] = []
    raw_ks_ps: list[float | None] = []
    raw_welch_ps: list[float | None] = []

    for idx, m in enumerate(metric_names):
        vals_a = metrics_a.get(m) or []
        vals_b = metrics_b.get(m) or []
        m_seed = seed + idx * 97
        sum_a = descriptive_stats(vals_a, seed=m_seed, n_resamples=n_resamples)
        sum_b = descriptive_stats(vals_b, seed=m_seed + 13, n_resamples=n_resamples)
        cmp_res = compare_distributions(
            vals_a,
            vals_b,
            alpha=alpha,
            seed=m_seed + 29,
            n_resamples=n_resamples,
        )
        raw_mw_ps.append(cmp_res.get("mann_whitney_p"))
        raw_ks_ps.append(cmp_res.get("ks_p"))
        raw_welch_ps.append(cmp_res.get("welch_p"))
        rows.append(
            {
                "metric": m,
                "unit": units_map.get(m, ""),
                "group_a": sum_a,
                "group_b": sum_b,
                "comparison": cmp_res,
            }
        )

    adj_mw = holm_bonferroni(raw_mw_ps)
    adj_ks = holm_bonferroni(raw_ks_ps)
    adj_welch = holm_bonferroni(raw_welch_ps)

    for i, row in enumerate(rows):
        row["comparison"]["mann_whitney_p_holm"] = adj_mw[i]
        row["comparison"]["ks_p_holm"] = adj_ks[i]
        row["comparison"]["welch_p_holm"] = adj_welch[i]
        p_adj = adj_mw[i] if adj_mw[i] is not None else (adj_ks[i] if adj_ks[i] is not None else adj_welch[i])
        row["comparison"]["significant_after_holm"] = bool(p_adj is not None and p_adj < alpha)

    verdict: dict[str, Any] | None = None
    if hypothesis:
        h_metric = str(hypothesis.get("metric") or (metric_names[0] if metric_names else ""))
        h_dir_raw = str(hypothesis.get("direction") or "decrease")
        h_dir: Literal["decrease", "increase"] = "increase" if h_dir_raw == "increase" else "decrease"
        h_min_delta = float(hypothesis.get("min_effect_delta", 0.0))
        h_alpha = float(hypothesis.get("alpha", alpha))
        h_stmt = str(hypothesis.get("statement") or "")
        target_row = next((r for r in rows if r["metric"] == h_metric), None)
        if target_row is not None:
            comp = target_row["comparison"]
            eff_reps = min(int(comp.get("n_a") or 0), int(comp.get("n_b") or 0))
            verdict = evaluate_hypothesis(
                metric=h_metric,
                direction=h_dir,
                min_effect_delta=h_min_delta,
                alpha=h_alpha,
                repetitions=eff_reps,
                comparison=comp,
                statement=h_stmt,
            )

    return {
        "mode": "inferred",
        "group_a_label": group_a_label,
        "group_b_label": group_b_label,
        "alpha": alpha,
        "multiple_comparison_correction": "holm_bonferroni",
        "seed": seed,
        "n_resamples": n_resamples,
        "metrics_count": len(rows),
        "metrics": rows,
        "hypothesis_verdict": verdict,
        "limitations": list(COMPARISON_LIMITATIONS),
    }
