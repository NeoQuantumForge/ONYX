---
title: "Architecture Overview"
cluster: "Hub"
tags:
  - onyx/architecture
  - onyx/hub
---

# System Architecture & ADRs

ONYX is a **modular monolith control plane** paired with a **minimal least-privilege kernel daemon** (`onyx-labd`) and a real-time React + Three.js frontend.

```mermaid
flowchart LR
    FE["Frontend Command Center
React · Three.js · React Flow"] <-->|"HTTP + WS (127.0.0.1)"| API["FastAPI Control Plane
cap_drop ALL"]
    API <--> DB[("SQLite WAL
25 Tables")]
    API <-->|"AF_UNIX 42-RPC"| LABD["onyx-labd
NET_ADMIN · NET_RAW · SYS_ADMIN"]
    LABD --> NS["Linux NetNS (10.66.0.0/16)
Tor · tc netem · nftables · dumpcap"]
```

## Core Tiers
1. **Frontend:** [[Frontend Command Center (18 Modules)]] rendering [[3D Globe Mode & PiP Mini-Globe]], [[Network Architect (2D React Flow)]], and [[Telemetry Wall (SOC View)]].
2. **Control Plane:** [[FastAPI Control Plane]] hosting [[EventBus & WebSocket Replay Hub]], [[Database Schema (25 Tables)]], [[Geo-Infrastructure Service]], [[Research Engine & Statistics]], and [[Experiment Engine & S01-S30 Catalogue]].
3. **Privileged Runtime:** [[onyx-labd Privileged Daemon]] managing [[Linux Namespaces & tc netem Emulation]], [[Private TestingTorNetwork]], and [[Packet Intelligence & TShark Pipeline]].

## Architecture Decision Records (ADR-001 to ADR-010)
| ADR | Decision | Why |
|---|---|---|
| **001** | Modular monolith + [[onyx-labd Privileged Daemon]] | Concentrates Linux capabilities in a closed 42-RPC helper |
| **002** | Tor `ControlSocket` (Unix) + cookie auth | Reachable across netns via filesystem without host routing leaks |
| **003** | Dual Tor backends (Loopback Chutney + Namespaced) | Zero-cap laptop dev + full kernel emulation in netlab mode |
| **004** | Single [[EventBus & WebSocket Replay Hub]] | Eliminates Architect vs. Globe state drift |
| **005** | Mandatory [[Provenance Model]] | Backend writers enforce `REAL` / `SIMULATED` / `INFERRED` |
| **006** | Unmodified Tor binaries | Avoids patch drift and ethical scope creep |
| **007** | SQLAlchemy 2.x async + Alembic on SQLite WAL | Portable schema ready for PostgreSQL |
| **008** | React Flow (2D) + React Three Fiber (3D) | Best-in-class editing UX and WebGL visualization |
| **009** | Matplotlib + ReportLab PDF | Lightweight reproducible [[18-Section Research Reports & Jupyter Bundle]] |
| **010** | POSIX `ONYX_RUNTIME_DIR` for sockets/keys | Avoids NTFS permission failures on Tor `0700` dirs |

## Connected Nodes
- [[00 - ONYX Knowledge Graph Hub]] · [[Security Model & 5-Layer Isolation]] · [[Performance Profiling & Benchmarks]] · [[Deployment Docker Native & CI-CD]]
