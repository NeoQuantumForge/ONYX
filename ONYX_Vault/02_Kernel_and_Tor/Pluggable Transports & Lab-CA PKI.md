---
title: "Pluggable Transports & Offline Lab-CA PKI"
cluster: "Kernel & Tor"
tags:
  - onyx/tor
  - onyx/protocols
  - onyx/censorship
---

# Pluggable Transports (`obfs4` & WebTunnel) & Offline Lab-CA

![[03_protocol_lab_webtunnel.png|650]]

`backend/app/protocols/` manages bridge line validation, transport comparison (`S27`), and offline TLS 1.3 fronting for censorship-circumvention experiments.

## Core Components
- **Per-Installation Lab-CA PKI (`webtunnel.py`):** Generates `0600` private CA & leaf keys inside POSIX `ONYX_RUNTIME_DIR` strictly restricted to lab CIDRs and `*.onyx.lab` (public IPs/domains rejected with HTTP `422` per [[Security Hardening Audit (Phase 13)]]).
- **`obfs4` vs. `WebTunnel`:** While `obfs4` produces high-entropy random-looking streams that active DPI censors can flag, **WebTunnel** wraps Tor inside standard HTTP/2 Upgrade over TLS 1.3 on port `443` behind a reverse proxy — cleanly piercing [[National DPI Censorship & Bypass]].
- Inspected live in [[Tunnel Observatory & Protocol Lab UI]] and benchmarked in [[Scenarios S24-S30 Defensive Research]] (`S27`).

## Connected Nodes
- [[Private TestingTorNetwork]] · [[National DPI Censorship & Bypass]] · [[Tunnel Observatory & Protocol Lab UI]] · [[Security Hardening Audit (Phase 13)]] · [[Scenarios S24-S30 Defensive Research]]
