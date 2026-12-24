---
title: "Linux Namespaces & tc netem Emulation"
cluster: "Kernel & Tor"
tags:
  - onyx/kernel
  - onyx/emulation
---

# Kernel Network Emulation (`netns`, `veth`, `tc netem/tbf`, `onyx_probe`)

Powered by [[onyx-labd Privileged Daemon]], every Tor relay, client, bridge, and lab server runs inside an isolated PID-anchored Linux network namespace (`onyx-*`) on the private RFC 1918 subnet **`10.66.0.0/16`**.

## Capabilities
- **Topology Fabric:** Virtual Ethernet pairs (`ox*`) wired to an uplink-free core bridge with `nftables` egress lockdown (no default route to the host LAN/Internet).
- **Kernel Traffic Control (`tc`):** Applies genuine egress latency, normal/pareto jitter, random & Gilbert-Elliott packet loss (`tc netem`), and token-bucket rate caps (`tc tbf`) driven by [[Subsea Fiber Physics & Cable Failover]], [[LEO MEO GEO Satellite Constellations]], and [[Scenarios S06-S12 Network Conditions]].
- **Active Probes (`onyx_probe.py`):** Uses `time.monotonic_ns()` inside unprivileged client namespaces to measure TCP RTT (`run_tcp_rtt`), UDP loss & RFC 3550 jitter (`run_udp_seq`), HTTP goodput (`run_http_download`), Tor SOCKS TTFB (`run_tor_ttfb`), and **containment probes** (`1.1.1.1:80`, `8.8.8.8:53`, `192.0.2.1:80` must fail).

## Connected Nodes
- [[onyx-labd Privileged Daemon]] · [[Subsea Fiber Physics & Cable Failover]] · [[Node Isolation & Kernel Shaping (S24-S26)]] · [[Scenarios S06-S12 Network Conditions]] · [[Provenance Model]]
