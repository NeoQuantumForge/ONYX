---
title: "Private TestingTorNetwork"
cluster: "Kernel & Tor"
tags:
  - onyx/tor
  - onyx/infrastructure
---

# Private Tor Infrastructure (`TestingTorNetwork 1`)

ONYX orchestrates genuine Tor 0.4.9.x daemons strictly inside private networks — never touching the public Tor network.

## Dual Backends (ADR-003)
1. **Loopback Mode (Chutney / local Tor):** Zero Linux capabilities required; supports [[Scenarios S01-S05 Normal Operation]] on any dev machine.
2. **Namespaced Mode (`onyx-labd`):** Launches private Directory Authorities (`proc.tor_keygen`), Guards, Middles, Exits, Bridges, Clients, and [[v3 Onion Services & Rendezvous]] inside isolated [[Linux Namespaces & tc netem Emulation]].

## Telemetry & Auditing
- **Stem `ControlSocket`:** Unprivileged [[FastAPI Control Plane]] connects via Unix domain sockets in `ONYX_RUNTIME_DIR` using cookie auth, streaming live `CIRC`, `STREAM`, `ORCONN`, `BW`, `CIRC_BW`, `HS_DESC`, and `STATUS_CLIENT` events into [[EventBus & WebSocket Replay Hub]].
- **`audit_torrc()`:** Rejects any non-lab `DirAuthority`, `FallbackDir`, `Bridge`, or external `ExitPolicy` before launch (see [[Security Model & 5-Layer Isolation]]).

## Connected Nodes
- [[v3 Onion Services & Rendezvous]] · [[Pluggable Transports & Lab-CA PKI]] · [[3-Layer Onion Cryptography X-Ray]] · [[Conflux Multipath (Proposal 329)]] · [[Adaptive Circuit Padding (CIRCPAD)]] · [[Security Model & 5-Layer Isolation]]
