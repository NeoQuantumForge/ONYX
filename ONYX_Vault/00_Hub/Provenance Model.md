---
title: "Provenance Model & Scientific Honesty"
cluster: "Hub"
tags:
  - onyx/hub
  - onyx/research
---

# Three-Tier Provenance Model & Honest Caveats

Every node, event, measurement, PCAPNG comment, chart, and report section carries an enforced provenance tag implemented in `backend/app/core/provenance.py`.

| Mode | Writer Guard | Source |
|---|---|---|
| **`REAL`** | `REAL_INFRA_WRITER` | [[Private TestingTorNetwork]] Stem events, [[Linux Namespaces & tc netem Emulation]], `onyx_probe`, [[Packet Intelligence & TShark Pipeline]] |
| **`SIMULATED`** | `SIMULATION_MODEL_WRITER` | [[Subsea Fiber Physics & Cable Failover]], [[LEO MEO GEO Satellite Constellations]], [[National DPI Censorship & Bypass]], [[Tunnel Observatory & Protocol Lab UI]] |
| **`INFERRED`** | `ANALYTICS_WRITER` | [[Research Engine & Statistics]], [[End-to-End Timing Correlation (S16-S17)]], [[Website Fingerprinting (S20)]], [[18-Section Research Reports & Jupyter Bundle]] |

Attempting to write `REAL` data from a `SIMULATED`-scoped module raises `ProvenanceViolationError`. CI enforces zero fake data via `scripts/check_no_fake_data.py` (see [[Deployment Docker Native & CI-CD]]).

> [!warning] Transparent Engineering Caveats
> - **Hybrid Baseline Suite:** Runs real loopback UDP/TCP probes but adds modeled offsets (`RTT +18 ms`, `Tor TTFB +265 ms`) when full namespaced emulation is off.
> - **Showcase Telemetry:** Writes preset scenario profiles (`source = showcase:<scenario>`) for deterministic [[14-Stage Master Viva Teleprompter]] runs.
> - **Satellite RTTs:** Use fixed per-orbital-node catalogue ranges rather than live slant-range ephemeris geometry.
> - **External Validity:** Small private relay sets (`TestingTorNetwork 1`) describe lab behavior under stated assumptions — never the global public Tor network.

## Connected Nodes
- [[00 - ONYX Knowledge Graph Hub]] · [[Architecture Overview]] · [[Research Engine & Statistics]] · [[18-Section Research Reports & Jupyter Bundle]]
