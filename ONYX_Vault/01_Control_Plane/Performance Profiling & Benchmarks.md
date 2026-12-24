---
title: "Performance Profiling & Benchmarks"
cluster: "Control Plane"
tags:
  - onyx/backend
  - onyx/performance
---

# Phase 13 Performance Profiling & Rust Deferral Decision

Profiled with `scripts/profile_performance.py` (`cProfile` + `pstats` + `time.perf_counter()`).

| Workload | Measured | Budget | Headroom |
|---|---|---|---|
| [[EventBus & WebSocket Replay Hub]] (300 WAL events) | `469.8–556.2 ev/s` (`p95 2.9–3.7 ms`) | `p95 < 25 ms` | **6.7×** |
| [[Research Engine & Statistics]] (400-bin XCorr + Bootstrap + DTW) | **`287.54 ms`** | `< 1,500 ms` | **5.2×** |
| [[Website Fingerprinting (S20)]] (120 sessions, kFP+CUMUL RF + CV + perm) | **`807.83 ms`** *(down from `4,568 ms` — **5.65× speedup**)* | `< 3,000 ms` | **3.7×** |
| [[Packet Intelligence & TShark Pipeline]] (248 pkts + Parquet) | **`339.39 ms`** (`95.5%` external `tshark`) | `< 2,500 ms` | **7.4×** |
| [[18-Section Research Reports & Jupyter Bundle]] (ReportLab PDF) | **`40.52 ms`** | `< 2,000 ms` | **49×** |
| [[Frontend Command Center (18 Modules)]] (Vite 8 Rolldown build) | **`1.03 s`** | `< 10 s` | **PASS** |

> [!success] Optimization & Rust Decision
> Batching `clf.predict()` across permuted test matrices in `fingerprinting.py` cut `joblib` dispatches from `275 → 10` (**5.65× speedup**). Because every hot path beats its interactive budget by **3.7×–49×**, ONYX formally recorded **`DEFER_RUST_STAY_PYTHON_C_EXTENSIONS`**.

## Connected Nodes
- [[Architecture Overview]] · [[FastAPI Control Plane]] · [[Website Fingerprinting (S20)]] · [[Packet Intelligence & TShark Pipeline]] · [[Phase 1-18 Engineering Roadmap]]
