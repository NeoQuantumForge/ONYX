---
title: "Node Isolation & Kernel Traffic Shaping (S24–S26)"
cluster: "Defences & Security"
tags:
  - onyx/defence
  - onyx/kernel
---

# Compromised-Node Isolation (S24) & Kernel Shaping (S26)

- **S24 Compromised-Node Isolation:** Quarantines a malicious Guard or Exit relay via `nftables` (`fw.isolate_node` in [[onyx-labd Privileged Daemon]]), process termination, or private directory-authority rejection (`proc.set_auth_approved_routers`), defeating [[Sybil & Guard Eclipse (S13-S21)]] and [[Rogue Exit & Selective Dropping (S15-S22)]].
- **S26 Kernel Traffic Shaping:** Applies `tc tbf`/`htb` uplink pacing via [[Linux Namespaces & tc netem Emulation]] to smooth inter-packet bursts, neutralizing [[Active Flow Watermarking]] (SNR `+14.6 dB → -7.2 dB`) alongside [[Adaptive Circuit Padding (CIRCPAD)]].

## Connected Nodes
- [[Defence Laboratory]] · [[onyx-labd Privileged Daemon]] · [[Linux Namespaces & tc netem Emulation]] · [[Active Flow Watermarking]] · [[Sybil & Guard Eclipse (S13-S21)]] · [[Scenarios S24-S30 Defensive Research]]
