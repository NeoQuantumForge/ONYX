---
title: "Subsea Cable Passive Tapping (Upstream)"
cluster: "Attacks & Tradecraft"
tags:
  - onyx/attack
  - onyx/tradecraft
  - onyx/geo
---

# Agency Tradecraft: "Upstream" Subsea Cable Passive Tapping

Models Five/Nine/Fourteen-Eyes intelligence collection using optical fiber splitters at submarine cable landing stations (`agency_tradecraft.py` → `subsea_tap`).

## Attack vs. Mitigation (Stage 6)
- **Attack:** Even when every Tor relay is honest, passively tapping both ingress and egress submarine landing corridors yields **`94.2%`** dual-end correlation confidence via [[End-to-End Timing Correlation (S16-S17)]].
- **Mitigation:** Lifting client ingress off the tapped subsea corridor onto an orbital hop via [[LEO MEO GEO Satellite Constellations]] + disjoint routing breaks dual-end visibility, collapsing correlation confidence from **`94.2% → 11.4%`**.

## Connected Nodes
- [[Attack Laboratory]] · [[Subsea Fiber Physics & Cable Failover]] · [[LEO MEO GEO Satellite Constellations]] · [[End-to-End Timing Correlation (S16-S17)]] · [[14-Stage Master Viva Teleprompter]]
