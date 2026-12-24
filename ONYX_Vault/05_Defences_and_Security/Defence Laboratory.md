---
title: "Defence Laboratory"
cluster: "Defences & Security"
tags:
  - onyx/defence
  - onyx/security-lab
---

# Defence Laboratory

![[13_defence_laboratory.png|650]]

Implemented in `backend/app/defenses/` (5 modules, 3,808 LOC) with 10 REST endpoints in [[REST API Reference (185 Endpoints)]].

## Core Capabilities
- **Countermeasure Catalog:** [[Node Isolation & Kernel Shaping (S24-S26)]], [[Adaptive Circuit Padding (CIRCPAD)]], [[Conflux Multipath (Proposal 329)]], [[Equi-X Proof-of-Work & Vanguards (Prop 327)]], and [[RPKI ROV & Counter-RAPTOR]].
- **Config Drift Auditor (`audit.py`):** Continuously checks active `torrc` settings and runtime flags for security regressions.
- **S29 Phased Attack-vs-Defence Comparison:** Runs `baseline → attack → attack+defence → defence-only` across seeded repetitions and hands measurements to [[Research Engine & Statistics]] for Mann-Whitney U, Cliff's $\delta$, and bootstrap 95% CIs.

## Connected Nodes
- [[Attack Laboratory]] · [[Scenarios S24-S30 Defensive Research]] · [[Research Engine & Statistics]] · [[Adaptive Circuit Padding (CIRCPAD)]] · [[Node Isolation & Kernel Shaping (S24-S26)]]
