---
title: "Research Engine & Statistical Methodology"
cluster: "Packet & Research"
tags:
  - onyx/research
  - onyx/statistics
---

# Research & Analytics Engine (`backend/app/research/`)

Operates strictly on stored artefacts (never drives live infrastructure), tagging all outputs `INFERRED` under [[Provenance Model]] with master deterministic seed **`424242`**.

## Statistical Suite (`statistics.py` & `comparison.py`)
- **Descriptives & Intervals:** NumPy `ddof=1` std, percentiles ($p_5$–$p_{99}$), Student-$t$, Wilson score failure CIs, and **seeded percentile/block bootstrap 95% CIs** (2,000–10,000 resamples).
- **Hypothesis & Effect Sizes:** **Mann-Whitney U**, **2-sample Kolmogorov-Smirnov**, **Welch's $t$-test**, **Cliff's $\delta$** (Romano bands), pooled **Cohen's $d$**, and **Holm-Bonferroni** multiplicity correction.
- **RFC 3550 Jitter:** $J_i = J_{i-1} + \frac{|D(i-1, i)| - J_{i-1}}{16}$.
- **Signal & ML Modules:** Flow correlation (`correlation.py` → [[End-to-End Timing Correlation (S16-S17)]]), session-disjoint kFP+CUMUL ML (`fingerprinting.py` → [[Website Fingerprinting (S20)]]), and ground-truth anomaly detection (`anomaly_detection.py` → `S28`).

## Connected Nodes
- [[Provenance Model]] · [[Packet Intelligence & TShark Pipeline]] · [[End-to-End Timing Correlation (S16-S17)]] · [[Website Fingerprinting (S20)]] · [[Defence Laboratory]] · [[18-Section Research Reports & Jupyter Bundle]]
