# ONYX — Phase 13 Performance Profiling & Rust Extension Decision

**Date:** `2026-12-15`  
**Host Profiled:** Ubuntu 26.04.1 LTS (Linux 7.0.0-44-generic), 16 logical CPUs, 14 GiB RAM, Python `3.14.4` (native) / `3.12.16` (Docker), Node.js `v22.22.1`, Vite `8.4.3` (Rolldown).  
**Profiler Script:** `scripts/profile_performance.py` (`cProfile` + `pstats` + high-resolution `time.perf_counter()`).

---

## 1. Benchmark Summary & Budget Compliance

| Workload | Measured Time / Throughput | Interactive Budget Target | Dominant `cProfile` Hotspot | Status |
|---|---|---|---|---|
| **EventBus + SQLite WAL (`300` persisted events + subscriber fan-out)** | `469.8–556.2 events/s`, p50 `1.63–2.02 ms`, p95 `2.93–3.72 ms`, p99 `3.52–4.18 ms` | `p95 < 25 ms` per persisted event | `aiosqlite` WAL commit + Pydantic validation | **PASS (6.7× headroom)** |
| **Research Statistics + 400-bin XCorr + 1000-resample Bootstrap + DTW** | **`287.54 ms`** (recovered lag `7`, Cohen's `d = 9.78`, DTW `0.071`) | `< 1,500 ms` | `statistics.py:_xcorr_curve` (`227.2 ms`, vectorized NumPy) | **PASS (5.2× headroom)** |
| **Website Fingerprinting ML (`120` sessions, combined kFP+CUMUL, RF 100 trees + 3-fold CV + 5-repeat permutation importance)** | **Before:** `4,568.04 ms` → **After Phase 13 batching:** **`807.83 ms`** (**5.65× speedup**) | `< 3,000 ms` | `_forest.py:fit` (`637.7 ms`, compiled Cython/OpenMP) | **PASS (3.7× headroom)** |
| **Real Tor PCAPNG Dissection + PyArrow Parquet Cache (`248` packets, `242,474` bytes)** | **`339.39 ms`** | `< 2,500 ms` | `tshark.py:_run_tshark` external subprocess (`324.21 ms` = **95.5%**; Python/Arrow overhead `15.2 ms`) | **PASS (7.4× headroom)** |
| **18-Section ReportLab PDF Render** | **`40.52 ms`** | `< 2,000 ms` | `reportlab` `doctemplate.build` (`30.5 ms`) | **PASS (49× headroom)** |
| **Frontend Production Build (Vite 8 / Rolldown, 2,796 modules)** | **`1.03 s`** (`index` gzip `133 kB`, `xyflow` gzip `79 kB`, `recharts` gzip `178 kB`, `three` gzip `236 kB`) | `< 10 s` build, `≥ 30 FPS` Globe (200 nodes, instanced meshes verified in P5) | Code-split vendor chunks (`three`, `recharts`, `xyflow`) | **PASS** |

---

## 2. Profiler-Driven Optimization (Fingerprinting Pipeline)

During initial Phase 13 `cProfile` profiling, `run_fingerprinting_pipeline` (`backend/app/research/fingerprinting.py`) took **`4,568.04 ms`** on a 120-session combined kFP+CUMUL benchmark, exceeding the `3,000 ms` interactive budget.

### Root Cause Identified by `cProfile`
- `94.3%` of total runtime (`4,307.4 ms`) was spent in `sklearn.inspection.permutation_importance` invoking `Pipeline.predict()` **275 separate times** (55 features × 5 repeats), generating **28,003** sequential `joblib.Parallel._get_sequential_output` dispatch calls over 100 trees.
- Feature extraction (`extract_session_features`) and model fitting (`RandomForestClassifier.fit`) together accounted for less than `650 ms`.

### Fix Applied
Replaced the sequential per-feature `permutation_importance` loop in `backend/app/research/fingerprinting.py` with a **single batched `clf.predict()` call** over pre-scaled `x_test_scaled`, stacking all `(active_features × 5 repeats)` permuted matrices into one array (skipping mathematically zero-impact zero-variance test columns).

### Verified Impact
- Runtime dropped from **`4,568.04 ms` → `807.83 ms`** (**5.65× faster**).
- `joblib` dispatch calls dropped from **`275` → `10`**.
- All 9 Phase 11 research/leakage/determinism unit & integration tests (`test_phase11_research.py`) continue to pass with identical session-disjoint integrity.

---

## 3. Formal Decision on Rust Extensions (`DEVELOPMENT_ROADMAP.md` Phase 13)

**Verdict:** **`DEFER_RUST_STAY_PYTHON_C_EXTENSIONS`**

**Empirical Justification:**
1. Every compute-intensive and control-plane hot path now completes **3.7× to 49× faster than its interactive budget** in pure Python backed by compiled native extensions (`NumPy`, `SciPy`, `scikit-learn` Cython, `PyArrow` C++, `SQLite` C WAL engine, `ReportLab`, and `TShark`).
2. In Packet Intelligence, **`95.5%`** (`324.2 ms` of `339.4 ms`) of execution time is external `tshark` subprocess I/O; rewriting ONYX's `15.2 ms` Python/PyArrow post-processing in Rust would yield `< 4%` end-to-end gain while introducing a Rust/PyO3 cross-compilation toolchain into both native and multi-stage Docker builds.
3. In live Tor and kernel-emulation runs, wall-clock duration is governed by genuine Tor directory voting/bootstrap intervals and experiment phase timers, never Python control-plane CPU.
4. **Re-evaluation trigger:** Revisit Rust/PyO3 only if future work adds inline live packet parsing at `> 50,000 pkt/s` without TShark or real-time per-packet ML inference inside the capture loop.
