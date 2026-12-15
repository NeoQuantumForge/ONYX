# ONYX — Phase 16 Implementation Status & Verification Report

**Status:** Phase 16 (Tor v3 Onion Service Equi-X Proof-of-Work DoS Defense & Intro-Point Flood Visualizer) complete and verified on `2026-12-16`.  
**Host & Stack Verified:** Ubuntu 26.04.1 LTS (Linux 7.0.0-44-generic), Python `3.14.4` (native) / `3.12.16` (Docker), Tor `0.4.9.11` (host, `pow: yes`) / Tor `0.4.9.15` (Docker, `pow: yes`), Node.js `v22.22.1`, Vite `8.4.3`, Vitest `5.1.2`, Three.js `0.187.0`, Docker Compose `--profile netlab` (`onyx-backend-1`, `onyx-frontend-1`, `onyx-labd-1` all `healthy`).

---

## 1. Completed & Verified Deliverables

| # | Pillar / Deliverable | Implementation Files | Verification Evidence |
|---|---|---|---|
| **1** | **Tor v3 Equi-X PoW (Proposal 327) & Intro-DoS (Proposal 305) Engine + Live `torrc` / `RELOAD` Enforcement** | `backend/app/geo/onion_pow.py` (`OnionPowConfig`, `OnionPowState`, `compute_onion_pow_telemetry`, `rewrite_torrc_with_onion_pow`, `verify_torrc_with_tor`, `verify_onion_pow_directives_standalone`), `backend/app/infrastructure/tor/torrc.py`, `backend/app/defenses/service.py` (`_activate_dos_defense`), `backend/app/geo/service.py` (`set_onion_intro_flood`, `set_onion_pow_defense`, `_refresh_onion_pow_state`), `backend/app/api/routes/geo.py` (`POST /api/v1/geo/onion-pow/flood`, `POST /api/v1/geo/onion-pow/defense`), `backend/app/core/event_types.py` (`geo.onion_flood_updated`, `geo.onion_pow_updated`) | Detects genuine Tor Equi-X PoW compilation (`tor --list-modules` → `pow: yes` on both host Tor `0.4.9.11` and Docker Tor `0.4.9.15`). Renders, idempotently rewrites, and validates `HiddenServicePoWDefensesEnabled 1`, `HiddenServicePoWQueueRate`, `HiddenServicePoWQueueBurst`, `HiddenServiceEnableIntroDoSDefense`, `HiddenServiceEnableIntroDoSRatePerSec`, and `HiddenServiceEnableIntroDoSBurstPerSec` via real `tor --verify-config` (`Configuration was valid`) and issues `SIGNAL RELOAD` to live deployed `ONION_SERVICE` Tor daemons. Models Tor Proposal 327 AIMD dynamic `suggested_effort` scaling, effort-sorted priority-queue throttling, and Proposal 305 introduction-point token-bucket rate limiting across 20-tick telemetry series. |
| **2** | **One-Click Controls Across Globe Command Dock, Mini-Globe HUD & Attack/Defence Labs** | `frontend/src/features/geo-lab/OnionPowControls.tsx`, `frontend/src/features/geo-lab/LiveCommandDock.tsx`, `frontend/src/features/geo-lab/MiniGlobeOverlay.tsx` (`MiniGlobeOverlay` & `SplitGlobePane`), `frontend/src/pages/AttackLaboratoryPage.tsx`, `frontend/src/pages/DefenceLaboratoryPage.tsx`, `frontend/src/stores/geoStore.ts`, `frontend/src/services/api.ts`, `frontend/src/types/api.ts` | Adds one-click **"Launch Onion Intro-Point Flood"**, **"Toggle Equi-X PoW Defense"** (`HiddenServicePoWDefensesEnabled 1`), and **`HiddenServiceEnableIntroDoSDefense`** buttons alongside live **`HiddenServicePoWQueueRate`**, **`HiddenServicePoWQueueBurst`**, **`IntroDoSRatePerSec`**, **`IntroDoSBurstPerSec`**, and flood-rate controls in the Globe Command Dock, PiP Mini-Globe HUD, 50/50 Split-View HUD, Attack Laboratory, and Defence Laboratory. Displays live `tor pow: yes`, `tor --verify-config: VALID`, Equi-X effort, flood throttled %, legitimate client survival %, and survival latency readouts. |
| **3** | **3D Globe & PiP Mini-Globe Live Flood vs. Legitimate Pulse VFX + Dynamic Telemetry Plots** | `frontend/src/network-visualization/GlobeGeoLayers.tsx` (`OnionPowVfxLayer`, `EquiXPowShieldDome`), `frontend/src/network-visualization/GlobeScene.tsx`, `frontend/src/network-visualization/GlobeViewport.tsx`, `frontend/src/pages/GlobeModePage.tsx`, `frontend/src/features/geo-lab/OnionPowTelemetryCharts.tsx`, `frontend/src/features/geo-lab/GlobeGeoSidebar.tsx` | Renders live crimson flood particle swarms from global botnet origins into the `.onion` service's 3 Introduction Point relays vs. emerald/cyan legitimate client pulses on **both** the main 3D Globe and the PiP Mini-Globe / Split-View. Engaging Equi-X PoW surrounds the `.onion` node with a rotating cryptographic shield dome whose angular speed scales with `suggested_effort`, clips/damps incoming red flood arcs at the priority-queue perimeter, and restores bright emerald legitimate pulses; enabling `HiddenServiceEnableIntroDoSDefense` rings the 3 Introduction Point relays in amber. Plots dynamic **Equi-X Puzzle Effort Scaling**, **Priority-Queue Throttling**, and **Legitimate Client Survival Latency & Rate** via live backend-driven Recharts panels alongside the active `torrc` directives readout. |

---

## 2. Automated & Live Verification Summary

### 2.1 Native Verification
- `./scripts/gen_types.sh --check` → **`OK`** (`frontend/src/types/openapi.generated.ts` synced with FastAPI OpenAPI schema)
- `cd backend && .venv/bin/ruff check app labd` → **`All checks passed!`**
- `cd backend && .venv/bin/mypy app/core app/geo app/api/routes/geo.py labd` → **`Success: no issues found in 42 source files`**
- `cd backend && .venv/bin/pytest -q` → **`111 passed`** (`56.72 s`, including 3 new Phase 16 unit, `tor --verify-config`, and E2E API lifecycle tests in `app/tests/test_phase16_onion_pow.py`)
- `frontend/npm run typecheck` (`tsc --noEmit`) → **`0` errors**
- `frontend/npm run lint` (`eslint .`) → **`0` errors, `0` warnings**
- `frontend/npm run lint:no-fake-data` (`scripts/check_no_fake_data.py`) → **`OK: Zero hard-coded/fabricated telemetry violations`**
- `frontend/npm test` (`vitest run`) → **`53 passed` across 15 test files** (including 3 new Phase 16 Dock, PiP Mini-Globe HUD, Attack Lab, Defence Lab, and telemetry chart tests in `src/test/phase16OnionPow.test.tsx`)
- `frontend/npm run build` (`tsc -b && vite build`) → **`built in 1.07s`**

### 2.2 Live Docker Compose `--profile netlab` Verification
- `docker compose --profile netlab up -d --build --wait` → `onyx-backend-1` (`healthy`), `onyx-frontend-1` (`healthy`), `onyx-labd-1` (`healthy`)
- `backend/.venv/bin/python scripts/verify_phase16.py --base-url http://127.0.0.1:8080` → **6/6 live checks passed**:
  - Multi-country topology (`13` nodes) built with `.onion` service (`onion-01`), `3` Introduction Point relays, and `pow_supported=True` (`tor --list-modules` → `pow: yes`)
  - Unprotected Onion Intro-Point Flood (`1600 cells/s`) collapsed legitimate client survival to **`5.42%`** with survival latency spiking to **`12000.0 ms`**
  - Enabling Equi-X PoW Defense (`HiddenServicePoWDefensesEnabled 1`, `HiddenServicePoWQueueRate 250`, `HiddenServicePoWQueueBurst 2500`) passed real `tor --verify-config` (`VALID`), scaled Equi-X effort to **`2761`**, throttled **`97.53%`** of flood cells, restored legitimate client survival to **`100.0%`**, and cut survival latency from **`12000.0 ms` → `498.7 ms`**
  - Layering Proposal 305 `HiddenServiceEnableIntroDoSDefense 1` (`Rate=350/s`, `Burst=1200`) validated via `tor --verify-config` (`VALID`), shed peak flood load before reaching the onion service (`effort: 1647`, `survival: 65.02%`, `latency: 688.9 ms`), illustrating the real Proposal 305 blind rate-limiting vs. Proposal 327 priority-queue trade-off
  - Clean `/api/v1/geo/reset` verified (`flood_active: false`, `pow_enabled: false`, `intro_dos_enabled: false`, `status: "idle"`)
- Regression checks against live stack:
  - `scripts/verify_phase15.py` → **6/6 passed**
  - `scripts/verify_phase14.py` → **10/10 passed**

---

## 3. What Works vs. Documented Boundaries

- **Works (Verified End-to-End Across Phases 1–16):** Real Tor Equi-X PoW capability detection (`pow: yes`), live `tor --verify-config` validation and `torrc` + `SIGNAL RELOAD` management of `HiddenServicePoWDefensesEnabled 1`, `HiddenServicePoWQueueRate`, `HiddenServicePoWQueueBurst`, `HiddenServiceEnableIntroDoSDefense`, `HiddenServiceEnableIntroDoSRatePerSec`, and `HiddenServiceEnableIntroDoSBurstPerSec`, one-click Onion Intro-Point Flood & Equi-X PoW Defense controls across Globe Command Dock, PiP Mini-Globe HUD, Split-View HUD, Attack Laboratory, and Defence Laboratory, live 3D red flood swarms vs. emerald/cyan legitimate client pulses + Equi-X cryptographic shield dome on both the main 3D globe and PiP Mini-Globe, and real-time backend-driven Recharts plots of Equi-X effort scaling, priority-queue throttling, and legitimate client survival latency.
- **Honest Provenance Boundaries:** When a live Tor deployment with an `ONION_SERVICE` node is running, ONYX rewrites its real `torrc`, validates it with `tor --verify-config`, and issues `SIGNAL RELOAD` over Tor's ControlSocket (`mode: "real"`). In topology-preview mode without a running Tor deployment, ONYX still validates the generated `HiddenService*` directives with genuine `tor --verify-config` while tagging execution `mode: "simulated"`. Dynamic 20-step Equi-X AIMD effort-scaling, priority-queue throttling, and survival-latency curves are computed by ONYX's Proposal 327/305 queueing engine and explicitly tagged `telemetry_mode: "simulated"`. All flood scenarios remain strictly confined to private RFC 1918 lab topologies and never target public Tor `.onion` services.
