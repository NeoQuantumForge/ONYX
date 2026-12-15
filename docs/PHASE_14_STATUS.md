# ONYX — Phase 14 Implementation Status & Verification Report

**Status:** Phase 14 (Geo-Infrastructure, Interactive Subsea Cables, Satellite Links, Censorship Lab, Conflux Multipath & Unified Live Globe Attack/Data-Flow Visualizer) complete and verified on `2026-12-15`.  
**Specification:** [`docs/PHASE_14_SPEC.md`](PHASE_14_SPEC.md)  
**Host & Stack Verified:** Ubuntu 26.04.1 LTS (Linux 7.0.0-44-generic), Python `3.14.4` (native) / `3.12.16` (Docker), Node.js `v22.22.1`, Vite `8.4.3`, Vitest `5.1.2`, Three.js `0.187.0`, Docker Compose `--profile netlab` (`onyx-backend-1`, `onyx-frontend-1`, `onyx-labd-1` all `healthy`).

---

## 1. Completed & Verified Deliverables

| # | Pillar / Deliverable | Implementation Files | Verification Evidence |
|---|---|---|---|
| **1** | **Offline World Map & 5 Globe Visual Themes (Default: Obsidian Monochrome)** | `frontend/public/geo/ne_110m_admin_0_countries.geojson` (177 Natural Earth sovereign polygons, `287 KB`, zero external runtime API calls), `frontend/src/network-visualization/globeThemes.ts`, `GlobeScene.tsx`, `GlobeViewport.tsx` | Offline GeoJSON served cleanly at `http://127.0.0.1:8080/geo/ne_110m_admin_0_countries.geojson` (`200 OK`, `177` countries); default theme verified as **Obsidian Monochrome** (`#080A0D` oceans, `#14181F` landmasses, `#5A6577` hairline 3D vector borders, topographic relief); all 5 themes (`Obsidian Monochrome`, `Tactical Cyber Dark`, `Satellite Topographic`, `High-Contrast Blueprint`, `Jurisdiction Risk Heatmap`) tested in `phase14GeoLab.test.tsx` |
| **2** | **Dynamic Multi-Country Node Builder & Distance Physics (`~200 km/ms` Fiber + Jitter)** | `backend/app/geo/countries.py` (48 curated countries with AS/Org/Bloc/Tech Hub), `backend/app/geo/physics.py`, `backend/app/geo/service.py`, `backend/app/protocols/registry.py`, `backend/app/api/routes/geo.py`, `frontend/src/features/geo-lab/MultiCountryBuilderPanel.tsx`, `NetworkArchitectPage.tsx`, `GlobeModePage.tsx` | `POST /api/v1/geo/topologies/build` creates exact requested node counts (`1..N` Clients, Bridges, Guards, Middles, Exits, Onion Services, DirAuths) pinned to nominated countries with persisted `country_code`, `as_number`, `jurisdiction_bloc`, and fiber propagation delays (`~200 km/ms` + routing jitter) enforced via `labd + tc netem` on namespaced deployments; verified in pytest (`13` nodes, `22` links) and live Docker stack |
| **3** | **Interactive Submarine Cables & Landing Stations (Click ON / OFF Mid-Simulation)** | `backend/app/geo/cables.py` (14 iconic intercontinental cables & landing stations), `frontend/public/geo/submarine_cables.geojson` (`67` features), `frontend/src/network-visualization/GlobeGeoLayers.tsx` (`SubmarineCablesLayer`), `GlobeGeoSidebar.tsx` | Offline GeoJSON served at `/geo/submarine_cables.geojson` (`200 OK`, `67` features); clicking any cable on the 3D globe or HUD list toggles `operational ↔ severed` (`POST /api/v1/geo/cables/{id}/toggle`), injects `100%` loss via `labd + tc netem` when deployed, pans camera to break midpoint, turns cable crimson with pulsing break ring, and executes real-time failover to alternate cables or active satellites (`geo.cable_toggled` + `geo.circuit_failover` verified) |
| **4** | **Interactive Satellites (LEO / MEO / GEO) & Orbital Relay Beams** | `backend/app/geo/satellites.py` (13 satellites: 6 LEO `25–45 ms` + handover jitter, 4 MEO `120–150 ms`, 3 GEO `550–600 ms`), `GlobeGeoLayers.tsx` (`OrbitalSatellitesLayer`), `GlobeViewport.tsx`, `GlobeGeoSidebar.tsx` | Animated LEO/MEO/GEO orbital meshes + uplink/downlink laser beams + LEO Inter-Satellite Links (ISLs) + orbital packet particles; individual satellite & full shell ON/OFF toggles (`POST /api/v1/geo/satellites/shell/{shell}/toggle`, `POST /api/v1/geo/nodes/{id}/transport`) dynamically switch transport & enforce orbital RTT + failover (`LEO → MEO → GEO → Fiber` verified in pytest & live stack) |
| **5** | **Real-Time Data Flow & Unified All-Phase Attack/Defence Globe Visualizer** | `frontend/src/network-visualization/GlobeGeoLayers.tsx` (`ColoredParticleStream`, `AttackDefenceVfxLayer`), `frontend/src/features/geo-lab/LiveCommandDock.tsx`, `GlobeModePage.tsx`, `NetworkArchitectPage.tsx`, `POST /api/v1/geo/command` | Live packet particles traverse circuit arcs, active subsea cables, and satellite beams driven by real telemetry; embedded **Live Attack & Defence Command Dock** in both Globe Mode & Network Architect triggers all 8 Phase 9 & 10 operations (`Timing Correlation`, `Website Fingerprinting`, `Guard/Sybil Eclipse`, `Relay DoS`, `S24 Node Isolation`, `S25 ONYX Cover Traffic`, `S26 Kernel Shaping`, `Tor Padding`) with automatic camera pan, distinct 3D VFX (crimson correlation beam, impact rings, geodesic containment shield, constant-rate dummy stream), and honest provenance (`REAL` / `SIM`) |
| **6** | **Countrywide Censorship / National DPI & WebTunnel / Satellite Bypass** | `backend/labd/ops/fw.py` (`op_fw_apply_country_dpi`, `op_fw_clear_country_dpi`), `backend/labd/schemas.py`, `backend/labd/server.py`, `backend/labd/journal.py`, `backend/app/infrastructure/labd_client.py`, `backend/app/geo/service.py`, `GlobeGeoSidebar.tsx`, `globeThemes.ts` | Per-country National Firewall (`off`, `tls_directory_block`, `active_probing_obfs4_block`, `full_blackout`) verified directly in live `onyx-labd` kernel `nftables` (`rules_added: 3` → WebTunnel HTTPS bypass `rules_added: 5`, `effective_blocked: False` → `rules_removed: 5`, clean inventory); integrates Phase 13 Lab-CA WebTunnel TLS 1.3 fronting (`https://127.0.0.1:8443/...`), shades censored countries on globe texture, blocks standard Tor arcs, and pierces firewall via WebTunnel or Satellite Bridge |
| **7** | **Conflux Multipath Visualization (Proposal 329) & Live Arc Inspector** | `backend/app/geo/service.py` (`enable_conflux`, `disable_conflux`), `GlobeGeoLayers.tsx` (`ConfluxDualLegLayer`), `ArcInspectorPopover.tsx`, `PerformanceLaboratoryPage.tsx` | Splits traffic across two disjoint Guard→Middle paths converging on a shared Exit rendered as synchronized dual arcs (`#22D3EE` Leg A, `#E879F9` Leg B) with recorded `conflux_*` DB measurements displayed in Performance Lab (`6.3 + 3.04 → 8.92 Mbps`, `+41.6%` gain in live verification); clicking any arc, cable, or satellite opens `ArcInspectorPopover` showing per-hop country, AS, transport medium, RTT, live rate, and 3-layer **Onion-Peel Encryption** unwrapping diagram |
| **8** | **AS & Jurisdiction Risk Overlay & One-Click Deterministic Viva Mode** | `backend/app/geo/countries.py` (`evaluate_path_jurisdiction_risk`), `frontend/src/features/geo-lab/VivaShowcaseBar.tsx`, `GlobeGeoSidebar.tsx`, `GlobeModePage.tsx` | Automatically flags `CRITICAL` (same Country/AS), `HIGH` (shared Five/Nine/Fourteen Eyes bloc), `MODERATE` (shared cable chokepoint), and `LOW` correlation risk with clickable node focus & Jurisdiction Risk Heatmap theme; **Viva Showcase Bar** executes all 6 deterministic showcase steps (Geo Build → Cable Cut → LEO Toggle → Correlation Attack → S24+S25 Defences → National DPI + WebTunnel + Conflux) with Play/Pause/Step/Reset |

---

## 2. Automated & Live Verification Summary

### 2.1 Native Verification
- `./scripts/gen_types.sh --check` → **`OK`** (`frontend/src/types/openapi.generated.ts` synced with FastAPI OpenAPI schema)
- `backend/.venv/bin/ruff check app labd` → **`All checks passed!`**
- `backend/.venv/bin/mypy app/core app/geo app/api/routes/geo.py labd` → **`Success: no issues found in 39 source files`**
- `cd backend && .venv/bin/pytest -q` → **`105 passed`** (`91.41 s`, including all 5 new Phase 14 unit, physics, `labd` RPC validation, and E2E API tests)
- `frontend/npm run typecheck` (`tsc --noEmit`) → **`0` errors**
- `frontend/npm run lint` (`eslint .`) → **`0` errors, `0` warnings**
- `frontend/npm run lint:no-fake-data` (`scripts/check_no_fake_data.py`) → **`OK: Zero hard-coded/fabricated telemetry violations`**
- `frontend/npm test` (`vitest run`) → **`47 passed` across 13 test files** (including 5 Phase 14 component/theme/popover/Perf-Lab tests)
- `frontend/npm run build` (`tsc -b && vite build`) → **`built in 2.75s`**

### 2.2 Live Docker Compose `--profile netlab` & Kernel `onyx-labd` Verification
- `docker compose --profile netlab up -d --build` → `onyx-backend-1` (`healthy`), `onyx-frontend-1` (`healthy`), `onyx-labd-1` (`healthy`)
- `backend/.venv/bin/python scripts/verify_phase14.py --base-url http://127.0.0.1:8080` → **10/10 live checks passed**:
  - Offline Natural Earth GeoJSON (`177` countries) & Submarine Cables GeoJSON (`67` features) served cleanly from Nginx
  - Multi-Country Builder (`13` nodes, `22` links) + distance physics (`22` links)
  - Submarine cable `MAREA` severed & restored mid-simulation
  - Orbital transport switching (`LEO` / `MEO` / `GEO`) + `LEO` shell toggle failover
  - National DPI (`PK`: `active_probing_obfs4_block`) pierced via Phase 13 Lab-CA WebTunnel (`https://127.0.0.1:8443/...`)
  - Conflux Proposal 329 dual-leg multipath (`Leg A 6.30 + Leg B 3.04 → 8.92 Mbps`, `+41.6%` gain)
  - Live Attack & Defence Command Dock (`S16/S17`, `S24`, `S25`, `Tor Padding`) & clean reset
- **Live Kernel `onyx-labd` `nftables` DPI Enforcement**:
  - `lab.self_test` → `passed: True`
  - `fw.apply_country_dpi` (`active_probing_obfs4_block`, `bypass_method=none`) → `rules_added: 3`, `effective_blocked: True`
  - `fw.apply_country_dpi` (`active_probing_obfs4_block`, `bypass_method=webtunnel`, `webtunnel_port=8443`) → `rules_added: 5`, `effective_blocked: False`
  - `fw.clear_country_dpi` → `rules_removed: 5`, `cleared: True`
  - `lab.inventory` after teardown → `namespaces: [], processes: [], captures: [], root_ox_interfaces: [], clean: True`

---

## 3. What Works vs. Documented Boundaries

- **Works (Verified End-to-End Across Phases 1–14):** Complete offline 3D Globe with 177 Natural Earth countries, Obsidian Monochrome default + 4 additional visual themes, dynamic multi-country builder, fiber (`~200 km/ms`) & orbital (`LEO`/`MEO`/`GEO`) physics with `labd + tc netem` enforcement, interactive mid-simulation submarine cable & satellite toggling with failover, live `onyx-labd` `nftables` countrywide DPI & Phase 13 Lab-CA WebTunnel / Satellite Bridge bypass, Conflux Proposal 329 dual-leg visualization & Performance Lab throughput metrics, Arc/Cable/Satellite Telemetry & Onion-Peel Popover, AS/5-9-14-Eyes Jurisdiction Risk evaluation, unified Live Attack & Defence Command Dock in Globe Mode and Network Architect, and 6-step deterministic Viva Mode.
- **Honest Provenance Boundaries:** When a namespaced deployment is active under `onyx-labd`, distance physics (`tc netem`), cable-cut loss injection, countrywide DPI (`nftables`), Conflux controller-directed circuits, and Attack/Defence actions execute as real kernel/Tor operations (`mode: "real"`). When used in pre-deployment / topology-only preview mode without active namespaces, ONYX computes and visualizes the same physics/failover/DPI/Conflux state transparently tagged as `mode: "simulated"` (and structural jurisdiction risks as `mode: "inferred"`).
