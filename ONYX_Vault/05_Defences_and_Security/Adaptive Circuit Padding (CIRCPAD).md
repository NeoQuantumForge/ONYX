---
title: "Adaptive Circuit Padding (CIRCPAD / WTF-PAD)"
cluster: "Defences & Security"
tags:
  - onyx/defence
  - onyx/tor
  - onyx/padding
---

# Adaptive Circuit Padding State Machine (Phase 17)

Models and controls Tor's CIRCPAD / Interspace defense (`backend/app/geo/circuit_padding.py` + live `CircuitPadding 1` via Stem `SETCONF`).

## State Machine & Efficacy
- Transitions **`IDLE → BURST_OBSERVED → GAP_INJECTION`**, negotiating `PADDING_NEGOTIATE` frames and injecting `RELAY_DROP` decoy cells into statistically revealing inter-packet silence gaps.
- Avoids the 200%–400% overhead of constant-rate padding while slashing [[Website Fingerprinting (S20)]] recall from **`91.4% → ~31.0%`** ($p < 10^{-4}$, Cliff's $\delta = -0.85$ large) at **`+35.5%`** cell overhead (Stage 10 of [[14-Stage Master Viva Teleprompter]]).
- Combines with [[Node Isolation & Kernel Shaping (S24-S26)]] to neutralize [[Active Flow Watermarking]].

## Connected Nodes
- [[Defence Laboratory]] · [[Website Fingerprinting (S20)]] · [[Active Flow Watermarking]] · [[Private TestingTorNetwork]] · [[Scenarios S24-S30 Defensive Research]]
