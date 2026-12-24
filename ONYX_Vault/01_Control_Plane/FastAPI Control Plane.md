---
title: "FastAPI Control Plane"
cluster: "Control Plane"
tags:
  - onyx/backend
  - onyx/control-plane
---

# FastAPI Control Plane (`onyx-backend`)

Unprivileged Python 3.11+ (3.12 Docker / 3.14 native) control plane running with `cap_drop: [ALL]`, `no-new-privileges: true`, and `read_only: true` root filesystem.

## Key Responsibilities
- Exposes **185 REST endpoints** across 15 modular routers (see [[REST API Reference (185 Endpoints)]]) and the real-time [[EventBus & WebSocket Replay Hub]].
- Validates every request with Pydantic v2 schemas and syncs contracts to TypeScript via `scripts/gen_types.sh --check`.
- Enforces loopback-only binding (`127.0.0.1:8000`), `TrustedHostMiddleware`, strict CORS, 256-bit `0600` bootstrap token with live rotation (`POST /api/v1/auth/rotate`), `HttpOnly; SameSite=Strict` cookies + `X-ONYX-CSRF`, and defensive security headers (see [[Security Hardening Audit (Phase 13)]]).
- Talks to [[onyx-labd Privileged Daemon]] exclusively over an `AF_UNIX` socket and to [[Private TestingTorNetwork]] daemons via Stem Unix `ControlSocket`s.

## Connected Nodes
- [[Architecture Overview]] · [[REST API Reference (185 Endpoints)]] · [[EventBus & WebSocket Replay Hub]] · [[Database Schema (25 Tables)]] · [[Performance Profiling & Benchmarks]] · [[Security Model & 5-Layer Isolation]]
