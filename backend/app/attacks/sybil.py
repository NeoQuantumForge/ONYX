"""S21 Sybil Modelling: seeded Monte Carlo path-selection simulator (mode=simulated).

Per ATTACK_LABORATORY.md §4.5 and DEVELOPMENT_ROADMAP.md Phase 9 Acceptance Criterion 5:
  - Strictly labelled `mode="simulated"` (enforced by `SIMULATION_MODEL_WRITER`)
  - Seeded NumPy Generator (`np.random.default_rng(seed)`) for exact reproducibility
  - Compares simulated P(guard compromise), P(exit compromise), P(guard AND exit) per circuit,
    and cumulative guard-rotation compromise probability over time against analytic approximations:
      * P(guard ∧ exit) ≈ f_g * f_e  (first-order per circuit)
      * P(>=1 compromised guard after r rotations with g guards) = 1 - (1 - f_g)^(r * g)
  - Optional `/16` distinct-subnet toggle (`enforce_distinct_subnets`) to demonstrate how Tor's
    subnet/family mitigation alters single-subnet Sybil guard+exit exposure vs `EnforceDistinctSubnets 0`.
"""

from __future__ import annotations

import math
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from app.attacks.stats import wilson_ci
from app.core.provenance import SIMULATION_MODEL_WRITER, Mode


class SybilMonteCarloRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seed: int = Field(default=212121, ge=0, le=2**31 - 1)
    network_size: int = Field(default=500, ge=10, le=10_000)
    malicious_guard_share: float = Field(default=0.15, ge=0.0, le=1.0)
    malicious_exit_share: float = Field(default=0.15, ge=0.0, le=1.0)
    num_guards: int = Field(default=1, ge=1, le=5)
    guard_lifetime_days: float = Field(default=60.0, ge=1.0, le=365.0)
    observation_days: float = Field(default=360.0, ge=1.0, le=1825.0)
    circuits_per_day: int = Field(default=10, ge=1, le=200)
    trials: int = Field(default=2000, ge=100, le=50_000)
    enforce_distinct_subnets: bool = False
    adversary_shared_subnet_fraction: float = Field(default=1.0, ge=0.0, le=1.0)
    bandwidth_distribution: Literal["uniform", "pareto"] = "uniform"


def run_sybil_monte_carlo(params: SybilMonteCarloRequest) -> dict[str, Any]:
    """Execute a seeded bandwidth-weighted Tor-like path-selection Monte Carlo simulation."""
    # Enforce provenance boundary via module-scoped SIMULATION_MODEL_WRITER
    prov = SIMULATION_MODEL_WRITER.validate(
        Mode.SIMULATED,
        source="model:sybil_mc",
        method="bandwidth_weighted_guard_rotation_monte_carlo",
        conditions_emulated=False,
    )

    rng = np.random.default_rng(params.seed)
    n_relays = params.network_size
    f_g = params.malicious_guard_share
    f_e = params.malicious_exit_share
    g_count = params.num_guards
    trials = params.trials

    # Build synthetic relay populations for guard-eligible and exit-eligible pools with exact shares
    n_guard_pool = max(4, n_relays // 2)
    n_exit_pool = max(4, n_relays - n_guard_pool)

    def _build_pool_weights(pool_size: int, mal_share: float) -> tuple[np.ndarray, np.ndarray]:
        if mal_share <= 0.0:
            n_mal = 0
        elif mal_share >= 1.0:
            n_mal = pool_size
        else:
            n_mal = max(1, min(pool_size - 1, round(pool_size * mal_share)))
        n_honest = pool_size - n_mal

        if params.bandwidth_distribution == "pareto":
            raw = rng.pareto(a=1.8, size=pool_size) + 1.0
        else:
            raw = np.ones(pool_size, dtype=np.float64)

        weights = np.zeros(pool_size, dtype=np.float64)
        is_mal = np.zeros(pool_size, dtype=bool)
        if n_mal > 0:
            is_mal[:n_mal] = True
            mal_raw = raw[:n_mal]
            weights[:n_mal] = (mal_raw / mal_raw.sum()) * mal_share
        if n_honest > 0:
            honest_raw = raw[n_mal:]
            weights[n_mal:] = (honest_raw / honest_raw.sum()) * (1.0 - mal_share)
        weights /= weights.sum()
        return weights, is_mal

    guard_weights, guard_is_mal = _build_pool_weights(n_guard_pool, f_g)
    exit_weights, exit_is_mal = _build_pool_weights(n_exit_pool, f_e)

    # Assign /16 subnets: honest relays across diverse /16s; adversary relays share one /16
    # with probability `adversary_shared_subnet_fraction` (demonstrating EnforceDistinctSubnets)
    guard_subnets = np.arange(1, n_guard_pool + 1, dtype=np.int32)
    exit_subnets = np.arange(10_000, 10_000 + n_exit_pool, dtype=np.int32)
    n_mal_g = int(guard_is_mal.sum())
    n_mal_e = int(exit_is_mal.sum())
    if n_mal_g > 0 and n_mal_e > 0:
        shared_g = max(1, round(n_mal_g * params.adversary_shared_subnet_fraction))
        shared_e = max(1, round(n_mal_e * params.adversary_shared_subnet_fraction))
        guard_subnets[:shared_g] = 666
        exit_subnets[:shared_e] = 666

    # Cumulative rotation epochs
    n_rotations = max(1, math.ceil(params.observation_days / params.guard_lifetime_days))
    guard_cdf = np.cumsum(guard_weights)
    guard_cdf[-1] = 1.0
    exit_cdf = np.cumsum(exit_weights)
    exit_cdf[-1] = 1.0

    # --- 1. Per-circuit compromise check (single circuit per trial, independent) ---
    u_g = rng.random(trials)
    chosen_g = np.searchsorted(guard_cdf, u_g)
    g_mal_circuit = guard_is_mal[chosen_g]

    u_e = rng.random(trials)
    chosen_e = np.searchsorted(exit_cdf, u_e)

    if params.enforce_distinct_subnets:
        # Resample exit where exit subnet collides with guard subnet (Tor /16 constraint)
        collided = exit_subnets[chosen_e] == guard_subnets[chosen_g]
        for _ in range(10):
            if not np.any(collided):
                break
            idx = np.flatnonzero(collided)
            chosen_e[idx] = np.searchsorted(exit_cdf, rng.random(len(idx)))
            collided = exit_subnets[chosen_e] == guard_subnets[chosen_g]

    e_mal_circuit = exit_is_mal[chosen_e]
    e2e_mal_circuit = g_mal_circuit & e_mal_circuit

    g_hits = int(g_mal_circuit.sum())
    e_hits = int(e_mal_circuit.sum())
    e2e_hits = int(e2e_mal_circuit.sum())

    g_rate = g_hits / trials
    e_rate = e_hits / trials
    e2e_rate = e2e_hits / trials
    g_ci = wilson_ci(g_hits, trials)
    e_ci = wilson_ci(e_hits, trials)
    e2e_ci = wilson_ci(e2e_hits, trials)

    analytic_e2e = f_g * f_e
    if params.enforce_distinct_subnets and params.adversary_shared_subnet_fraction >= 1.0 and f_e < 1.0:
        # When all adversary relays share one /16, choosing a malicious guard excludes all malicious exits
        analytic_e2e_effective = 0.0
    else:
        analytic_e2e_effective = analytic_e2e

    # --- 2. Time-series over guard rotations (t = 1..n_rotations) ---
    # Each rotation draws `num_guards` guards per trial (with replacement across huge pools;
    # exact analytic formula is 1 - (1 - f_g)^(r * num_guards))
    ever_compromised_guard = np.zeros(trials, dtype=bool)
    ever_compromised_e2e = np.zeros(trials, dtype=bool)
    circuits_per_epoch = max(1, round(params.circuits_per_day * params.guard_lifetime_days))

    timeline: list[dict[str, Any]] = []
    for r in range(1, n_rotations + 1):
        day = min(params.observation_days, round(r * params.guard_lifetime_days, 2))
        # Draw `num_guards` guards for each trial in this epoch
        draws_g = np.searchsorted(guard_cdf, rng.random((trials, g_count)))
        epoch_guard_mal_frac = guard_is_mal[draws_g].mean(axis=1)
        epoch_any_guard_mal = epoch_guard_mal_frac > 0.0
        ever_compromised_guard |= epoch_any_guard_mal

        # Probability of >=1 E2E compromised circuit during this epoch given epoch_guard_mal_frac
        if params.enforce_distinct_subnets and params.adversary_shared_subnet_fraction >= 1.0 and f_e < 1.0:
            p_circ_e2e = np.zeros(trials, dtype=np.float64)
        else:
            p_circ_e2e = epoch_guard_mal_frac * f_e
        p_epoch_e2e = 1.0 - np.power(1.0 - p_circ_e2e, circuits_per_epoch)
        epoch_e2e_hit = rng.random(trials) < p_epoch_e2e
        ever_compromised_e2e |= epoch_e2e_hit

        cum_g_hits = int(ever_compromised_guard.sum())
        cum_e2e_hits = int(ever_compromised_e2e.sum())
        cum_g_ci = wilson_ci(cum_g_hits, trials)
        cum_e2e_ci = wilson_ci(cum_e2e_hits, trials)
        analytic_rot_guard = 1.0 - ((1.0 - f_g) ** (r * g_count))

        timeline.append(
            {
                "rotation": r,
                "day": day,
                "simulated_guard_compromise_prob": round(cum_g_hits / trials, 6),
                "simulated_guard_ci_low": cum_g_ci[0],
                "simulated_guard_ci_high": cum_g_ci[1],
                "analytic_guard_compromise_prob": round(analytic_rot_guard, 6),
                "simulated_e2e_compromise_prob": round(cum_e2e_hits / trials, 6),
                "simulated_e2e_ci_low": cum_e2e_ci[0],
                "simulated_e2e_ci_high": cum_e2e_ci[1],
            }
        )

    final_point = timeline[-1]
    guard_within_ci = g_ci[0] <= f_g <= g_ci[1]
    e2e_within_ci = e2e_ci[0] <= analytic_e2e_effective <= e2e_ci[1]
    rotation_within_ci = (
        final_point["simulated_guard_ci_low"]
        <= final_point["analytic_guard_compromise_prob"]
        <= final_point["simulated_guard_ci_high"]
    )

    assumptions = [
        (
            f"Synthetic population of {n_relays} relays ({n_guard_pool} guard-eligible, "
            f"{n_exit_pool} exit-eligible) with {params.bandwidth_distribution} bandwidth weights."
        ),
        (
            f"Guard rotation every {params.guard_lifetime_days:.1f} days with num_guards={g_count} "
            f"over {params.observation_days:.1f} days ({n_rotations} rotation epochs)."
        ),
        "No bandwidth-authority measurement noise or Tor Guard-flag uptime ramp-up modelled.",
        (
            f"/16 distinct-subnet mitigation ENABLED "
            f"(adversary shared-subnet fraction={params.adversary_shared_subnet_fraction:.2f})."
            if params.enforce_distinct_subnets
            else (
                "Distinct /16 subnet / MyFamily restriction DISABLED "
                "(mirrors private lab EnforceDistinctSubnets 0)."
            )
        ),
    ]
    limitations = [
        (
            "Strictly mode=simulated: Monte Carlo sampling over a synthetic relay population, "
            "not measured Tor traffic."
        ),
        (
            "First-order analytic formula P(guard AND exit) = f_g * f_e assumes independent "
            "guard and exit selection without subnet/family exclusions."
        ),
        (
            "Real Tor path selection uses consensus Wg/Wm/We weights, guard confirmation states, "
            "and family/subnet constraints."
        ),
    ]

    return {
        "provenance": prov.model_dump(mode="json"),
        "mode": Mode.SIMULATED.value,
        "parameters": params.model_dump(mode="json"),
        "per_circuit": {
            "simulated_guard_prob": round(g_rate, 6),
            "simulated_guard_ci_95": [g_ci[0], g_ci[1]],
            "analytic_guard_prob": round(f_g, 6),
            "guard_matches_analytic_within_ci": guard_within_ci,
            "simulated_exit_prob": round(e_rate, 6),
            "simulated_exit_ci_95": [e_ci[0], e_ci[1]],
            "analytic_exit_prob": round(f_e, 6),
            "simulated_e2e_prob": round(e2e_rate, 6),
            "simulated_e2e_ci_95": [e2e_ci[0], e2e_ci[1]],
            "analytic_e2e_prob": round(analytic_e2e, 6),
            "analytic_e2e_effective_prob": round(analytic_e2e_effective, 6),
            "e2e_matches_analytic_within_ci": e2e_within_ci,
        },
        "over_time": timeline,
        "final_rotation_matches_analytic_within_ci": rotation_within_ci,
        "assumptions": assumptions,
        "limitations": limitations,
    }
