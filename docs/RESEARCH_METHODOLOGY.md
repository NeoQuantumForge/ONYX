# ONYX — Research Methodology

## 1. Measurement principles

1. **Every number has provenance**: `mode`, `source`, `method`, `conditions_emulated`, run/phase, subject, timestamps.
2. **No silent imputation**: missing samples stay missing; aggregates report `n`.
3. **Measurement windows** are aligned to phase boundaries with a configurable warm-up exclusion (default 10 s) after
   each transition so transients are analysed separately (recovery metrics) rather than polluting steady-state stats.
4. **Units are SI** and stored explicitly (`ms`, `bit/s`, `bytes`, `%`, `count`).
5. **Lab results describe the lab.** Generalization to the public Tor network is never implied; reports include a
   validity section (§6).

## 2. Statistics engine (`research/statistics.py`)

| Function | Implementation | Notes |
|---|---|---|
| Mean, median, std, variance, percentiles (p5/p25/p50/p75/p95/p99), min/max, n | NumPy | Std uses `ddof=1` |
| Confidence intervals | t-interval for means (when approx. normal); percentile **bootstrap** (default 10,000 resamples, seeded) for medians/percentiles/ratios | Method recorded with each CI |
| Correlation | Pearson (SciPy) + Fisher-z CI; Spearman + bootstrap CI | Time-series autocorrelation handled with block bootstrap |
| Cross-correlation | Normalized, mean-removed, lag window ±L | Peak, lag, and significance via permutation/surrogate test |
| Time-series analysis | Resampling to common bins, rolling stats, EWMA, change-point detection (simple CUSUM) | |
| Distribution comparison | Kolmogorov–Smirnov (2-sample), Mann–Whitney U, Welch's t (when justified), effect sizes (Cliff's δ, Cohen's d) | Multiple-comparison correction (Holm) when testing many metrics |
| Detection evaluation | TP/FP/TN/FN, precision, recall, F1, FPR, confusion matrix, ROC/AUC, PR curves | scikit-learn metrics |

All randomized procedures take an explicit seed derived from the run seed and analysis job ID.

## 3. Network performance analysis

Metric definitions (and their collection methods) are fixed in [NETWORK_MODEL.md §6](NETWORK_MODEL.md#6-measurement-methods).
Derived indicators:
- **Recovery time** = t(first successful probe after fault cleared) − t(fault cleared event). If no probe succeeds within
  the window, recovery is reported as "> window" (censored), never as the window length.
- **Connection stability** = failures per 100 attempts per window, with Wilson score CI.
- **Throughput** reported as goodput (application bytes) and wire throughput (interface counters) separately.

## 4. Machine learning rules

1. ML is optional and never the only analysis; every ML result is accompanied by a non-ML baseline (e.g. chance,
   majority class, simple threshold).
2. Datasets are split **before** any feature scaling or selection; the split is by independent unit (page visit,
   run, time window), never by packet.
3. Training, validation (CV) and test sets are hashed and stored; the test set is used once per reported result.
4. Hyperparameters, library versions, seeds and feature lists are recorded.
5. Reported metrics: accuracy, macro & per-class precision/recall/F1, FPR, confusion matrix; open-world results include
   base-rate-dependent precision.
6. Feature importance (permutation importance on test set) is descriptive, not causal.
7. No "anonymity score" or "security score" from opaque models. Composite indicators (e.g. health score) must have
   documented formulas.

## 5. Reproducibility

| Item | Stored where |
|---|---|
| Full experiment definition (versioned) | `experiments` table + exported YAML |
| Topology revision (immutable snapshot + SHA-256) | `topology_revisions` |
| Generated torrcs (hashes; contents in run artefacts, secrets redacted) | run artefact dir |
| Seeds: run seed, per-generator seeds, analysis seeds | `runs`, `analysis_jobs` |
| Environment: Tor version, PT versions, kernel, distro, Python & package versions (`pip freeze` hash), Node/frontend build hash, ONYX git commit, deployment mode, resource profile, NIC offload settings | `runs.environment` |
| Inputs of every analysis (artefact SHA-256) | `analysis_results.inputs` |

**Re-run** reproduces configuration and seeded schedules; Tor's internal randomness (path selection, timing) is not
controllable, so equivalence is evaluated statistically across repetitions. **Playback** reproduces the recorded
timeline exactly from stored events and measurements.

## 6. Validity and limitations template (auto-included in reports)

- **Internal validity**: host contention (CPU frequency scaling, other processes) can affect timing; ONYX records
  host load during runs and warns when CPU > 80 % or steal/throttle is detected.
- **Construct validity**: lab metrics (e.g. correlation AUC) are proxies under stated adversary assumptions.
- **External validity**: small network (tens of relays vs. thousands), no bandwidth authorities, testing-network
  timings, synthetic traffic, synchronized clocks, `EnforceDistinctSubnets 0`.
- **Emulation fidelity**: netem operates on egress queues; very high rates or tiny delays are limited by timer
  resolution and veth/offload behaviour.

## 7. Reporting standards

Reports (PDF/CSV/JSON) contain: title, experiment ID, objective, topology (diagram + table), infrastructure, Tor
configuration (deviations from defaults highlighted), network conditions per phase, adversary model, attack scenario,
defence configuration, methodology, observations (event timeline excerpt), packet-analysis findings, performance
measurements, statistical results with CIs and n, figures, limitations, conclusions. Sections are grouped and badged by
mode (`REAL` / `SIM` / `INFERRED`). PCAP/PCAPNG exports accompany reports as separate artefacts with hashes.

## 8. Literature anchors (for methodology, not claims)

- Dingledine, Mathewson, Syverson — *Tor: The Second-Generation Onion Router* (USENIX Security 2004).
- Murdoch & Danezis — *Low-Cost Traffic Analysis of Tor* (IEEE S&P 2005).
- Johnson et al. — *Users Get Routed: Traffic Correlation on Tor by Realistic Adversaries* (CCS 2013).
- Panchenko et al. — *Website Fingerprinting at Internet Scale* (NDSS 2016) — CUMUL.
- Hayes & Danezis — *k-fingerprinting: A Robust Scalable Website Fingerprinting Technique* (USENIX Security 2016).
- Juarez et al. — *A Critical Evaluation of Website Fingerprinting Attacks* (CCS 2014) — on lab-vs-real-world gaps.
- Tor specifications (tor-spec, control-spec, rend-spec-v3, padding-spec) — authoritative protocol references.
