---
title: "Attack Laboratory"
cluster: "Attacks & Tradecraft"
tags:
  - onyx/attack
  - onyx/security-lab
---

# Attack Laboratory & Adversary Model Engine

![[12_attack_laboratory.png|650]]

Implemented in `backend/app/attacks/` (7 modules, 4,450 LOC) with 14 REST endpoints in [[REST API Reference (185 Endpoints)]].

## Core Architecture
- **Adversary Model Engine (`adversary.py`):** Enforces strict **vantage-point visibility boundaries** (`POST /adversary-profiles/{id}/visibility-check`) so an adversary only sees traffic from relays/links it explicitly owns.
- **Watchdog Safety Caps:** Hard connection/rate ceilings per resource profile; automatically halts any run if host CPU > `90%` for `30 s` or available RAM < `1 GB` (see [[Security Model & 5-Layer Isolation]]).
- **Covered Attack Families:**
  - [[End-to-End Timing Correlation (S16-S17)]]
  - [[Website Fingerprinting (S20)]]
  - [[Sybil & Guard Eclipse (S13-S21)]]
  - [[Rogue Exit & Selective Dropping (S15-S22)]]
  - [[Availability & Intro-Point DoS (S23)]]
  - Agency Tradecraft: [[Subsea Cable Passive Tapping (Upstream)]], [[Active Flow Watermarking]], [[Orbital Jamming & Spoofing]], [[BGP Prefix Hijack & RAPTOR]]

## Connected Nodes
- [[Defence Laboratory]] · [[Scenarios S13-S23 Adversarial Research]] · [[Research Engine & Statistics]] · [[Packet Intelligence & TShark Pipeline]] · [[Security Model & 5-Layer Isolation]]
