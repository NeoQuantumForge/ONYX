---
title: "onyx-labd Privileged Daemon"
cluster: "Kernel & Tor"
tags:
  - onyx/kernel
  - onyx/labd
  - onyx/security
---

# Least-Privilege Kernel Helper (`onyx-labd`)

`backend/labd/` isolates all Linux kernel capabilities away from [[FastAPI Control Plane]]. Runs in Docker (`--profile netlab`) with `network_mode: none`, `privileged: false`, `read_only: true`, `cap_drop: [ALL]`, and strictly `cap_add: [NET_ADMIN, NET_RAW, SYS_ADMIN]`.

## Security & Ownership Invariants
- **Closed 42-Method JSON-RPC** over `AF_UNIX` (`0660`) with `SO_PEERCRED` UID validation — zero generic shell execution.
- **Resource Journal (`labd-journal.jsonl`):** Every created namespace, veth, bridge, firewall table, capture, and child process is journaled for clean teardown, crash recovery, and instant `lab.panic` (see [[Security Model & 5-Layer Isolation]]).
- **`capdrop_exec.py`:** Strips ambient/effective capabilities (`PR_SET_NO_NEW_PRIVS`) and sets `RLIMIT_NOFILE`/`RLIMIT_AS` before spawning child binaries.

## RPC Groups (42 Methods)
- `ns.*` (2) & `link.*` (4) & `tc.*` (3) → [[Linux Namespaces & tc netem Emulation]]
- `fw.*` (11) → [[National DPI Censorship & Bypass]], [[Rogue Exit & Selective Dropping (S15-S22)]], [[Node Isolation & Kernel Shaping (S24-S26)]]
- `route.*` (3) → [[BGP Prefix Hijack & RAPTOR]] (Linux policy routing `table 166`)
- `proc.*` (8) → [[Private TestingTorNetwork]] & `onyx_probe`
- `cap.*` (4) → [[Packet Intelligence & TShark Pipeline]]
- `lab.*` (7) → `lab.self_test`, `lab.verify_isolation`, `lab.cleanup`, `lab.panic`

## Connected Nodes
- [[Architecture Overview]] · [[Security Model & 5-Layer Isolation]] · [[Linux Namespaces & tc netem Emulation]] · [[Deployment Docker Native & CI-CD]]
