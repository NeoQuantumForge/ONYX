# ONYX — Phase 14 Specification: Geo-Infrastructure, Interactive Subsea Cables, Satellite Links, Censorship Lab & Unified Live Globe Visualizer

**Phase:** 14  
**Status:** Specification Baseline  
**Date:** 2026-12-15  
**Depends On:** Phases 1–13 (Verified & Complete)

---

## 1. Objective & Provenance Discipline

Phase 14 elevates ONYX's 3D Globe Mode, Network Architect, Performance Laboratory, and `onyx-labd` kernel emulation into a unified **Geo-Infrastructure, Orbital/Subsea Transport, National Censorship, and Live Attack/Defence Visualization** platform while strictly preserving ONYX's data provenance contract (`REAL` / `SIM` / `INFERRED`, zero fabricated telemetry, and zero external runtime network dependencies).

| Capability | Mode / Classification | Mechanism |
|---|---|---|
| Offline Natural Earth borders & submarine cable/satellite GeoJSON | **Illustrative / Static Reference** | Bundled locally under `frontend/public/geo/` (`ne_110m_admin_0_countries.geojson`, `submarine_cables.geojson`); zero runtime external calls |
| Distance-derived fiber propagation delay & satellite RTT/handover jitter | **Real kernel emulation** (when namespaced deployed) / **Simulated preview** (when topology-only) | `onyx-labd` `tc netem` on namespace `veth` interfaces; speed-of-light in optical fiber ≈ `200 km/ms` + routing jitter |
| Subsea cable sever / restore & satellite shell toggle | **Real** (when namespaced deployed via `tc netem` 100% loss + failover reroute + Tor `NEWNYM`) / **Simulated** (topology preview) | `GeoInfrastructureService` + `EmulationService` + `TorDeploymentManager` |
| Countrywide National Firewall / DPI & WebTunnel / Satellite bypass | **Real** (when namespaced deployed via `onyx-labd` `nftables` `inet onyx` `dpi_out`/`dpi_in` chains + Phase 13 Lab-CA WebTunnel fronting plan) / **Simulated** (topology preview) | Allow-listed `fw.apply_country_dpi` / `fw.clear_country_dpi` RPCs in `onyx-labd` |
| Conflux Dual-Leg Multipath (Proposal 329) | **Real** (two disjoint controller-directed Tor circuits converging on shared Exit when deployed + recorded measurements) / **Simulated** (topology preview) | `TorDeploymentManager.create_directed_circuit` + `GeoInfrastructureService` |
| Live Attack & Defence Command Dock | **Real** (invokes Phase 9 `AttackService` / Phase 10 `DefenceService` on active deployment) / **Simulated** (topology-only visual preview, explicitly badged) | Unified `/api/v1/geo/command` + EventBus fanout |
| AS & Jurisdiction End-to-End Correlation Risk | **Inferred** (structural path evaluation over assigned country/AS/intelligence-bloc metadata) | Five Eyes / Nine Eyes / Fourteen Eyes / Non-Aligned / Same-AS / Same-Country evaluator |

---

## 2. Deliverable Pillars & Technical Contracts

### 2.1 Offline World Map & Globe Visual Themes (Default: Obsidian Monochrome)
- **Bundled GeoJSON**: `frontend/public/geo/ne_110m_admin_0_countries.geojson` (177 Natural Earth sovereign polygons with `ISO_A2`, `ISO_A2_EH`, `ISO_A3`, `ADMIN`, `NAME`, `CONTINENT`, `SUBREGION`).
- **Dual-Layer Offline Globe Renderer**:
  1. **Procedural Equirectangular Canvas2D Texture (2048×1024)** rasterized offline directly from the bundled GeoJSON polygons, providing crisp filled landmasses, subtle topographic relief & coastal glow, countrywide censorship shading, and Jurisdiction Risk Heatmap coloring.
  2. **3D Vector Country Borders (`THREE.LineSegments`)** projected onto `GLOBE_RADIUS * 1.0025` for razor-sharp hairline country borders at any zoom level.
- **Five Visual Themes** (selectable via Globe Theme Switcher; **default: `obsidian-monochrome`**):
  1. `obsidian-monochrome` *(Default)*: Pitch-black oceans `#080A0D`, matte charcoal landmasses `#14181F`, crisp silver-slate hairline country borders `#5A6577`, subtle topographic relief shading, deep obsidian void `#040608`, and high-contrast glowing circuit arcs (`#38BDF8` / `#22D3EE` / `#E879F9`).
  2. `tactical-cyber-dark`: Deep navy oceans `#071122`, slate landmasses `#13233A`, glowing cyan borders `#22D3EE`, subtle coordinate graticule.
  3. `satellite-topographic`: Deep oceanic bathymetry `#0A2239`, terrain-shaded olive/slate relief landmasses, muted borders `#94A3B8`.
  4. `high-contrast-blueprint`: Deep cobalt blueprint oceans `#081B38`, technical fill `#0D2B59`, bright technical cyan borders `#7DD3FC` + latitude/longitude graticule.
  5. `jurisdiction-risk-heatmap`: Dark oceans `#090C12`, countries shaded by intelligence alliance tier (Five Eyes `#B91C1C`, Nine Eyes `#C2410C`, Fourteen Eyes `#A16207`, Non-Aligned `#047857`; censored country override `#DC2626`).

### 2.2 Dynamic Multi-Country Node Builder & Distance Physics
- **Country & AS Catalog (`backend/app/geo/countries.py`)**: 48+ curated countries with ISO-2/ISO-3 codes, tech-hub coordinates, realistic AS numbers & organizations, intelligence alliance bloc (`five_eyes`, `nine_eyes`, `fourteen_eyes`, `non_aligned`), and primary subsea landing hubs.
- **Distance & Propagation Physics (`backend/app/geo/physics.py`)**:
  - Great-circle distance via Haversine (`R_earth = 6371.0 km`).
  - Subsea-corridor routing distance: shortest active subsea cable waypoint route + coastal access legs (or `1.22×` fiber route-factor fallback for terrestrial corridors).
  - Optical fiber delay: `one_way_ms = corridor_km / 200.0`, `rtt_ms = 2 * one_way_ms` (`~200 km/ms` propagation speed), plus routing/hop jitter `jitter_ms = max(0.8, round(0.04 * rtt_ms, 2))`.
  - Satellite orbital RTT & handover jitter:
    - **LEO** (~550–1,200 km): `25–45 ms` RTT, `4–8 ms` handover jitter.
    - **MEO** (~8,000–20,200 km): `120–150 ms` RTT, `6–10 ms` jitter.
    - **GEO** (~35,786 km): `550–600 ms` RTT, `12–18 ms` jitter.
- **Dynamic Multi-Country Builder API**:
  - `POST /api/v1/geo/topologies/build`: Accepts exact node counts (`clients`, `bridges`, `guards`, `middles`, `exits`, `onion_services`, `authorities`), per-role country lists or explicit node→country assignments, `tor_backend`, and optional `apply_physics`. Creates a valid versioned ONYX topology with realistic coordinates, AS/jurisdiction metadata in `node.config.geo`, and distance-computed link conditions.
  - `PATCH /api/v1/geo/topologies/{topology_id}/nodes/{node_id}/country`: Pins an individual node to a nominated country, updates its globe coordinates & AS/jurisdiction metadata, and recomputes incident link propagation delays.
  - `POST /api/v1/geo/topologies/{topology_id}/apply-physics`: Recomputes all link propagation delays from current geo/cable/satellite state and applies them to active namespaces via `onyx-labd` (`tc netem`).

### 2.3 Interactive Submarine Cables & Landing Stations
- **Bundled GeoJSON**: `frontend/public/geo/submarine_cables.geojson` synchronized with `backend/app/geo/cables.py` (14 major intercontinental cables: MAREA, TAT-14, Grace Hopper, Dunant, SEA-ME-WE 5, SEA-ME-WE 6, PEACE Cable, AAE-1, FASTER, Unity, APG, EllaLink, 2Africa West, Southern Cross).
- **Mid-Simulation Toggle (`POST /api/v1/geo/cables/{cable_id}/toggle`)**:
  - Severing (`status = "severed"`):
    1. Marks cable severed, emits `geo.cable_toggled` with break midpoint coordinates (triggers camera pan on the Globe).
    2. When a namespaced deployment is active, injects `100%` packet loss (`tc netem loss 100%`) on links traversing that cable.
    3. Computes real-time failover: reroutes affected intercontinental links/circuits over an alternate operational subsea cable in the corridor or promotes them to an operational LEO/MEO/GEO satellite bridge, applying updated `tc netem` RTTs and triggering Tor `NEWNYM` circuit rebuilds; emits `geo.circuit_failover`.
  - Restoring (`status = "operational"`): Restores fiber corridor propagation RTTs via `tc netem` and emits `geo.cable_toggled` + `geo.circuit_failover`.

### 2.4 Interactive Satellites (LEO / MEO / GEO) & Orbital Relay Beams
- **Constellation (`backend/app/geo/satellites.py`)**: 13 interactive orbital relays across 3 shells (6 LEO, 4 MEO, 3 GEO) with inclination, altitude, base RTT, handover jitter, longitude phase, and `operational` / `offline` status.
- **Interactive Controls**:
  - `POST /api/v1/geo/satellites/{sat_id}/toggle`: Toggle individual satellite ON/OFF mid-simulation.
  - `POST /api/v1/geo/satellites/shell/{shell}/toggle`: Toggle entire `LEO`, `MEO`, or `GEO` shell ON/OFF mid-simulation.
  - `POST /api/v1/geo/nodes/{node_id}/transport`: Switch a node's transport preference (`auto`, `subsea_fiber`, `leo_satellite`, `meo_satellite`, `geo_satellite`), enforcing orbital RTT + handover jitter or fiber RTT via `labd + tc netem`.
- **3D Rendering**: Orbiting satellite meshes at distinct orbital altitudes (`1.16R`, `1.38R`, `1.66R`), live uplink/downlink beams to satellite-routed/failover ground nodes, inter-satellite optical links (ISLs) between adjacent active LEO satellites, and animated packet particles traversing the orbital path.

### 2.5 Real-Time Data Flow & All-Phase Attack/Defence Globe Visualizer
- **Live Particle Engine**: Instanced packet particles flow along active Tor circuit arcs, active subsea cable paths carrying circuit traffic, and active satellite beams at speeds/densities driven by real `runtimeStore` / `labd` telemetry and active defence states.
- **Unified Live Attack & Defence Command Dock** (embedded in both **Globe Mode** and **Network Architect**):
  - `POST /api/v1/geo/command` & `POST /api/v1/geo/command/clear`: Single-click trigger and clear for:
    - `timing_correlation` (Phase 9 S16/S17) → crimson pulsing Guard↔Exit correlation beam + camera pan
    - `website_fingerprinting` (Phase 9 S20) → burst classifier waves radiating from client uplink + camera pan
    - `guard_sybil_eclipse` (Phase 9 S13/S21) → crimson eclipse rings around target Guard/Sybil relay + camera pan
    - `relay_dos` (Phase 9 S22/S23) → expanding impact shockwave rings on target relay + degraded arc flicker + camera pan
    - `s24_node_isolation` (Phase 10 S24) → containment shield dome around isolated node + live failover arcs + camera pan
    - `s25_cover_traffic` (Phase 10 S25) → flattened constant-rate dummy-traffic pulse stream on client→guard
    - `s26_traffic_shaping` (Phase 10 S26) → paced rhythmic shaping pulses on uplink
    - `tor_padding` (Phase 10 S25-tor-padding) → emerald encryption-envelope aura along active circuit arcs

### 2.6 Countrywide Censorship / National DPI & WebTunnel Bypass
- **`onyx-labd` Allow-Listed RPCs (`backend/labd/ops/fw.py`, `schemas.py`, `server.py`)**:
  - `fw.apply_country_dpi`: Installs strictly scoped `inet onyx` `dpi_out` / `dpi_in` nftables chains inside ONYX-owned namespaces of nodes pinned to the censored country (never touches host tables; fully journaled and removed on `lab.cleanup` / `lab.panic`):
    - `tls_directory_block`: Drops standard Tor ORPort/DirPort TCP traffic (`dport 5000-7999, 9000-9199`) while allowing WebTunnel HTTPS fronting ports (`443, 8443`) when WebTunnel bypass is active.
    - `active_probing_obfs4_block`: Drops standard Tor OR/Dir ports AND obfs4 PT ports (`9200-9399`) unless bypassed via WebTunnel HTTPS or Satellite Bridge.
    - `full_blackout`: Drops all non-loopback `eth0` traffic unless bypassed via an active Satellite Bridge.
  - `fw.clear_country_dpi`: Removes all `dpi:<country_code>` rules cleanly.
- **Backend REST API**:
  - `POST /api/v1/geo/censorship/{country_code}`: Sets firewall mode (`off`, `tls_directory_block`, `active_probing_obfs4_block`, `full_blackout`).
  - `POST /api/v1/geo/censorship/{country_code}/bypass`: Activates `webtunnel` (integrated with Phase 13 `WebTunnelLabManager` Lab-CA TLS 1.3 fronting plan), `satellite_bridge` (routes over overhead operational satellite), or `none`.

### 2.7 Conflux Multipath Visualization (Proposal 329) & Live Arc Inspector
- **Conflux API**:
  - `POST /api/v1/geo/conflux/enable`: Builds/tracks two disjoint Guard→Middle legs (`Leg A` + `Leg B`) converging on a shared Exit node (uses real `create_directed_circuit` on active Tor deployments; records leg + aggregate throughput measurements for Performance Lab).
  - `POST /api/v1/geo/conflux/disable`: Disables Conflux multipath overlay/circuits.
- **3D Rendering**: Dual synchronized offset arcs (`#22D3EE` Leg A, `#E879F9` Leg B) converging on the shared Exit with synchronized dual-leg particle streams.
- **Live Telemetry & Onion-Peel Popover**: Clicking any circuit arc, Conflux leg, submarine cable, or satellite opens an interactive popover displaying per-hop country, AS, jurisdiction bloc, transport medium (Subsea Fiber vs LEO/MEO/GEO Satellite), propagation RTT & jitter, live packet rate, and a hop-by-hop **Onion-Peel Encryption Layer** breakdown.

### 2.8 AS & Jurisdiction Risk Overlay & One-Click Viva Mode
- **Jurisdiction Risk Evaluator**: Automatically flags every circuit / Guard→Exit path:
  - `critical`: Guard & Exit share the **same Country** or **same AS**.
  - `high`: Guard & Exit share the **same Intelligence Bloc** (Five Eyes / Nine Eyes / Fourteen Eyes).
  - `moderate`: Guard & Exit traverse a shared subsea corridor chokepoint.
  - `low`: Disjoint Country, AS, and cross-bloc / Non-Aligned diversity.
- **One-Click Deterministic Viva Showcase Bar**: Integrated in Globe Mode with 6 deterministic steps (Multi-Country Build + Physics → Subsea Cable Cut & Failover → Satellite Shell Toggle → Live Correlation Attack & Jurisdiction Alert → S24 Isolation + S25 Cover Traffic Defence → National DPI Censorship + WebTunnel Bypass & Conflux Multipath), with Play/Pause, Next/Prev Step, and Clean Reset.

---

## 3. Event Types Added (`backend/app/core/event_types.py`)

| Event Type | Category | Purpose |
|---|---|---|
| `geo.physics_applied` | `emulation` | Fiber/orbital distance physics applied to topology/namespaces |
| `geo.cable_toggled` | `emulation` | Submarine cable switched `operational` ↔ `severed` |
| `geo.satellite_toggled` | `emulation` | Satellite or orbital shell switched `operational` ↔ `offline` |
| `geo.circuit_failover` | `tor` | Active circuits/links rerouted across alternate cable or satellite |
| `geo.censorship_updated` | `emulation` | Country National Firewall / DPI mode or WebTunnel/Satellite bypass changed |
| `geo.conflux_updated` | `tor` | Proposal 329 dual-leg Conflux enabled/disabled with throughput metrics |
| `geo.command_visual` | `attack` / `defence` | Unified Globe Command Dock attack/defence trigger or clear |

---

## 4. Verification & Acceptance Criteria

1. **Offline Assets & Zero External Requests**: `ne_110m_admin_0_countries.geojson` and `submarine_cables.geojson` load exclusively from local `/geo/*`; zero external requests.
2. **Obsidian Monochrome Default & 5 Themes**: Globe defaults to `obsidian-monochrome` (`#080A0D` oceans, `#14181F` landmasses, `#5A6577` borders) and switches cleanly across all 5 themes.
3. **Dynamic Multi-Country Builder & Fiber Physics**: Creating a multi-country topology produces exact requested node counts, pins countries/AS/blocs, computes realistic `~200 km/ms` RTTs + jitter, and enforces them via `labd + tc netem` when deployed.
4. **Interactive Subsea Cables & Failover**: Toggling a cable OFF injects 100% loss via `labd` when deployed, emits `geo.cable_toggled` + `geo.circuit_failover`, pans camera, and reroutes over alternate cable or active satellite.
5. **Interactive Satellites (LEO/MEO/GEO)**: Toggling individual satellites or shells updates orbital beams, enforces orbital RTT + handover jitter (`25–45 ms`, `120–150 ms`, `550–600 ms`), and executes instant failover.
6. **Live Command Dock & Visualizers**: Every Phase 9/10 attack & defence triggers cleanly from Globe Mode and Network Architect with camera pan, distinct 3D VFX, and honest provenance.
7. **Countrywide Censorship & WebTunnel Bypass**: Per-country DPI enforces `nftables` rules in `onyx-labd` (verified in unit + live tests), shades the country on the globe, blocks standard Tor arcs, and pierces the firewall via WebTunnel Lab-CA HTTPS fronting or Satellite Bridge.
8. **Conflux Multipath, Arc Inspector & Jurisdiction Risk**: Conflux dual-leg paths render as synchronized dual arcs with Performance Lab throughput metrics; Arc/Cable/Satellite Inspector shows Onion-Peel layers & hop telemetry; Guard/Exit same-country/AS/bloc risk warnings fire automatically.
9. **One-Click Viva Mode & Full Quality Gates**: Viva Showcase Bar executes all 6 steps deterministically; `pytest`, `ruff`, `mypy`, `tsc`, `eslint`, `check_no_fake_data.py`, `gen_types.sh --check`, `vitest`, `vite build`, and live Docker `--profile netlab` verification all pass with zero errors.
