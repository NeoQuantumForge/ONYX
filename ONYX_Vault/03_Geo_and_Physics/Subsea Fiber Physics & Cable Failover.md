---
title: "Subsea Fiber Physics & Cable Failover"
cluster: "Geo & Physics"
tags:
  - onyx/geo
  - onyx/physics
---

# Subsea Fiber Physics & Mid-Run Cable Severing

Implemented in pure Python math (`backend/app/geo/physics.py` & `cables.py`) with zero external GIS libraries.

## Optical Propagation Model
- **Great-Circle Distance:** Haversine formula with Earth mean radius $R = 6371\,\text{km}$, scaled by route corridor factors ($1.22\times$ terrestrial, $1.15\times$ subsea).
- **Silica Speed of Light:** Refractive index $n \approx 1.47$ yields $v_{\text{fiber}} \approx 200\,\text{km/ms}$:
  $$\text{RTT}_{\text{fiber}} = \frac{d_{\text{corridor}}\,(\text{km})}{200\,\text{km/ms}} \times 2$$
- **Kernel Injection:** Pushes calculated RTT and jitter directly into namespace interfaces via [[Linux Namespaces & tc netem Emulation]].

## Cable Severing & Automatic Failover
Toggling a submarine cable (e.g., **MAREA** transatlantic via `POST /api/v1/geo/cables/marea/toggle`) injects **`100%` `tc netem` loss**, emits `geo.circuit_failover`, and automatically re-routes circuits across intact subsea corridors or [[LEO MEO GEO Satellite Constellations]] (Stages 2 & 5 of [[14-Stage Master Viva Teleprompter]]).

## Connected Nodes
- [[Geo-Infrastructure Service]] · [[Linux Namespaces & tc netem Emulation]] · [[LEO MEO GEO Satellite Constellations]] · [[Subsea Cable Passive Tapping (Upstream)]] · [[3D Globe Mode & PiP Mini-Globe]]
