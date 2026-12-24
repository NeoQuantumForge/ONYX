---
title: "LEO / MEO / GEO Satellite Constellations"
cluster: "Geo & Physics"
tags:
  - onyx/geo
  - onyx/satellites
---

# Orbital Satellite Constellations (`satellites.py`)

Models three orbital relay shells rendered live as 3D orbital rings in [[3D Globe Mode & PiP Mini-Globe]]:

| Orbital Shell | Altitude | Modeled RTT | Strategic Role |
|---|---:|---:|---|
| **LEO** | 550 – 710 km | `29 – 43 ms` | Competitive with fiber; bypasses terrestrial ISP & coastal landing taps (mitigates [[Subsea Cable Passive Tapping (Upstream)]]) |
| **MEO** | 8,062 – 9,200 km | `128 – 148 ms` | Broad regional footprint, moderate latency |
| **GEO** | 35,786 km | `562 – 592 ms` | Hemispherical backup reachability at high propagation delay |

> [!info] Provenance Honesty
> Per [[Provenance Model]], satellite RTTs are catalogue-modeled per orbital node (`SIMULATED`) and pushed into kernel interfaces via [[Linux Namespaces & tc netem Emulation]].

## Connected Nodes
- [[Geo-Infrastructure Service]] · [[Subsea Fiber Physics & Cable Failover]] · [[Orbital Jamming & Spoofing]] · [[Subsea Cable Passive Tapping (Upstream)]] · [[3D Globe Mode & PiP Mini-Globe]]
