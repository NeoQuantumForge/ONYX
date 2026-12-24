---
title: "Rogue Exit Tampering & Selective Packet Dropping (S15 & S22)"
cluster: "Attacks & Tradecraft"
tags:
  - onyx/attack
  - onyx/exit
---

# Rogue Exit Tampering (S15) & Selective Packet Dropping (S22)

- **Rogue Exit (`S15`):** Because standard web exits decrypt Layer 1 of [[3-Layer Onion Cryptography X-Ray]], a compromised Exit can observe plaintext HTTP, attempt SSL-stripping, or forge DNS responses (Stage 12 of [[14-Stage Master Viva Teleprompter]]: `7` cleartext leak alerts).
- **Selective Dropping (`S22`):** [[onyx-labd Privileged Daemon]] enforces kernel `nftables` `fw.selective_drop` to discard $p\%$ of packets by peer or size, forcing circuit/stream rebuilds or degrading uncompromised paths.
- **Defences:** Moving services onto [[v3 Onion Services & Rendezvous]] eliminates Exit relays completely (`7 → 0` cleartext leaks), while [[Node Isolation & Kernel Shaping (S24-S26)]] quarantines rogue nodes.

## Connected Nodes
- [[Attack Laboratory]] · [[v3 Onion Services & Rendezvous]] · [[3-Layer Onion Cryptography X-Ray]] · [[Node Isolation & Kernel Shaping (S24-S26)]] · [[onyx-labd Privileged Daemon]]
