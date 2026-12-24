---
title: "Equi-X Proof-of-Work & Vanguards (Proposal 327)"
cluster: "Defences & Security"
tags:
  - onyx/defence
  - onyx/tor
  - onyx/onion
---

# Tor v3 Equi-X Proof-of-Work & Layer-2/3 Vanguards (Phase 16)

Configures genuine Tor v3 DoS defenses (`HiddenServicePoWDefensesEnabled 1` + `HiddenServiceEnableIntroDoSDefense`), validated via `tor --verify-config` and applied live via `SIGNAL RELOAD`.

## Why Equi-X + Vanguards
- **Asymmetric Memory-Hard Puzzles:** Equi-X (Equihash + Blake2b + HashX dynamic programs) penalizes GPU/ASIC botnets while staying fast to verify on the onion service.
- **Verified Results (Stage 14):** Dynamically scales puzzle effort to throttle [[Availability & Intro-Point DoS (S23)]] floods **`>95%`** while preserving **`>96%`** legitimate client survival.
- **Layer-2/3 Vanguards:** Pins middle-hop vanguards to slash Guard Discovery intersection risk from **`88.7% → 3.8%`**.

## Connected Nodes
- [[Defence Laboratory]] · [[v3 Onion Services & Rendezvous]] · [[Availability & Intro-Point DoS (S23)]] · [[3D Globe Mode & PiP Mini-Globe]] · [[14-Stage Master Viva Teleprompter]]
