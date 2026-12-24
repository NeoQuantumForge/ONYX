---
title: "Tunnel Observatory & Protocol Laboratory UI"
cluster: "Frontend & Ops"
tags:
  - onyx/frontend
  - onyx/protocols
---

# Tunnel Observatory & Protocol Laboratory

Visual workspace for transport-layer inspection (`/api/v1/protocols/tunnels/*`), offline bridge configuration, and live censorship-circumvention testing.

## Capabilities
- Inspects live Tor `ORCONN` channel states, bridge lines, and active SOCKS probes (`POST /api/v1/tor/probes/socks`).
- Hosts the **Interactive Tunnel Attack Suite** (`POST /api/v1/protocols/tunnels/attack`) and offline Lab-CA WebTunnel planner from [[Pluggable Transports & Lab-CA PKI]].
- Feeds real-time state into [[Telemetry Wall (SOC View)]] and [[National DPI Censorship & Bypass]].

## Connected Nodes
- [[Frontend Command Center (18 Modules)]] · [[Pluggable Transports & Lab-CA PKI]] · [[National DPI Censorship & Bypass]] · [[Telemetry Wall (SOC View)]] · [[Private TestingTorNetwork]]
