---
title: "National DPI Censorship & WebTunnel Bypass"
cluster: "Geo & Physics"
tags:
  - onyx/geo
  - onyx/censorship
---

# Sovereign National DPI Censorship & WebTunnel Bypass

Simulates state-level Deep Packet Inspection firewalls (e.g., China/Russia profiles) enforced in the Linux kernel.

## Mechanism
1. **Block (`POST /api/v1/geo/censorship/{CC}`):** [[onyx-labd Privileged Daemon]] installs real `nftables` rules (`fw.apply_country_dpi`) dropping standard Tor ORPort handshakes, directory authorities, and `obfs4` bridges leaving the censored client namespace.
2. **Bypass (`POST /api/v1/geo/censorship/{CC}/bypass`):** Switching the client onto a **WebTunnel HTTPS bridge** from [[Pluggable Transports & Lab-CA PKI]] wraps Tor inside TLS 1.3 / HTTP/2 Upgrade on port `443`, piercing the censor (`effective_blocked: false`) — Stage 8 of [[14-Stage Master Viva Teleprompter]].

## Connected Nodes
- [[Geo-Infrastructure Service]] · [[onyx-labd Privileged Daemon]] · [[Pluggable Transports & Lab-CA PKI]] · [[Tunnel Observatory & Protocol Lab UI]] · [[14-Stage Master Viva Teleprompter]]
