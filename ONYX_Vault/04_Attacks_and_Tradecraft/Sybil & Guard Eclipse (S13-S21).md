---
title: "Sybil & Guard Eclipse (S13–S21)"
cluster: "Attacks & Tradecraft"
tags:
  - onyx/attack
  - onyx/sybil
---

# Sybil Relay Injection & Guard Eclipse (S13 & S21)

Models an adversary injecting $k$ malicious relays into the consensus to increase the probability of dominating Entry Guard (or dual Guard+Exit) selection.

## Hybrid Evaluation
- **Real Component:** Deploys designated malicious relays inside [[Private TestingTorNetwork]] and measures actual circuit compromise fraction (`S13`, `S16`).
- **Simulated Component (`POST /api/v1/models/sybil`):** Runs seeded Monte-Carlo $P(\text{compromise})$ simulations over time with bootstrap 95% CIs (`S21`), clearly tagged `SIMULATED` under [[Provenance Model]].
- **Defence:** Mitigated by [[Node Isolation & Kernel Shaping (S24-S26)]] (`S24` network & authority quarantine) and [[RPKI ROV & Counter-RAPTOR]].

## Connected Nodes
- [[Attack Laboratory]] · [[Scenarios S13-S23 Adversarial Research]] · [[Node Isolation & Kernel Shaping (S24-S26)]] · [[14-Stage Master Viva Teleprompter]]
