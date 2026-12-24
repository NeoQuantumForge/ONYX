---
title: "BGP Prefix Hijack & Asymmetric RAPTOR"
cluster: "Geo & Physics"
tags:
  - onyx/geo
  - onyx/routing
  - onyx/attack
---

# BGP Prefix Hijacking & Asymmetric RAPTOR (Phase 15)

Demonstrates routing-layer deanonymization where a rogue Autonomous System announces a more-specific **`/25` BGP sub-prefix** to bend Guard relay traffic through its network.

## Real Kernel Execution (`onyx-labd`)
- Installs genuine Linux policy routing inside **routing table `166`** (`route.apply_bgp_hijack`) combined with `nftables` TCP ACK return-path marking inside [[onyx-labd Privileged Daemon]].
- **Why Asymmetric RAPTOR Works:** Even intercepting *only* the forward path or *only* the return TCP ACK stream provides enough timing/volume signal for [[End-to-End Timing Correlation (S16-S17)]].
- **Countermeasure:** Deflected cryptographically by [[RPKI ROV & Counter-RAPTOR]] (Stage 13 of [[14-Stage Master Viva Teleprompter]]).

## Connected Nodes
- [[Geo-Infrastructure Service]] · [[onyx-labd Privileged Daemon]] · [[RPKI ROV & Counter-RAPTOR]] · [[End-to-End Timing Correlation (S16-S17)]] · [[14-Stage Master Viva Teleprompter]]
