---
title: "Website Fingerprinting (S20)"
cluster: "Attacks & Tradecraft"
tags:
  - onyx/attack
  - onyx/ml
---

# Website Fingerprinting Attack (S20)

Unlike [[End-to-End Timing Correlation (S16-S17)]], Website Fingerprinting requires only a **single local passive observer** between Client and Entry Guard (e.g., local ISP or Wi-Fi tap).

## Implementation & Integrity
- Combined **k-Fingerprinting (kFP) + CUMUL** Random Forest classifier inside [[Research Engine & Statistics]] (`fingerprinting.py`), achieving **`~91.4%` recall** on undefended closed-world traces vs. `10%` chance baseline.
- Enforces **session-disjoint train/CV/test splitting** *before* scaling/selection (zero packet leakage) and reports open-world base-rate precision.
- Profiled & optimized **5.65× faster** (`4,568 ms → 807.83 ms`) in [[Performance Profiling & Benchmarks]].
- Defended by [[Adaptive Circuit Padding (CIRCPAD)]] (drops recall `91.4% → ~31.0%`, Cliff's $\delta = -0.85$ large).

## Connected Nodes
- [[Attack Laboratory]] · [[Research Engine & Statistics]] · [[Adaptive Circuit Padding (CIRCPAD)]] · [[Performance Profiling & Benchmarks]] · [[14-Stage Master Viva Teleprompter]]
