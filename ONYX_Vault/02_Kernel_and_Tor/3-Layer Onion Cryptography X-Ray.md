---
title: "3-Layer Onion Cryptography X-Ray"
cluster: "Kernel & Tor"
tags:
  - onyx/tor
  - onyx/crypto
---

# 3-Layer Onion-Peel Cryptography X-Ray (Phase 17)

Interactive inspection (`GET /api/v1/geo/circuits/xray`) revealing how fixed 512-byte Tor cells traverse Guard, Middle, and Exit hops without any single relay knowing both endpoints.

```mermaid
sequenceDiagram
    participant C as Client
    participant G as Entry Guard (L3)
    participant M as Middle Relay (L2)
    participant E as Exit / Rendezvous (L1)
    C->>G: Cell [512B] = L3(ntor) + L2(ntorv3) + L1(Inner TLS)
    Note over G: Peels Layer 3 (ephemeral CircID)<br/>Knows Client IP only
    G->>M: Forward L2 + L1
    Note over M: Peels Layer 2 (ephemeral CircID)<br/>Blind to both ends
    M->>E: Forward L1
    Note over E: Peels Layer 1<br/>Knows Destination only
```

## Key Technical Facts
- Uses Curve25519 `ntor`/`ntorv3` handshakes, ephemeral 32-bit `CircID`s, `TLS 1.3 + AES-128-CTR`, and 514-byte Link v4 framing.
- Fixed 512-byte cell padding prevents naive packet-length correlation, pushing adversaries toward [[End-to-End Timing Correlation (S16-S17)]] and [[Website Fingerprinting (S20)]].
- Showcased in Stage 3 of [[14-Stage Master Viva Teleprompter]] and visualized on [[3D Globe Mode & PiP Mini-Globe]].

## Connected Nodes
- [[Private TestingTorNetwork]] · [[v3 Onion Services & Rendezvous]] · [[Adaptive Circuit Padding (CIRCPAD)]] · [[3D Globe Mode & PiP Mini-Globe]] · [[14-Stage Master Viva Teleprompter]]
