---
title: "Experiment Engine & S01–S30 Catalogue"
cluster: "Packet & Research"
tags:
  - onyx/experiments
  - onyx/catalogue
---

# Experiment Management System & S01–S30 Catalogue

Sole cross-subsystem orchestrator (`backend/app/experiments/`, 8 modules, 4,106 LOC, 27 REST endpoints).

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Validated
    Validated --> Preflight
    Preflight --> Refused : fails 7-gate isolation check
    Preflight --> Deploying
    Deploying --> Running : baseline → attack → defence
    Running --> Stopping
    Stopping --> CleaningUp
    CleaningUp --> Completed
```

## Four Scenario Families (30 YAML Templates)
1. [[Scenarios S01-S05 Normal Operation]] — Private bootstrap, circuits, rotation, fairness, onion availability
2. [[Scenarios S06-S12 Network Conditions]] — Latency, jitter, bandwidth `tbf`, packet loss, partitions, relay kill, recovery
3. [[Scenarios S13-S23 Adversarial Research]] — Malicious relays, correlation, packet-size/timing, WF, Sybil, dropping, DoS
4. [[Scenarios S24-S30 Defensive Research]] — Isolation, padding, shaping, bridges, anomaly detection, S29 comparison, recovery

Every run enforces [[Security Model & 5-Layer Isolation]] preflight, deterministic seed `424242`, timeline playback, and export via [[18-Section Research Reports & Jupyter Bundle]].

## Connected Nodes
- [[Architecture Overview]] · [[Database Schema (25 Tables)]] · [[Security Model & 5-Layer Isolation]] · [[18-Section Research Reports & Jupyter Bundle]] · [[Frontend Command Center (18 Modules)]]
