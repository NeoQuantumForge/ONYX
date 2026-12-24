---
title: "EventBus & WebSocket Replay Hub"
cluster: "Control Plane"
tags:
  - onyx/backend
  - onyx/realtime
---

# Transactional Outbox EventBus & WebSocket Replay Hub

Implements **ADR-004** from [[Architecture Overview]]: one canonical monotonic sequence-numbered event stream unifying every backend subsystem and frontend view.

## How Synchronization Works
1. Every state mutation in [[FastAPI Control Plane]] writes domain state + persists an event envelope (`seq`, timestamp, provenance from [[Provenance Model]]) to the `events` table in [[Database Schema (25 Tables)]].
2. The WebSocket hub (`WS /api/v1/ws?since_seq=N`) fans out events to [[Frontend Command Center (18 Modules)]].
3. Reconnecting clients automatically replay missed events from `since_seq` — zero lost updates across [[Network Architect (2D React Flow)]], [[3D Globe Mode & PiP Mini-Globe]], and [[Telemetry Wall (SOC View)]].
4. Benchmarked at **`469.8–556.2 events/s`** (`p95: 2.93–3.72 ms`) on SQLite WAL — see [[Performance Profiling & Benchmarks]].

## Connected Nodes
- [[FastAPI Control Plane]] · [[Database Schema (25 Tables)]] · [[Frontend Command Center (18 Modules)]] · [[Telemetry Wall (SOC View)]] · [[Network Architect (2D React Flow)]] · [[3D Globe Mode & PiP Mini-Globe]]
