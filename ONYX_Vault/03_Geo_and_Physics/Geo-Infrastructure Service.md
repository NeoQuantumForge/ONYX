---
title: "Geo-Infrastructure Service"
cluster: "Geo & Physics"
tags:
  - onyx/geo
  - onyx/infrastructure
---

# Geo-Infrastructure Engine (`backend/app/geo/` — 14 Modules, 9,017 LOC)

Powers the global cyber-physical layer exposed via 32 endpoints under `/api/v1/geo` (see [[REST API Reference (185 Endpoints)]]).

## Sub-Modules
- **47 Countries & Intelligence Jurisdictions (`countries.py`):** Maps nations (`RU, CN, AU, BR, AR, DE, SG, US`, etc.) with ASNs, coastal landing stations, and **Five / Nine / Fourteen Eyes** jurisdiction warnings, plus 1..N multi-country scaling.
- **Physics & Cables:** [[Subsea Fiber Physics & Cable Failover]] (`physics.py`, `cables.py`, `impact.py`).
- **Orbital Links:** [[LEO MEO GEO Satellite Constellations]] (`satellites.py`).
- **Routing & Censorship:** [[BGP Prefix Hijack & RAPTOR]] (`bgp.py`), [[National DPI Censorship & Bypass]].
- **Protocol & Agency Labs:** [[Equi-X Proof-of-Work & Vanguards (Prop 327)]] (`onion_pow.py`), [[Adaptive Circuit Padding (CIRCPAD)]] (`circuit_padding.py`), [[3-Layer Onion Cryptography X-Ray]] (`onion_xray.py`), [[Live World Mode (Tor Onionoo)]] (`live_world.py`), [[18-Section Research Reports & Jupyter Bundle]] (`research_bundle.py`).

## Connected Nodes
- [[00 - ONYX Knowledge Graph Hub]] · [[3D Globe Mode & PiP Mini-Globe]] · [[Subsea Fiber Physics & Cable Failover]] · [[LEO MEO GEO Satellite Constellations]] · [[BGP Prefix Hijack & RAPTOR]] · [[Telemetry Wall (SOC View)]]
