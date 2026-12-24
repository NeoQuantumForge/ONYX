---
title: "Scenarios S06–S12: Network Conditions"
cluster: "Packet & Research"
tags:
  - onyx/experiments
  - onyx/scenarios
---

# Scenarios S06–S12 — Kernel Network Conditions

| ID | Scenario | Prereq | Key Measurements |
|---|---|---|---|
| **S06** | High latency (50/150/300 ms) | `N` | RTT, TTFB, circuit build time, `BUILDTIMEOUT_SET` |
| **S07** | Variable jitter (10–100 ms) | `N` | RFC 3550 jitter, TCP retransmissions, reorder side-effects |
| **S08** | Bandwidth restriction (`tbf` 0.5/2/10 Mbit/s) | `N` | Goodput, queueing delay, Tor `BW` |
| **S09** | Packet loss (0.5–10% random / Gilbert-Elliott) | `N` | Throughput collapse curve, circuit failures |
| **S10** | Network partition (`nftables`) | `N` | Consensus split effects, heal → recovery time |
| **S11** | Relay failure (process kill) | `L`/`N` | Stream failures, affected circuits, rebuild latency |
| **S12** | Circuit recovery under faults | `N` | Censored recovery-time distribution under latency/loss |

## Connected Nodes
- [[Experiment Engine & S01-S30 Catalogue]] · [[Linux Namespaces & tc netem Emulation]] · [[Subsea Fiber Physics & Cable Failover]]
