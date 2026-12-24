---
title: "18-Section Research Reports & Jupyter Bundle"
cluster: "Packet & Research"
tags:
  - onyx/reports
  - onyx/reproducibility
---

# 18-Section Reproducible Reports & Research Bundle Export

![[06_reports_18_sections.png|650]]

Implemented in `backend/app/reporting/` (PDF via ReportLab + Matplotlib in `40.52 ms`, JSON validated against `REPORT_JSON_SCHEMA`, 23-column CSV validator) and `backend/app/geo/research_bundle.py`.

## Provenance-Grouped 18 Sections
- **`METADATA` (1–3, 11, 17):** Title, Experiment ID & Reproducibility, Objective, Methodology, Validity & Limitations.
- **`REAL` (4–7, 10, 12–14):** Topology, Infrastructure Snapshot, Tor Config & Deviations, Network Conditions, Defence Config, Timeline Excerpt, Packet Analysis & PCAP Hashes, Performance Measurements.
- **`SIMULATED` (8–9):** Adversary Model & Attack Scenario Execution.
- **`INFERRED` (15–16, 18):** Statistical Results (CIs, Effect Sizes, $n$), Matplotlib Figures, Conclusions.

## One-Click Research Bundle `.zip` (Phase 17)
Exports all **6 per-namespace `.pcapng` captures**, pre-tuned Wireshark filters, raw telemetry JSON, SHA-256 manifest, and a runnable Jupyter notebook (`reproduce_onyxs_results.ipynb`) — Stage 14 of [[14-Stage Master Viva Teleprompter]].

## Connected Nodes
- [[Provenance Model]] · [[Research Engine & Statistics]] · [[Packet Intelligence & TShark Pipeline]] · [[Experiment Engine & S01-S30 Catalogue]] · [[Performance Profiling & Benchmarks]]
