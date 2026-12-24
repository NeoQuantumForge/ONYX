---
title: "Conflux Multipath (Proposal 329)"
cluster: "Defences & Security"
tags:
  - onyx/defence
  - onyx/tor
  - onyx/multipath
---

# Conflux Multipath Traffic Splitting (Tor Proposal 329)

Splits a single logical stream simultaneously across two geographically **hop-disjoint 3-hop circuits** (`Leg A` + `Leg B`) that recombine at the Exit (`POST /api/v1/geo/conflux/enable`).

## Performance & Anonymity Impact
- **Throughput Gain:** Delivers **`+40%–85%`** aggregate goodput by eliminating single-path relay bottlenecks using RTT-aware low-RTT cell scheduling (`CONFLUX_LINK` / `CONFLUX_SWITCH`).
- **Traffic-Analysis Friction:** Fragments burst timing signatures across distinct [[Subsea Fiber Physics & Cable Failover]] corridors, complicating passive single-link [[End-to-End Timing Correlation (S16-S17)]].
- Rendered as dual-color parallel arcs on [[3D Globe Mode & PiP Mini-Globe]] (Stage 4 of [[14-Stage Master Viva Teleprompter]]).

## Connected Nodes
- [[Defence Laboratory]] · [[Private TestingTorNetwork]] · [[End-to-End Timing Correlation (S16-S17)]] · [[Subsea Fiber Physics & Cable Failover]] · [[3D Globe Mode & PiP Mini-Globe]]
