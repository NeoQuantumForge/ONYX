---
title: "Security Model & 5-Layer Isolation"
cluster: "Defences & Security"
tags:
  - onyx/security
  - onyx/isolation
---

# 5-Layer Defense-in-Depth Isolation Model

```mermaid
flowchart TD
    L1["Layer 1: Config (TestingTorNetwork 1, Lab DirAuthority, Exit ⊆ 10.66.0.0/16)"] --> L2
    L2["Layer 2: Network (No default route, uplink-free bridge, nftables lockdown)"] --> L3
    L3["Layer 3: Privilege (cap_drop ALL backend, closed 42-RPC labd, capdrop_exec)"] --> L4
    L4["Layer 4: Resources (12/30/60 Tor caps, capture quotas, CPU/RAM watchdog)"] --> L5
    L5["Layer 5: Procedure (7-gate preflight, containment probe, audit log, Panic)"]
```

## 7-Gate Preflight (`experiments/preflight.py`)
Refuses to start any experiment (`experiment.refused`) unless all checks pass: environment/POSIX check, RFC 1918 CIDR non-overlap, `torrc` security audit, `labd` `lab.self_test`, RAM/CPU/disk profile admission, cleanup journal writability, and post-deploy **containment probe** (`1.1.1.1`, `8.8.8.8`, `192.0.2.1` must fail).

## Emergency Stop (Panic)
Always available in the UI header, via `POST /api/v1/system/panic`, `python -m app.cli panic`, or `sudo ./scripts/onyx-labd.sh panic` — kills all journaled processes (`SIGKILL`) and purges all `onyx-*` namespaces, `ox*` links, and `inet onyx` tables.

## Connected Nodes
- [[Architecture Overview]] · [[onyx-labd Privileged Daemon]] · [[Security Hardening Audit (Phase 13)]] · [[Private TestingTorNetwork]] · [[Experiment Engine & S01-S30 Catalogue]]
