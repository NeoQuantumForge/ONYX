# ONYX — Phase 15 Implementation Status & Verification Report

**Status:** Phase 15 (BGP Route Hijacking, RPKI/Counter-RAPTOR Defenses & Persistent Picture-in-Picture Mini-Globe Overlay) complete and verified on `2026-12-16`.  
**Host & Stack Verified:** Ubuntu 26.04.1 LTS (Linux 7.0.0-44-generic), Python `3.14.4` (native) / `3.12.16` (Docker), Node.js `v22.22.1`, Vite `8.4.3`, Vitest `5.1.2`, Three.js `0.187.0`, Docker Compose `--profile netlab` (`onyx-backend-1`, `onyx-frontend-1`, `onyx-labd-1` all `healthy`).

---

## 1. Completed & Verified Deliverables

| # | Pillar / Deliverable | Implementation Files | Verification Evidence |
|---|---|---|---|
| **1** | **Persistent PiP Mini-Globe & 50/50 Split-Screen Mode Across All Modules** | `frontend/src/stores/uiStore.ts`, `frontend/src/features/geo-lab/MiniGlobeOverlay.tsx` (`MiniGlobeOverlay`, `SplitGlobePane`), `frontend/src/components/AppShell.tsx`, `frontend/src/App.tsx`, `frontend/src/network-visualization/GlobeViewport.tsx` (`compactHud`) | Mounted globally inside `AppShell` so live 3D globe animations (circuit arcs, packet particles, subsea cable cuts, satellite relays, national DPI shields, Conflux dual-leg, live attack/defense VFX, BGP hijacks, and RPKI shields) stay visible across Attack Lab, Defence Lab, Network Architect, Packet Intelligence, Traffic Research, Performance Lab, Adversary Console, and Experiment Builder. Top bar provides **`Mini-Globe: ON / OFF`**, **`Split-View`** (50/50 side-by-side globe + active module), and **`Full Globe`** (`#globe-mode`) shortcut. Floating PiP supports pointer drag, corner docking (`bottom-right`, `bottom-left`, `top-right`), and compact/expanded sizing. Zero duplicate rendering cost verified in `phase15BgpAndMiniGlobe.test.tsx`: PiP and Split-View canvases automatically unmount when toggled OFF, mutually excluded between PiP and Split-View, and paused whenever `#globe-mode` is active. |
| **2** | **BGP Prefix Hijacking & Asymmetric Routing (RAPTOR) Visualizer + `labd` Kernel Routing** | `backend/labd/ops/route.py` (`op_route_apply_bgp_hijack`, `op_route_clear_bgp_hijack`, `op_route_list_bgp_hijack`), `backend/labd/schemas.py`, `backend/labd/server.py`, `backend/labd/journal.py`, `backend/app/infrastructure/labd_client.py`, `backend/app/geo/bgp.py`, `backend/app/geo/service.py`, `backend/app/api/routes/geo.py`, `frontend/src/features/geo-lab/BgpRaptorControls.tsx`, `LiveCommandDock.tsx`, `AdversaryConsolePage.tsx`, `GlobeGeoLayers.tsx` (`BgpRaptorRpkiLayer`), `GlobeScene.tsx` | One-click **"Trigger BGP Prefix Hijack"** and **"Asymmetric AS Path (RAPTOR)"** toggle wired into Globe Command Dock, Mini-Globe HUD (PiP & Split-View), and Adversary Console with rogue AS selector and Guard/Exit target selector. Enforces real Linux kernel policy routing (`table 166`, `ip rule pref 1660`, `fwmark 0x166`, static more-specific `/25` route, and `nftables` `inet onyx` forward + asymmetric TCP ACK return packet-marking rules) strictly scoped within `lab_cidr` (`10.66.0.0/16`) inside `onyx-*` namespaces. Visibly bends affected circuit arcs & crimson particles through the hijacking country's coordinates, renders dashed amber reverse TCP ACK return arcs when RAPTOR is active, injects a `CRITICAL` BGP/RAPTOR risk into `jurisdiction_risks`, and fires the live **End-to-End Correlation Risk** alert & `geo.correlation_risk_alert` event. |
| **3** | **RPKI / Route Origin Validation (ROV) & Counter-RAPTOR Guard Defense** | `backend/app/geo/bgp.py` (`RoaEntry`, `build_roa_table`, `evaluate_roa_validation`, `compute_counter_raptor_guard_weights`), `backend/app/geo/service.py` (`set_rpki_counter_raptor`), `backend/app/api/routes/geo.py` (`POST /api/v1/geo/rpki/toggle`), `GlobeGeoLayers.tsx` (`RpkiShieldDome`), `GlobeGeoSidebar.tsx`, `BgpRaptorControls.tsx`, `AdversaryConsolePage.tsx` | One-click **"Enable RPKI / ROV + Counter-RAPTOR"** defense toggle builds per-relay ROA tables (`origin_as`, `prefix`, `max_length`) and computes multi-factor Counter-RAPTOR AS-hijack resilience weights for all Guard relays. Enabling defense during an active hijack clears `labd` hijack routes, logs RFC 6811 `invalid_origin_and_length` ROA rejection, executes **automated ONYX circuit evacuation** onto the highest-resilience alternate Guard relay (creating real controller-directed Tor circuits when deployed), and animates emerald evacuated arcs & RPKI shield domes on both the main globe and Mini-Globe. Subsequent hijack attempts while RPKI/ROV is ON are deflected in real time (`status: "deflected"`). |

---

## 2. Automated & Live Verification Summary

### 2.1 Native Verification
- `./scripts/gen_types.sh --check` → **`OK`** (`frontend/src/types/openapi.generated.ts` synced with FastAPI OpenAPI schema)
- `backend/.venv/bin/ruff check app labd` → **`All checks passed!`**
- `backend/.venv/bin/mypy app/core app/geo app/api/routes/geo.py labd` → **`Success: no issues found in 41 source files`**
- `cd backend && .venv/bin/pytest -q` → **`108 passed`** (`95.55 s`, including 3 new Phase 15 unit, `labd` RPC validation, and E2E API tests in `app/tests/test_phase15_bgp_rpki.py`)
- `frontend/npm run typecheck` (`tsc --noEmit`) → **`0` errors**
- `frontend/npm run lint` (`eslint .`) → **`0` errors, `0` warnings**
- `frontend/npm run lint:no-fake-data` (`scripts/check_no_fake_data.py`) → **`OK: Zero hard-coded/fabricated telemetry violations`**
- `frontend/npm test` (`vitest run`) → **`50 passed` across 14 test files** (including 3 new Phase 15 PiP/Split-View/BGP/RAPTOR/RPKI/Adversary-Console tests in `src/test/phase15BgpAndMiniGlobe.test.tsx`)
- `frontend/npm run build` (`tsc -b && vite build`) → **`built in 1.86s`**

### 2.2 Live Docker Compose `--profile netlab` & Kernel `onyx-labd` Verification
- `docker compose --profile netlab up -d --build --wait` → `onyx-backend-1` (`healthy`), `onyx-frontend-1` (`healthy`), `onyx-labd-1` (`healthy`)
- `backend/.venv/bin/python scripts/verify_phase15.py --base-url http://127.0.0.1:8080` → **6/6 live checks passed**:
  - Multi-country topology (`13` nodes) built with `9` ROA entries and `2` Counter-RAPTOR Guard weights exposed in `/api/v1/geo/state`
  - BGP Prefix Hijack + Asymmetric RAPTOR (`AS12389` → `10.66.1.0/25`, `+1.8 ms` detour) activated with `critical` Correlation Risk alert
  - RPKI / ROV + Counter-RAPTOR automated ONYX circuit evacuation (`guard-02` → `guard-01`, `AS3303`, resilience `90.6/100`)
  - Live RPKI ROV deflection of subsequent rogue announcement (`AS4134` → `10.66.1.0/25`, `invalid_origin_and_length`, expected `AS2497 /24`)
  - Clean geo/BGP/RPKI reset verified
- `backend/.venv/bin/python scripts/verify_phase14.py --base-url http://127.0.0.1:8080` → **10/10 live Phase 14 regression checks passed**
- **Live Kernel `onyx-labd` BGP Policy Routing & RAPTOR Enforcement**:
  - `lab.self_test` → `passed: True`
  - `route.apply_bgp_hijack` (`10.66.240.0/25`, `AS12389`, `asymmetric_raptor=True`) → `applied: True`, `routing_table: 166`, `policy_rule_pref: 1660`, `fwmark: "0x166"`, `nft_rules_added: 2`, kernel route verified in table `166`
  - `route.list_bgp_hijack` → read back live static route `10.66.240.0/25 dev eth0`
  - `route.clear_bgp_hijack` → `nft_rules_removed: 2`, `routes_removed: 2`, `cleared: True`
  - `lab.inventory` after cleanup → `namespaces: [], processes: [], captures: [], root_ox_interfaces: [], journal_active_count: 0, clean: True`

---

## 3. What Works vs. Documented Boundaries

- **Works (Verified End-to-End Across Phases 1–15):** Persistent draggable/dockable PiP Mini-Globe Overlay & 50/50 Split-Screen Mode across all ONYX modules with automatic pause/unmount when OFF or on `#globe-mode`, one-click BGP Prefix Hijacking & Asymmetric RAPTOR TCP ACK return-path interception across Globe Command Dock, Mini-Globe HUD, and Adversary Console, real kernel `onyx-labd` policy routing (`ip rule`/`ip route table 166`/`nftables` forward & TCP ACK markers) strictly confined to `lab_cidr`, live 3D bent detour arcs + asymmetric return arcs + End-to-End Correlation Risk alerts, and one-click RPKI/ROV + Counter-RAPTOR Guard Defense with ROA validation, Guard resilience weighting, live hijack deflection, and automated ONYX circuit evacuation.
- **Honest Provenance Boundaries:** When a namespaced deployment is active under `onyx-labd`, BGP hijack prefix routes (`route.apply_bgp_hijack` / `route.clear_bgp_hijack`) and Counter-RAPTOR evacuated controller-directed Tor circuits execute as genuine Linux kernel / Tor operations (`mode: "real"`). In topology-preview mode without active namespaces, ONYX computes and visualizes identical BGP detour physics, ROA validation, Counter-RAPTOR weights, and evacuation paths honestly labelled `mode: "simulated"` (with correlation risk evaluations tagged `mode: "inferred"`). All routing operations remain strictly confined to RFC 1918 lab namespaces and never touch host routing tables or external BGP peers.
