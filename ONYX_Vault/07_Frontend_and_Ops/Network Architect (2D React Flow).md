---
title: "Network Architect (2D React Flow)"
cluster: "Frontend & Ops"
tags:
  - onyx/frontend
  - onyx/topology
---

# Network Architect — 2D Topology Editor

![[11_network_architect.png|650]]

Cisco Packet Tracer-style 2D topology editor built on **`@xyflow/react`** (ADR-008 in [[Architecture Overview]]).

## Key Features
- Drag-and-drop Tor role palette (DirAuthority, Guard, Middle, Exit, Bridge, Client, Onion Service) with real-time L3/Tor validation.
- Versioned topologies with **`409` optimistic concurrency** (`If-Match: version`), immutable revisions in [[Database Schema (25 Tables)]], and lossless JSON/YAML import/export.
- Shares live bidirectional state with [[3D Globe Mode & PiP Mini-Globe]] via [[EventBus & WebSocket Replay Hub]] and supports [[Live World Mode (Tor Onionoo)]].

## Connected Nodes
- [[Frontend Command Center (18 Modules)]] · [[3D Globe Mode & PiP Mini-Globe]] · [[EventBus & WebSocket Replay Hub]] · [[Database Schema (25 Tables)]] · [[Live World Mode (Tor Onionoo)]]
