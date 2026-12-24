---
title: "End-to-End Timing Correlation (S16–S17)"
cluster: "Attacks & Tradecraft"
tags:
  - onyx/attack
  - onyx/traffic-analysis
---

# End-to-End Timing Correlation (S16 & S17)

When an adversary observes **both** circuit ingress (Guard / client uplink) and egress (Exit / server uplink), encrypted traffic bursts can be correlated purely from packet timing and volume metadata without breaking AES or Curve25519.

## Analytical Pipeline
- Uses dual-vantage `.pcapng` traces from [[Packet Intelligence & TShark Pipeline]].
- Evaluated in [[Research Engine & Statistics]] via Pearson (Fisher-$z$ CI), Spearman (bootstrap CI), lag-recovering normalized cross-correlation ($\pm L$ window with permutation significance), DTW, ROC/AUC, and base-rate-adjusted precision.
- Amplified by [[Subsea Cable Passive Tapping (Upstream)]], [[Active Flow Watermarking]], and [[BGP Prefix Hijack & RAPTOR]].
- Mitigated by [[Adaptive Circuit Padding (CIRCPAD)]], [[Conflux Multipath (Proposal 329)]], and [[Node Isolation & Kernel Shaping (S24-S26)]].

## Connected Nodes
- [[Attack Laboratory]] · [[Research Engine & Statistics]] · [[Scenarios S13-S23 Adversarial Research]] · [[Adaptive Circuit Padding (CIRCPAD)]] · [[Conflux Multipath (Proposal 329)]] · [[14-Stage Master Viva Teleprompter]]
