---
title: "v3 Onion Services & Rendezvous"
cluster: "Kernel & Tor"
tags:
  - onyx/tor
  - onyx/onion
---

# Tor v3 Onion Services & End-to-End Rendezvous

Tor v3 `.onion` services provide self-authenticating, end-to-end encrypted reachability without ever traversing an Exit relay.

## Cryptographic Properties
- The 56-character v3 `.onion` address directly encodes the service's **Ed25519 public identity key** + checksum + version byte.
- Traffic stays entirely inside Tor via an **Introduction Point → Rendezvous Point** 6-hop circuit, making SSL-stripping or exit DNS forgery impossible (mitigating [[Rogue Exit & Selective Dropping (S15-S22)]]).
- Tested in [[Scenarios S01-S05 Normal Operation]] (`S05`), attacked in [[Availability & Intro-Point DoS (S23)]], and defended in real Tor config via [[Equi-X Proof-of-Work & Vanguards (Prop 327)]].

## Connected Nodes
- [[Private TestingTorNetwork]] · [[3-Layer Onion Cryptography X-Ray]] · [[Equi-X Proof-of-Work & Vanguards (Prop 327)]] · [[Availability & Intro-Point DoS (S23)]] · [[Rogue Exit & Selective Dropping (S15-S22)]] · [[14-Stage Master Viva Teleprompter]]
