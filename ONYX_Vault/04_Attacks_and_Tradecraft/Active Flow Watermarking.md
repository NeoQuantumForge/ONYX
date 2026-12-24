---
title: "Active Flow Watermarking"
cluster: "Attacks & Tradecraft"
tags:
  - onyx/attack
  - onyx/tradecraft
---

# Agency Tradecraft: Active Flow Watermarking

An active correlation attack (`agency_tradecraft.py` → `flow_watermark`) where a tapped or compromised Guard subtly modulates packet inter-departure timing to stamp a binary watermark onto the encrypted stream.

## Attack vs. Mitigation (Stage 11)
- **Attack:** At **`+14.6 dB`** signal-to-noise ratio, the watermark survives routine network jitter and locks onto the matching egress stream at **`96.4%`** confidence in seconds.
- **Mitigation:** Engaging [[Node Isolation & Kernel Shaping (S24-S26)]] (`S26` kernel `tc tbf/netem` token-bucket pacing) together with [[Adaptive Circuit Padding (CIRCPAD)]] at the Middle hop destroys the artificial timing cadence — crushing watermark SNR to **`-7.2 dB`** and collapsing correlation lock to **`10.8%`**.

## Connected Nodes
- [[Attack Laboratory]] · [[End-to-End Timing Correlation (S16-S17)]] · [[Node Isolation & Kernel Shaping (S24-S26)]] · [[Adaptive Circuit Padding (CIRCPAD)]] · [[14-Stage Master Viva Teleprompter]]
