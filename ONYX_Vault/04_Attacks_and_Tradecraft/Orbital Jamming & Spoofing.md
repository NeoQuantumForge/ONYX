---
title: "Orbital RF Jamming & Spoofing"
cluster: "Attacks & Tradecraft"
tags:
  - onyx/attack
  - onyx/tradecraft
  - onyx/satellites
---

# Agency Tradecraft: Orbital RF Jamming & Signal Spoofing

Models electronic-warfare disruption of an active LEO satellite Tor uplink (`agency_tradecraft.py` → `satellite_jam_spoof`).

## Attack vs. Mitigation (Stage 7)
- **Attack:** Injects real kernel `tc netem` loss and handover jitter via [[Linux Namespaces & tc netem Emulation]], driving orbital packet loss to **`74.5%`** and **`+168 ms`** jitter.
- **Mitigation:** Authenticated Multi-Constellation & Subsea Failover evacuates traffic back onto verified [[Subsea Fiber Physics & Cable Failover]], restoring **`0.2%`** packet loss and **`+14 ms`** jitter.

## Connected Nodes
- [[Attack Laboratory]] · [[LEO MEO GEO Satellite Constellations]] · [[Subsea Fiber Physics & Cable Failover]] · [[Linux Namespaces & tc netem Emulation]] · [[14-Stage Master Viva Teleprompter]]
