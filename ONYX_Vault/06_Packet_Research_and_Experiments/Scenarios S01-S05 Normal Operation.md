---
title: "Scenarios S01–S05: Normal Operation"
cluster: "Packet & Research"
tags:
  - onyx/experiments
  - onyx/scenarios
---

# Scenarios S01–S05 — Normal Tor Operation

| ID | Scenario | Prereq | Key Measurements |
|---|---|---|---|
| **S01** | Private Tor network initialization | `L` | Consensus time, per-client bootstrap, relay flags |
| **S02** | Circuit construction | `L` | `CIRC` build-time distribution, failure reasons, hop-role mix |
| **S03** | Circuit monitoring | `L` | `MaxCircuitDirtiness` rotation, circuit lifetime, guard stability |
| **S04** | Multiple-client traffic | `L` (`N`) | Per-client goodput/TTFB, relay BW, Jain fairness index |
| **S05** | Onion-service availability | `L` | Descriptor publish/fetch, intro/rend connection time, success rate |

## Connected Nodes
- [[Experiment Engine & S01-S30 Catalogue]] · [[Private TestingTorNetwork]] · [[v3 Onion Services & Rendezvous]]
