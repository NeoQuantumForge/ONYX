# ONYX — Phase 9 Implementation Status & Verification Report

**Status:** Phase 9 (Attack Laboratory — Adversary Model Engine & `VisibilityContext`, Relay Compromise Designation S13–S16, Traffic-Analysis Data Collection S17–S20, Sybil Deployed + Monte Carlo Modelling S21, Kernel Selective Packet Dropping S22 with Fisher Exact / Wilson CI Statistical Tests, Controlled Availability Degradation S23 with Live Resource Watchdog, and Attack Laboratory / Adversary Console UIs) complete and verified on `2026-12-10`.  
**Host Verified:** Ubuntu 26.04.1 LTS (Linux 7.0.0-44-generic), Python `3.14.4` (native) / `3.12.16` (Docker), Node.js `v22.22.1`, Tor `0.4.9.11` (native) / `0.4.9.15` (Docker), `nftables` `1.1.6` (`nft_numgen`), `numpy` `2.5.5`, `scipy` `1.18.1`, Docker Engine `29.1.3`, Docker Compose `v2.40.3`.

---

## 1. Completed & Verified Deliverables

| Deliverable | Implementation | Verification Evidence |
|---|---|---|
| **Adversary Model Engine & `VisibilityContext` Enforcement** | Built `backend/app/attacks/adversary.py` (strict Pydantic v2 `AdversaryProfileModel` validating `metadata_available` declaratively against `data_sources`, 8 built-in profiles matching `ATTACK_LABORATORY.md §2.2`, and code-enforced `VisibilityContext`), Alembic migration `0006_phase9_attacks.py` (`adversary_profiles` & `attacks`), `AdversaryProfileRepository`, and `/api/v1/adversary-profiles` CRUD + `/visibility-check` + `/observations` routes | Built-in 8 profiles seeded automatically on boot; custom profile CRUD verified while built-in deletion/edit returns `403`; out-of-scope captures, event sources, and `step="inference"` ground-truth requests raise HTTP `403 ADVERSARY_VISIBILITY_VIOLATION`, while `step="evaluation"` ground-truth scoring succeeds (`200`) |
| **Relay Compromise Designation (S13–S16) & Direct `CIRC` Event Cross-Check** | Built `backend/app/attacks/compromise.py` and `_start_relay_compromise` in `backend/app/attacks/service.py`: marks designated lab relays `simulated_compromise=true` in `node_runtime`, emits `attack.node_compromise_simulated` (`mode="simulated"`) for immediate red halo + `SIMULATED COMPROMISE` badges in Network Architect & Globe Mode, optionally starts vantage captures, measures real circuit exposure (`guard`, `middle`, `exit`, `any`, `end-to-end`) directly cross-checked against persisted `tor.circuit_*` `CIRC` events, classifies exit plaintext HTTP vs TLS streams, and attaches mandatory Limitations | Unit/integration test verified exact `4/10 (40.0%)` match against `CIRC` events; live Docker `--profile netlab` browser E2E on `lab-min-ns` measured `6/47 (12.8%)` → `7/48 (14.6%)` (`CIRC Event Direct Cross-Check: CONSISTENT`) and cleanly cleared `simulated_compromise=false` on Stop |
| **Kernel Selective Packet Dropping (S22) & Statistical Significance Test** | Extended `onyx-labd` with closed RPCs `fw.selective_drop`, `fw.clear_selective_drop`, and `fw.selective_drop_stats` (`backend/labd/ops/fw.py`, dedicated `sdrop_out`/`sdrop_in` chains at priority `-10` in `table inet onyx` using `nft` `numgen random` + `counter drop` with `tc` fallback and journal tracking); built `backend/app/attacks/stats.py` (`fisher_exact`, two-proportion z-test, Wilson 95% CIs) and baseline-vs-attack evaluation runner | `labd` retains least-privilege `CapEff = 0000000000203000`; RPC fuzz tests reject invalid probability, namespace, byte-range, and extra fields; live Docker `lab-min-ns` S22 (`drop_probability=0.60` on `exit-01`) raised failure rate from `0/8 (0.0%)` → `8/8 (100.0%)` (`Fisher p = 0.000078`, `102` kernel-dropped packets); live UI S22 (`6` trials) yielded `0/6 (0.0%)` → `6/6 (100.0%)` (`Fisher p = 0.001082`, `102` dropped packets) |
| **Controlled Availability Degradation (S23) & Live Resource Watchdog** | Built zero-cap bounded load tool `backend/labd/tools/onyx_loadgen.py` (`connection_exhaustion` / `bandwidth_flood` spawned via `capdrop_exec`), added `/proc/<pid>` RSS & FD telemetry to `labd` `proc.status`, enforced per-profile intensity ceilings (`SECURITY_MODEL.md §7`) in `validate_safety` (`422 SAFETY_VALIDATION_FAILED` + `experiment.refused`), and implemented live `_watchdog_loop` (CPU/RAM ceilings + stricter operator overrides) wired into `POST /system/panic` | Excessive target/intensity requests refused with `422 SAFETY_VALIDATION_FAILED` + `experiment.refused`; live Docker S23 `connection_exhaustion` with low watchdog threshold tripped automatically in `0.41s` (`status="stopped_by_watchdog"`, `watchdog_tripped=true`, `system.resource_limit_breached` emitted); Emergency Stop Panic left `0` namespaces, `0` processes, `0` captures, `0` `ox*` interfaces |
| **Sybil Modelling — Deployed (`REAL`) + Monte Carlo (`SIM`) (S21)** | Built `backend/app/attacks/sybil.py` (`POST /api/v1/models/sybil`, seeded NumPy Generator, strictly `mode="simulated"` enforced by `SIMULATION_MODEL_WRITER`, optional `/16` distinct-subnet toggle) comparing simulated per-circuit `P(guard)`, `P(guard ∧ exit)` and rotation curve against analytic `f_g`, `f_g · f_e`, and `1 - (1 - f_g)^(r·g)` with Wilson 95% CIs, strictly separated from Deployed Sybil (`mode="real"`) | Seeded MC (`seed=42`, `trials=4000`, `f_g=0.20`, `f_e=0.25`) produced `P(guard)=0.2062` (analytic `0.20`), `P(E2E)=0.0500` (analytic `0.05`), and rotation curve all **within 95% CIs**; `/16` distinct-subnet toggle dropped shared-subnet E2E to `0.0000` |
| **Traffic-Analysis Data Collection (S17–S20)** | Extended `backend/labd/tools/onyx_httpd.py` with deterministic synthetic `/site/{id}` & `/site/{id}/asset/{k}` endpoints for S20; built `_start_traffic_collection` in `backend/app/attacks/service.py` executing real vantage-tagged PCAPNG captures + seeded Tor traffic / synthetic site visits, writing SHA-256-hashed dataset manifests (`data/datasets/`) with strict separation between `adversary_visible_captures` and `evaluation_only_ground_truth` | Live Docker S20 collection on namespaced `lab-min-ns` recorded `135` packets across `2/2` synthetic site visits over Tor with `ground_truth_separated=true` and SHA-256 manifest `b3e86f554cc94913...` |
| **Attack Laboratory & Adversary Console UI + OpenAPI Parity** | Built `frontend/src/pages/AttackLaboratoryPage.tsx` (5 tabs: S13–S16, S22, S23, S21 Deployed vs MC chart, S17–S20 collection; live watchdog KPI strip, safety check breakdown, mandatory Limitations) and `frontend/src/pages/AdversaryConsolePage.tsx` (profile browser, custom profile editor, live `VisibilityContext` tester, filtered observations); unlocked both in `navigation.ts` (13 implemented / 4 gated) and regenerated `openapi.generated.ts` | `./scripts/gen_types.sh --check` clean; `scripts/check_no_fake_data.py` (`0` violations); `tsc --noEmit`, `eslint`, Vitest (`30/30`), `vite build`, and live browser E2E (`0` console errors, `0` uncaught page errors) |

---

## 2. Verification Evidence

### 2.1 Automated End-to-End Harness (`scripts/verify_phase9.py`)

Commands:
```bash
backend/.venv/bin/python scripts/verify_phase9.py --keep-up --keep-deployment
```

Observed results:
1. **Guards, Backend Suites & Static Analysis:**
   - `./scripts/gen_types.sh --check` → `OK`
   - `scripts/check_no_fake_data.py` → `0` violations
   - `ruff check app labd` → `All checks passed!`
   - `mypy` (`42` source files across `app/core`, `labd`, `labd_client`, `app/attacks`, `routes/attacks.py`, `repositories/attacks.py`) → `Success: no issues found`
   - `pytest -q` → **`78 passed`** in `30.53s` (including `test_phase9_attacks.py`: declarative profile validation, `VisibilityContext` unit & REST tests, Sybil MC analytic CI + `/16` subnet tests, S22 Fisher exact tests, `labd` `fw.selective_drop` RPC fuzzing, safety refusal, S13 `CIRC` cross-check, and S23 watchdog auto-halt)
2. **Frontend Suites & Production Build:**
   - `npm run typecheck` (`tsc --noEmit`), `npm run lint` (`eslint .`), `npm test` (**`30/30`** Vitest passed, including `attackLaboratory.test.tsx`), and `npm run build` (`vite build`) all succeeded cleanly.
3. **Live Docker Compose `--profile netlab` Acceptance Criteria (All 5 Binding Criteria + S20 + Panic Passed):**
   - **Least-Privilege `labd`:** `backend`, `frontend`, and `labd` all healthy; `CapEff = 0000000000203000`, `privileged_detected = false`.
   - **Criterion 2 (Visibility Enforcement):** `adv_passive_observer` allowed `client-01:client_uplink:pcap_metadata` (`200`), rejected `exit-01:exit_egress:pcap_metadata` (`403 ADVERSARY_VISIBILITY_VIOLATION`), and rejected `request_ground_truth=true, step="inference"` (`403 ADVERSARY_VISIBILITY_VIOLATION`).
   - **Namespaced `lab-min-ns` Deployment:** `11` nodes (`10` Tor daemons + `server-01` across `12` namespaces) bootstrapped `100%` (`99` active circuits).
   - **Criterion 1 (S13 Malicious Guard):** Measured guard fraction matched independent direct count from persisted `tor.circuit_*` `CIRC` events (`consistent_with_circuit_table = True`).
   - **Criterion 3 (S22 Selective Drop):** `drop_probability = 0.60` on `exit-01` produced `0/8 (0.0%)` baseline failures → `8/8 (100.0%)` attack failures (**`Fisher p = 0.000078`**, statistically significant at `α = 0.05`, **`102` kernel nftables dropped packets**).
   - **Criterion 4 (S23 Watchdog):** Live `connection_exhaustion` against `guard-01` with low threshold (`watchdog_cpu_pct=0.0, watchdog_cpu_sustain_s=0.1`) tripped in `0.41s` (`status = "stopped_by_watchdog"`, `watchdog_tripped = True`, `system.resource_limit_breached` emitted).
   - **Criterion 5 (S21 Sybil MC):** `seed=42, trials=4000, f_g=0.20, f_e=0.25` produced `P(guard) = 0.2062` (analytic `0.20`), `P(E2E) = 0.0500` (analytic `0.05`), and final rotation probability all **within 95% CIs**.
   - **S20 Website Fingerprinting Collection:** `135` packets captured at `client_uplink` across `2/2` synthetic site visits with separated ground-truth manifest (`sha256 = b3e86f554cc94913...`).
   - **Emergency Stop Panic:** `clean = True` (`ns=0, procs=0, caps=0, ox=0`).

### 2.2 Live Browser E2E Verification (`http://127.0.0.1:8080`)

Verified interactively in a real browser against live Docker Compose `--profile netlab` (`lab-min-ns`) with **`0` console errors** and **`0` uncaught page errors**:
1. **Adversary Console (`#adversary-console`):** Authenticated via Operator modal (`POST /api/v1/auth/exchange -> 200`); verified all `8` built-in profiles listed; tested visibility enforcement on `adv_passive_observer` against `server-01:server_uplink:pcap_metadata` and confirmed `BLOCKED (ADVERSARY_VISIBILITY_VIOLATION)` (`HTTP 403`).
2. **Attack Laboratory (`#attack-laboratory`):** Verified `NAMESPACED DEPLOYED`, `LIGHTWEIGHT` profile limits (`≤ 500 conns · ≤ 50/s · ≤ 120s`), and live Watchdog CPU/RAM telemetry.
3. **S13 from UI:** Launched S13 (`atk_01a25d51542196e2877b05f0`), verified `12.8%` (`6/47`) → `14.6%` (`7/48`) guard exposure with `CIRC Event Direct Cross-Check: CONSISTENT` and mandatory `Limitations & Caveats`, then stopped cleanly (`status = stopped`).
4. **S22 from UI:** Ran S22 (`drop_probability = 0.60`, `6` trials) on `exit-01`, confirmed `SIGNIFICANT (p < 0.05)` (`0.0% (0/6)` → `100.0% (6/6)`, `Fisher p = 0.001082`, `102` kernel dropped packets).
5. **S21 Monte Carlo from UI:** Ran `seed = 42` (`2000` trials, `f_g = 0.15`, `f_e = 0.15`), confirmed `Per-Circuit Guard P: 14.8% vs analytic 15.0%` (`95% CI [13.3%, 16.4%]`), `Per-Circuit Guard ∧ Exit P: 2.5% vs analytic 2.3%` (`95% CI [1.9%, 3.3%]`), `WITHIN 95% CI` badge, and rendered Recharts comparison chart.

### 2.3 Key Engineering Findings Resolved During Phase 9

1. **SQLite `PRAGMA temp_store=MEMORY` in Read-Only Docker Containers:** Hardened Docker `backend` runs with `read_only: true`, causing SQLite temp B-trees (default `temp_store=FILE` targeting `/var/tmp`) to fail with `OperationalError: database or disk is full`. Enabling `PRAGMA temp_store=MEMORY` in `backend/app/database/engine.py` resolves this globally across all queries.
2. **Deployment-Scoped `CIRC` Event Cross-Check:** Scoping `compute_compromise_impact` to the active deployment's `infra.deployment_started` `seq` window using `ix_events_category_seq(category, seq)` keeps cross-check latency under a few milliseconds even when `/data/onyx.db` accumulates ~1M historical events across prior phases.
3. **Namespaced Tor `SocksPort` Binding:** Inside isolated client namespaces, Tor binds `SocksPort` on the node's namespace IP (`client_plan.address`) rather than `127.0.0.1`; routing S22/S23/S17–S20 probes via `client_plan.address` ensures reliable Tor SOCKS reachability across both loopback and namespaced backends.

---

## 3. What Works vs. Remaining Work

- **Works (Verified):** Complete Phase 9 Attack Laboratory & Adversary Model Engine — 8 built-in + custom adversary profiles, code-enforced `VisibilityContext` (`403 ADVERSARY_VISIBILITY_VIOLATION`), pre-attack safety validation (`experiment.refused`), S13–S16 relay compromise designation with red-halo synchronization & `CIRC` event cross-check, S22 kernel nftables/tc selective packet dropping with Fisher exact & Wilson CI statistical testing, S23 bounded availability scenarios with live CPU/RAM resource watchdog & Emergency Stop integration, S21 deployed (`REAL`) + seeded Monte Carlo (`SIM`) Sybil modelling, S17–S20 vantage-tagged data collection with synthetic `/site/{id}` endpoints and separated ground-truth SHA-256 manifests, and the Attack Laboratory & Adversary Console UI pages.
- **Remaining / Next Phase:** Proceed to **Phase 10 (Defence Laboratory — network/process/authority node isolation, Tor padding options, ONYX cover traffic, kernel shaping, DoS defences, config audit & drift detection, attack-vs-defence comparison templates, and Defence Laboratory UI)**.
