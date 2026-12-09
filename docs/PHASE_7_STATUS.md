# ONYX — Phase 7 Implementation Status & Verification Report

**Status:** Phase 7 (Network Simulation — `onyx-labd` Privileged Daemon, `tc`/`netem`/`tbf`/`htb` Emulation, `nftables` Partitions, Failure Injection, Active Probes & Traffic Generators, Measurement Persistence, Preflight Checks 1–7, Namespaced Tor Backend, and Performance Laboratory UI) complete and verified on `2026-12-10`.  
**Host Verified:** Ubuntu 26.04.1 LTS (Linux 7.0.0-44-generic), Python `3.14.4` (native) / `3.12.16` (Docker), Node.js `v22.22.1`, Tor `0.4.9.11` (native) / `0.4.9.15` (Docker), `obfs4proxy` `0.0.14`, `iproute2`/`tc`, `nftables`, `ethtool`, Docker Engine `29.1.3`, Docker Compose `v2.40.3`.

---

## 1. Completed & Verified Deliverables

| Deliverable | Implementation | Verification Evidence |
|---|---|---|
| **Least-Privilege `onyx-labd` Daemon & Closed RPC Surface** | Built `backend/labd/` (`__init__.py` v0.2.0 `onyx-labd-rpc-v1`, strict `extra="forbid"` Pydantic v2 `schemas.py`, append-only crash-recovery `journal.py`, capability/SHA-256 allow-list `capabilities.py`, AF_UNIX `SO_PEERCRED` `server.py`, `healthcheck.py`, and modular `ops/{common,ns,link,tc,fw,proc,lab}.py` covering `lab.*`, `ns.*`, `link.*`, `tc.*`, `fw.*`, `proc.*`). Zero-capability child execution via `backend/labd/tools/capdrop_exec.py` (`prctl(PR_CAPBSET_DROP)` + `PR_SET_NO_NEW_PRIVS`) | Docker `--profile netlab` verified `CapEff = 0000000000203000` (`NET_ADMIN`, `NET_RAW`, `SYS_ADMIN` only — no `CAP_DAC_OVERRIDE`, `CAP_SETUID`, `CAP_FOWNER`, `privileged: false`, `network_mode: none`, `read_only: true`); `lab.self_test` passes all 6 checks; fuzz tests (`test_phase7_simulation.py`) verify malformed/out-of-range/unknown RPCs are strictly rejected |
| **Dedicated POSIX Shared Runtime (`onyx-lab`) for Cross-Container `CAP_DAC_OVERRIDE`-Free Sharing** | Solved the Phase 2 §3.2 `CAP_DAC_OVERRIDE` constraint without adding capabilities: dedicated POSIX volume `onyx-lab:/run/onyx-lab` (`chmod 2770`, `1000:1000`), `user: "0:${ONYX_GID:-1000}"` on `labd`, Tor `ControlSocket`/`CookieAuthFile`/`PidFile` inside `labd`-owned `0750` `DataDirectory` (`DataDirectoryGroupReadable 1`, `ControlSocketsGroupWritable 1`, `CookieAuthFileGroupReadable 1`, `HiddenServiceDirGroupReadable 1`), and closed RPC `proc.read_tor_artifact` for `0700` `obfs4_bridgeline` / `.onion` hostname | `/run/onyx` remains strictly `0700` (`onyx:onyx`); `backend` reads Tor control sockets and cookies across containers cleanly while `labd` retains `CapEff = 0000000000203000` |
| **Deterministic Namespaced Tor Backend & Preflight Checks 1–7** | Implemented `backend/app/infrastructure/namespaces/planner.py` (deterministic `onyx-<tag>-<slot>` namespaces, `oxbr<tag>` bridge, `≤ 15`-char veth names, per-node IPv4), `backend/app/experiments/preflight.py` (Preflight Checks 1–6 pre-deploy + Check #7 live non-lab containment probe), `lab-min-ns` / `lab-small-ns` presets, and full `_deploy_namespaced_locked` lifecycle in `backend/app/infrastructure/tor/manager.py` | Preflight Checks 1–6 pass; Check #7 containment verified (`all 3 non-lab probe(s) failed`); `lab-small (namespaced)` (15 Tor daemons + `server-01` across 17 namespaces) bootstraps 100% in `26.9s` (`175` circuits observed); Exit HTTP probe succeeds (`HTTP 200`, `2.859 ms`); `lab-min-ns` v3 `.onion` probe succeeds (`HTTP 200`, `13.275 ms`) |
| **Kernel `tc` Emulation, `nftables` Partitions & Node Failure Injection** | Implemented `backend/app/network/emulation.py` & `backend/app/api/routes/emulation.py`: symmetric `netem`/`tbf`/`htb` condition splitting (`delay/2`, `1 - sqrt(1 - p)` loss, `tbf` rate, jitter, reorder, duplicate, corrupt, pairwise `prio`+`u32` filters) with `tc -j qdisc show` kernel read-back; `table bridge onyx` L2 partitions with `emulation.partition_applied`/`healed` events; `link_down`/`stop_process`/`sigkill` failure injection and `recovery_ms` measurement | All 3 shaping tolerances passed on live kernel (`+100.79 ms` delay delta, `4.95%` loss over 2,000 UDP probes, `1.759 Mbit/s` under `2 Mbit/s` TBF), clearing restored baseline (`2.27 ms` vs `0.11 ms`), partition blocked and heal restored traffic with both events emitted, node recovery measured at `9.5 ms` |
| **Active Probes, Deterministic Traffic Generators & Measurement Persistence** | Built `backend/labd/tools/{onyx_httpd,onyx_probe,onyx_trafficgen}.py`, `backend/app/traffic/service.py`, `backend/app/api/routes/traffic.py`, Alembic migration `0004_phase7_measurements.py`, `MeasurementRecord` ORM & `ProvenanceWriter`-enforcing `MeasurementRepository` (`tcp_rtt`, `udp_seq` RFC 3550 jitter/loss/dup/reorder, `http_download`, `tor_ttfb`, `containment`, UDP-over-Tor `422` guard, seeded `continuous`/`bursty`/`poisson` generators, live WebSocket metric streaming) | Verified `12` persisted SQLite measurement rows, `16` live namespace interface counters (`labd.iface:counters`), UDP-over-Tor rejection (`422`), and Panic teardown removing `0` `onyx-*` namespaces, `0` `ox*` interfaces, and `0` lab PIDs |
| **Performance Laboratory UI (Zero Fake Data) & OpenAPI Parity** | Built `frontend/src/pages/PerformanceLaboratoryPage.tsx`, upgraded `LiveTimeSeriesChart.tsx` with condition-change vertical `<ReferenceLine>` markers, added generic `seriesByMetric` ingestion in `metricsStore.ts`, unlocked `performance-laboratory` in `navigation.ts` (10 implemented / 7 gated), added `Run labd Self-Test` to `SettingsPage.tsx` and namespaced preset/isolation badge support to `TorInfrastructurePage.tsx`, regenerated `openapi.generated.ts` | `./scripts/gen_types.sh --check` clean; `scripts/check_no_fake_data.py` (`0` violations); `tsc --noEmit`, `eslint`, Vitest (`26/26`), `vite build`, and live browser E2E (`0` console errors, `0` uncaught page errors) |

---

## 2. Verification Evidence

### 2.1 Automated End-to-End Harness (`scripts/verify_phase7.py`)

Command:
```bash
backend/.venv/bin/python scripts/verify_phase7.py --keep-up
```

Observed results:
1. **Guards, Backend Suites & Static Analysis:**
   - `./scripts/gen_types.sh --check` → `OK`
   - `scripts/check_no_fake_data.py` → `0` violations
   - `ruff check app labd` → `All checks passed!`
   - `mypy` (`36` source files across `app/core`, `labd`, `labd_client`, `namespaces`, `preflight`, `emulation`, `traffic`) → `Success: no issues found`
   - `pytest -q` → **`65 passed`** in `32.29s` (including Criterion 7 `labd` RPC fuzz tests and live real-Tor loopback E2E)
2. **Frontend Suites & Production Build:**
   - `npm run typecheck` (`tsc --noEmit`), `npm run lint` (`eslint .`), `npm test` (**`26/26`** Vitest passed, including `performance.test.tsx`), and `npm run build` (`vite build`) all succeeded cleanly.
3. **Live Docker Compose `--profile netlab` Acceptance Criteria (All 7 Binding Criteria Passed):**
   - **Least-Privilege & Self-Test:** `backend`, `frontend`, and `labd` all healthy; `CapEff = 0000000000203000`, `privileged_detected = false`, `network = loopback_only`; `POST /api/v1/system/labd/self-test` passed all 6 checks (`namespace_create`, `bridge_and_veth`, `tc_netem_apply_readback`, `tc_clear`, `nftables_lockdown`, `cleanup`).
   - **Preflight Checks 1–6 & Criterion 5 (Check #7 Containment):** All 6 pre-deploy checks passed for `lab-small (namespaced)`; post-deploy containment verified from `onyx-347f5e-n00`: `all 3 non-lab probe(s) failed as required`.
   - **Criterion 4 (Namespaced `lab-small`):** 15 Tor daemons + `server-01` across 17 Linux namespaces reached consensus and **100%** bootstrap in **`26.9s`** with **`175` circuits** observed; namespaced Tor Exit HTTP probe returned **HTTP 200** in **`2.859 ms`**.
   - **Baseline (`exit-01 <-> server-01`):** `RTT = 0.11 ms`, `Goodput = 6,173.10 Mbit/s`.
   - **Criterion 1a (`+100 ms` delay):** Measured RTT = **`100.89 ms`** (delta **`+100.79 ms`**, within `100 ± 10 ms`), confirmed by `tc -j qdisc show` read-back.
   - **Criterion 1b (`5%` loss / `2,000` UDP probes):** `sent = 2000`, `recv = 1901`, measured loss = **`4.95%`** (within `5 ± 1.5%`).
   - **Criterion 1c (`2 Mbit/s` `tbf`):** Measured goodput = **`1.759 Mbit/s`** (`≤ 2.1 Mbit/s`).
   - **Criterion 2 (Clear conditions):** Restored RTT = **`2.27 ms`** (baseline `0.11 ms`, within tolerance).
   - **Criterion 3 (Partition & Heal):** `nftables` bridge partition blocked `exit-01 <-> server-01` TCP probes; deleting partition immediately restored connectivity; both `emulation.partition_applied` and `emulation.partition_healed` events verified in `/api/v1/events`.
   - **Node Failure & Recovery:** `POST /api/v1/emulation/nodes/{id}/fail` (`link_down`) + `/recover` restored `server-01` in **`9.5 ms`**.
   - **Measurements & Counters:** `12` persisted measurements in SQLite and `16` live namespace interface counter rows returned.
   - **Criterion 6 (Emergency Stop Panic):** `POST /api/v1/system/panic` removed all lab resources: **`0` `onyx-*` namespaces**, **`0` `ox*` interfaces**, **`0` lab PIDs**.

### 2.2 Live Browser E2E Verification (`http://127.0.0.1:8080`)

Verified interactively in a real browser against Docker Compose `--profile netlab` with **`0` console errors** and **`0` uncaught page errors**:
1. **Auth & Settings (`#settings`):** Authenticated via operator token modal (`cookie-session`); verified `onyx-labd` socket **`REACHABLE`** (`/run/onyx-lab/labd.sock`); clicked **Run labd Self-Test** and confirmed **`SELF-TEST PASSED`** across all 6 checks.
2. **Tor Infrastructure (`#tor-infrastructure`):** Created and deployed `lab-min (Namespaced)` (`10` Tor daemons + `server-01`, `10.66.16.0/24`), reached consensus in **`18.49s`** and **100%** bootstrap across all 10 daemons.
3. **Performance Laboratory (`#performance-laboratory`):** Verified `LABD ONLINE`, `NAMESPACED EMULATION`, `Namespaces: 12 · Processes: 11`, all 7 Preflight Checks (`#1`–`#7`) **`PASS`**, zero fabricated defaults (`—` before probes). Ran baseline `tcp_rtt` (`exit-01 -> server-01`, `10/10` succeeded, mean **`5.737 ms`**, median **`0.347 ms`**), applied `+100 ms` symmetric `tc` delay (live `tc -j` read-back `delay: 0.05` on both ends), re-ran `tcp_rtt` (mean **`105.925 ms`**, `+100.188 ms`; median **`100.853 ms`**, `+100.506 ms`), verified live charts and all 11 namespace interface counter rows, cleared conditions (`0 shaped link(s)`), and triggered **Emergency Stop** (`Namespaces: 0 · Processes: 0`).

### 2.3 Key Engineering Findings Resolved During Phase 7

1. **`CAP_DAC_OVERRIDE` / `CAP_FOWNER` / `CAP_SETUID` Drop in Docker `labd`:** Running `labd` as `user: "0:1000"` with a dedicated `2770` POSIX volume (`onyx-lab:/run/onyx-lab`), placing namespaced Tor `ControlSocket`, explicit `CookieAuthFile`, and `PidFile` inside `labd`-owned `0750` `DataDirectory` (with `DataDirectoryGroupReadable 1`, `ControlSocketsGroupWritable 1`, `CookieAuthFileGroupReadable 1`), keeping namespaced logs on the POSIX volume, and exposing `obfs4_bridgeline` / `.onion` hostname via closed RPC `proc.read_tor_artifact` completely preserves `CapEff = 0000000000203000` and `/run/onyx` `0700` without adding any extra capability.
2. **L2 Bridge Partitions in `nftables`:** Traffic bridged across `oxbr<tag>` inside `onyx-<tag>-core` bypasses `table inet ... hook forward` unless `br_netfilter` is loaded; implementing partitions in `table bridge onyx` `chain forward` blocks and heals inter-namespace L2 frames deterministically across Linux kernels.
3. **Tor `0.4.9.x` Private-CIDR Exit Stream Attachment:** Tor `0.4.9.x` `connection_ap_can_use_exit()` compares `0 == tor_addr_parse(...)` (whereas `tor_addr_parse` returns `AF_INET`), rejecting strictly lab-scoped `/24` or `/32` exits unless attached via controller `ATTACHSTREAM`. Enabling per-controller-connection `__LeaveStreamsUnattached=1` on lab `TOR_CLIENT` controllers and attaching lab-CIDR/loopback IPv4 `USER` streams to live 3-hop built exit circuits (while passing `.onion` streams to `ATTACHSTREAM <sid> 0` for native rendezvous) preserves strict lab-only `ExitPolicy` rules (`ExitPolicyRejectPrivate 0`, `ExitPolicyRejectLocalInterfaces 0`, `accept <server_ip>/32:<port>`, `accept <lab_cidr>:*`, `reject *:*`) and yields deterministic 2–15 ms 3-hop exit probes on both loopback and namespaced backends.

---

## 3. What Works vs. Remaining Work

- **Works (Verified):** Complete Phase 7 Network Simulation stack — least-privilege `onyx-labd` daemon with closed JSON-RPC v1 and crash-recovery journal, PID-anchored Linux network namespaces, `nftables` egress lockdown & L2 bridge partitions, symmetric `tc` `netem`/`tbf`/`htb` emulation with `tc -j` read-back, node failure/recovery injection, zero-capability active probes & deterministic traffic generators, SQLite measurement persistence with provenance enforcement, Preflight Checks 1–7, full Namespaced Tor backend (`lab-min-ns` and `lab-small-ns` with `obfs4` and v3 `.onion`), Emergency Stop panic teardown, and the live Performance Laboratory UI.
- **Remaining / Next Phase:** Proceed to **Phase 8 (Packet Intelligence — `labd` `cap.*` capture engine, ring buffers & PCAPNG metadata, TShark summaries/flows/packet table, Parquet cache, import/export, and Packet Intelligence UI)**.
