---
title: "REST API Reference (185 Endpoints)"
cluster: "Control Plane"
tags:
  - onyx/backend
  - onyx/api
---

# Complete REST API Surface (185 Endpoints + WebSocket)

All endpoints are mounted under `/api/v1` inside [[FastAPI Control Plane]] with auto-generated OpenAPI TypeScript types (`frontend/src/types/openapi.generated.ts`).

| Router | Endpoints | Linked Subsystem |
|---|---:|---|
| `/geo` | 32 | [[Geo-Infrastructure Service]], [[Subsea Fiber Physics & Cable Failover]], [[BGP Prefix Hijack & RAPTOR]], [[Equi-X Proof-of-Work & Vanguards (Prop 327)]] |
| `/experiments` & `/runs` | 27 | [[Experiment Engine & S01-S30 Catalogue]] |
| `/topologies` | 18 | [[Network Architect (2D React Flow)]] |
| `/attacks` & `/adversary-profiles` | 14 | [[Attack Laboratory]] |
| `/tor` | 13 | [[Private TestingTorNetwork]] |
| `/captures` | 12 | [[Packet Intelligence & TShark Pipeline]] |
| `/protocols` | 11 | [[Pluggable Transports & Lab-CA PKI]], [[Tunnel Observatory & Protocol Lab UI]] |
| `/defences` | 10 | [[Defence Laboratory]] |
| `/system` | 9 | [[Security Model & 5-Layer Isolation]], [[onyx-labd Privileged Daemon]] |
| `/deployments` | 7 | [[Linux Namespaces & tc netem Emulation]] |
| `/emulation` | 7 | [[Linux Namespaces & tc netem Emulation]] |
| `/analysis` | 7 | [[Research Engine & Statistics]] |
| `/traffic` | 7 | [[Linux Namespaces & tc netem Emulation]] |
| `/reports` | 6 | [[18-Section Research Reports & Jupyter Bundle]] |
| `/auth` & `/events` | 5 | [[FastAPI Control Plane]], [[EventBus & WebSocket Replay Hub]] |

## Connected Nodes
- [[FastAPI Control Plane]] · [[Frontend Command Center (18 Modules)]] · [[00 - ONYX Knowledge Graph Hub]]
