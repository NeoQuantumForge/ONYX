---
title: "Telemetry Wall (SOC View)"
cluster: "Frontend & Ops"
tags:
  - onyx/frontend
  - onyx/soc
---

# Telemetry Wall — Unified SOC Command View

![[10_telemetry_wall_soc.png|650]]

Read-only live Security Operations Center dashboard (`TelemetryWallPage.tsx` + `telemetryWallStore.ts`, 1,976 LOC) added in post-Phase 18 polish.

## Capabilities
- Synchronizes live KPIs across [[Attack Laboratory]], [[Defence Laboratory]], [[Geo-Infrastructure Service]], [[Tunnel Observatory & Protocol Lab UI]], and Performance Lab via `labMutationBus` post-mutation diff sync.
- Displays country/ASN/protocol mix, baseline diffing, top active Tor circuits, and submarine cable / orbital satellite operational health.
- Supports a live **50/50 Split-View** right next to [[3D Globe Mode & PiP Mini-Globe]].

## Connected Nodes
- [[Frontend Command Center (18 Modules)]] · [[3D Globe Mode & PiP Mini-Globe]] · [[EventBus & WebSocket Replay Hub]] · [[Geo-Infrastructure Service]] · [[Phase 1-18 Engineering Roadmap]]
