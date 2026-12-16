# ONYX — Development Roadmap

## 1. Environment findings (inspected 2026-12-08)

| Item | Finding | Impact |
|---|---|---|
| OS / kernel | Ubuntu 26.04.1 LTS, Linux 7.0, cgroup v2 | Full namespace/tc/nftables support expected |
| Hardware | 16 logical CPUs, 14 GiB RAM (≈ 10 GiB available), 62 GB free on data volume | Research profile (≈ 30 Tor processes) feasible; captures need quotas |
| Project filesystem | `ntfs3` at `/mnt/Data` | Runtime state must live on ext4 (`~/.local/state/onyx/runtime`) — ADR-010 |
| Python | 3.14.4 (system), pip 25.1 | Verify wheels for numpy/scipy/pandas/sklearn/pydantic-core and Stem compatibility in Phase 1 |
| Node.js / npm | 22.22.1 | OK |
| Installed | `tcpdump` 4.99.6, `ip`/`tc` 6.19.0, `nftables` 1.1.6, `ethtool` 6.19, `tor` 0.4.9.11, `tshark` 4.6.4, `obfs4proxy` 0.0.14, `docker.io` 29.1.3, Compose v2.40.3 | Host prerequisites for Phases 1–8 verified without sudo |
| Optional / future | `webtunnel` 0.0.3, `snowflake-client` 2.10.1 | Stretch pluggable transports |
| Not packaged | Chutney | Git checkout pinned at `e5a16a9f08643a9d63f1cf557f7f7d3a685b3a66` + ONYX native `TestingTorNetwork` generator (Phase 6) |
| User namespaces | `kernel.apparmor_restrict_unprivileged_userns = 1` | Rootless lab mode unavailable by default; labd uses explicit capabilities |
| Git | Repository initialized and Phase 1 committed | Active |

## 2. Features requiring genuine infrastructure vs simulation

| Genuine infrastructure | Simulation / model (labelled) | Inferred (analysis) |
|---|---|---|
| Tor networks, circuits, streams, onion services, bridges, obfs4 | Large-scale Sybil probability; guard-rotation exposure models | Traffic correlation scores and matches |
| Namespaces, links, netem/tbf conditions, partitions, failures | `simulated` topology nodes; illustrative geography | Fingerprinting classifications |
| Packet capture and TShark analysis | Intro/rend points as standalone teaching nodes | Cell-count estimates; client↔service rendezvous joining |
| Traffic generation, probes, resource monitoring | Snowflake (until a local deployment is verified) | Anomaly detections; downgrade indicators |
| Defences: Tor options, isolation, shaping, ONYX cover traffic | — | Effect sizes / conclusions |

## 3. Phases

Phase order follows the specification with one adjustment: labd (privileged daemon) is introduced in **Phase 7**, so
Phase 6 delivers the **Loopback** Tor backend and Phase 7 completes the **Namespaced** Tor backend.

```mermaid
flowchart LR
  P1["1 Foundation"] --> P2["2 Dual deployment"] --> P3["3 Frontend foundation"] --> P4["4 Architect"] --> P5["5 Globe"]
  P4 --> P6["6 Tor (loopback)"] --> P7["7 Simulation + labd + namespaced Tor"] --> P8["8 Packet Intelligence"]
  P8 --> P9["9 Attack Lab"] --> P10["10 Defence Lab"]
  P8 --> P11["11 Research Engine"]
  P9 --> P11
  P10 --> P12["12 Experiment Mgmt & Reports"] --> P13["13 Refinement"]
  P11 --> P12
```

Each phase follows: objective → files → implementation → tests → fixes → verification → docs update → "works / incomplete" report.
Acceptance criteria below are binding; a phase is not complete until they pass on the development machine (and in Docker
where marked 🐳 once Docker is installed).

### Phase 1 — Project foundation
- **Deliverables**: git repo, `backend/` FastAPI app factory, settings (`pydantic-settings`), structlog logging, SQLAlchemy async
  engine + Alembic baseline migration, event bus + `events` table, `/system/health`, `/system/capabilities` (tool detection),
  `/system/environment`, `/events`, `/ws` (events topic), runtime-dir validation, API token generation, `frontend/` Vite skeleton,
  `.env.example`, `LICENSE` placeholder, `scripts/check_env.py`, dependency compatibility spike (Python 3.14, Stem).
- **Acceptance**: (1) `uvicorn app.main:app` starts; `/system/health` returns 200 with DB status; (2) `/system/capabilities`
  correctly reports present/missing tools on this host; (3) an event published in a test appears in DB and on a WebSocket client
  with correct `seq`; reconnect with `since_seq` replays missed events; (4) `npm run dev` serves the shell; (5) pytest suite green;
  ruff + mypy (strict on `core/`) clean; (6) startup refuses NTFS runtime dir with a clear error.

### Phase 2 — Dual deployment
- **Deliverables**: `Dockerfile.backend`, `Dockerfile.frontend`, `docker-compose.yml` (+ `netlab` profile stub), `.dockerignore`,
  nginx config, `scripts/setup_native.sh`, `.vscode/` (launch, tasks, extensions, settings), deployment docs updated with tested commands.
- **Acceptance**: 🐳 `docker compose up --build` serves frontend on 127.0.0.1:8080 showing backend health via proxy, WebSocket
  connected, health checks green, data persists across `down`/`up`; native: fresh clone + README steps → same UI on :5173;
  both report identical `/system/capabilities` schema; VS Code "Full stack" compound launches and hits breakpoints.

### Phase 3 — Frontend foundation
- **Deliverables**: app shell, 17-section navigation (sections not yet implemented show "Not implemented in this phase" — never
  fake data), design tokens (navy/charcoal, cyan accents), component library (panels, badges incl. REAL/SIM/INFERRED, tables,
  charts), API client with generated types, single WS client feeding Zustand stores, Overview dashboard bound to real
  `/system/*` data (resources via psutil sampler), Event Timeline page (live + filter), panic button.
- **Acceptance**: dashboard values match backend endpoints (component tests with mocked API + e2e against live backend);
  killing the backend shows disconnected state, reconnection resumes events without duplicates; no hard-coded metrics
  (lint rule/grep check in CI for literal numeric mock data in pages).

### Phase 4 — Network Architect
- **Deliverables**: topology/node/link models, CRUD API with versioning & revisions, validation rules, import/export,
  duplicate, React Flow editor (palette, drag/drop, connect, delete, config panels per kind, link condition editor, validation
  panel), save/load.
- **Acceptance**: create a 14-node topology via UI, save, reload browser → identical; concurrent edit from two tabs yields
  `409` and refetch; validation flags each rule in tests; export→import round-trip is lossless (hash-equal documents).

### Phase 5 — Globe Mode
- **Deliverables**: R3F globe with offline texture, node glyphs by kind, arcs, selection, camera controls, illustrative-geo
  watermark, shared selection, rendering driven by `runtimeStore`; LOD/instancing.
- **Acceptance**: node created/edited/deleted in Architect appears/changes/disappears in Globe within 1 s with no reload (e2e);
  status change event (test-injected) renders identically in both; 200 rendered nodes at ≥ 30 FPS on the dev machine
  (Lightweight profile reduces effects).

### Phase 6 — Tor Infrastructure (Loopback backend)
- **Deliverables**: Tor/Chutney detection, Chutney adapter, torrc post-processing & audit, backend process supervisor,
  Stem controllers with event normalization, circuit/stream registry, Tor Infrastructure page, Circuit Explorer, onion-service
  deployment, controller-directed circuits, Chutney commit pinned in docs.
- **Acceptance**: deploying "lab-small (loopback)" (Research profile; `lab-min` under Lightweight) reaches consensus and client bootstrap 100 % within timeout; ≥ 10 circuits
  observed with full hop mapping to topology nodes; a stream through an exit to a lab HTTP server succeeds; an onion-service
  request succeeds and intro/rend relays are identified; all daemons stop on cleanup (no orphan `tor` PIDs); torrc audit rejects a
  config with a public DirAuthority (unit test); circuit data shown equals `GETINFO circuit-status` (integration test).

### Phase 7 — Network Simulation (labd + Namespaced Tor)
- **Deliverables**: labd (RPC server, journal, ops: ns/link/tc/fw/proc, self-test, panic), backend labd client, Namespaced
  deployment planner, Namespaced Tor backend, link-condition API with read-back, partitions, node failure/recovery, traffic
  generators and probes, measurement storage, Performance Laboratory page (live charts), preflight checks 1–7.
- **Acceptance**: (1) +100 ms delay on a link raises measured RTT by 100 ± 10 ms; 5 % loss produces 5 ± 1.5 % probe loss over
  2,000 UDP probes; 2 Mbit/s tbf caps goodput at ≤ 2.1 Mbit/s; (2) clearing conditions restores baseline within tolerance;
  (3) partition blocks and heal restores connectivity (events emitted both ways); (4) Namespaced lab-small bootstraps and builds
  circuits; (5) containment probe fails to reach non-lab addresses; (6) panic removes all `onyx-*` namespaces and `ox*` interfaces
  (verified by inventory); (7) labd rejects malformed/out-of-range RPCs (fuzz tests).

### Phase 8 — Packet Intelligence
- **Deliverables**: capture service + labd `cap.*`, ring buffers & quotas, PCAPNG metadata, TShark summaries/flows/packet
  table, Parquet cache, import/export, Packet Intelligence page, timeline overlay.
- **Acceptance**: capture at a client uplink during a Tor download contains TLS traffic to the guard's ORPort only; byte totals
  agree with interface counters within 2 %; exported PCAP opens in TShark with identical packet count; imported PCAP analysed
  without association to a run; size histograms separate `ip.len`, `tcp.len`, `tls.record.length`.

### Phase 9 — Attack Laboratory
- **Deliverables**: Adversary Model Engine (profiles, visibility enforcement), compromise designation, selective drop,
  availability scenarios with limits/watchdog, Sybil (deployed + Monte Carlo), traffic-analysis data collection for S17–S20,
  Attack Lab & Adversary Console pages.
- **Acceptance**: S13 reports measured fraction of circuits via the designated guard consistent with direct count from CIRC events;
  visibility violation test fails as expected; S22 drop rate p produces measurable circuit/stream failure change vs baseline
  (statistical test included); S23 watchdog stops the attack when thresholds are exceeded (test with low thresholds); Sybil MC
  matches the analytic approximation within CI for simple settings.

### Phase 10 — Defence Laboratory
- **Deliverables**: isolation (network/process/authority), padding options, ONYX cover traffic, shaping, DoS defences, config
  audit & drift detection, comparison experiment template, Defence Lab page.
- **Acceptance**: isolation removes node from all new circuits (network: immediately; authority: after next consensus) with
  recovery time measured; cover traffic produces measured overhead; drift detector fires when a test changes a Tor option via the
  control port; attack-vs-defence run (R ≥ 5) produces comparison table with CIs and effect sizes.

### Phase 11 — Research Engine
- **Deliverables**: statistics library, correlation suite, fingerprinting pipeline, anomaly detection, comparison engine,
  Traffic Research page.
- **Acceptance**: statistics functions validated against SciPy/known datasets (property tests); correlation on synthetic series with
  known lag recovers lag and r within tolerance; fingerprinting pipeline demonstrates no train/test leakage (session-split test) and
  reports all required metrics plus chance baseline on a real S20 dataset; all results trace to input hashes.

### Phase 12 — Experiment Management & Reports
- **Deliverables**: Experiment Builder UI, definitions/versions, runs with repetitions & seeds, scheduler, playback and re-run,
  comparisons, catalogue S01–S30 templates, reports (PDF via ReportLab+matplotlib, CSV, JSON) + PCAP/PCAPNG bundling, Reports page.
- **Acceptance**: S02 and S06 run end-to-end from templates twice and are compared; environment snapshot and seeds stored;
  playback reproduces recorded timeline; PDF contains all 18 report sections with mode grouping; CSV/JSON validate against schema.

### Phase 13 — Final refinement
- **Deliverables**: UI polish, performance profiling (decide on Rust only with profiler evidence), security review (threat-model
  walk-through, dependency audit `pip-audit`/`npm audit`), docs/user guide with screenshots, demo scenarios, WebTunnel stretch,
  capability matrix updated with evidence.
- **Acceptance**: all spec §36 criteria demonstrated by scripted demos; full test suite green natively and in Docker; no open
  high-severity findings.

### Phase 14 — Geo-Infrastructure, Subsea Cables, Satellites, Censorship Lab & Unified Live Globe Visualizer
- **Deliverables**: Offline Natural Earth `ne_110m_admin_0_countries.geojson` + 5 Globe Visual Themes (default: **Obsidian
  Monochrome**), Dynamic Multi-Country Node Builder & Distance Physics (`~200 km/ms` fiber RTT + jitter via `labd + tc netem`),
  Interactive Submarine Cables & Landing Stations (click ON/OFF mid-simulation with 100% loss & failover), Interactive LEO/MEO/GEO
  Satellites & Orbital Relay Beams, Unified Live Attack & Defence Command Dock in Globe Mode & Network Architect, Countrywide
  National Firewall / DPI (`onyx-labd` `nftables`) & WebTunnel/Satellite Bypass, Conflux Multipath (Proposal 329) dual-leg
  visualization + Performance Lab gains, Live Arc/Cable/Satellite Telemetry & Onion-Peel Popover, AS & 5/9/14-Eyes Jurisdiction
  Risk Overlay, and One-Click Deterministic Viva Mode (`docs/PHASE_14_SPEC.md`, `docs/PHASE_14_STATUS.md`).
- **Acceptance**: Zero external runtime API calls; Obsidian Monochrome default & 5 themes verified; `labd` kernel `nftables` DPI &
  WebTunnel bypass verified; cable & satellite mid-simulation failover verified; Conflux dual-leg gains recorded; full native
  (`105` pytest, `47` Vitest) and live Docker `--profile netlab` verification (`scripts/verify_phase14.py`) green.

### Phase 15 — BGP Route Hijacking, RPKI/Counter-RAPTOR Defenses & Persistent PiP Mini-Globe Overlay
- **Deliverables**: Persistent draggable/dockable Picture-in-Picture Mini-Globe Overlay & 50/50 Split-View Mode inside `AppShell`
  with top-bar controls (`Mini-Globe: ON / OFF`, `Split-View`, `Full Globe`) and automatic canvas pause/unmount when OFF or on
  `#globe-mode`; one-click **BGP Prefix Hijacking** & **Asymmetric AS Path (RAPTOR)** visualizer in Globe Command Dock,
  Mini-Globe HUD, and Adversary Console backed by real `onyx-labd` Linux policy routing (`route.apply_bgp_hijack`,
  `route.clear_bgp_hijack`, `route.list_bgp_hijack`, `table 166`, `nftables` forward & TCP ACK return-path marks), bent 3D circuit
  arcs & End-to-End Correlation Risk alerts; one-click **RPKI / ROV + Counter-RAPTOR** guard defense with RFC 6811 ROA validation,
  AS-hijack resilience guard weighting, live hijack deflection, and automated ONYX circuit evacuation (`docs/PHASE_15_STATUS.md`).
- **Acceptance**: Zero duplicate WebGL rendering cost on OFF / Split-View / `#globe-mode`; live `onyx-labd` kernel BGP policy
  routing & clean teardown (`inventory.clean == True`); ROA rejection & Counter-RAPTOR evacuation verified; full native
  (`108` pytest, `50` Vitest, `0` ruff/mypy/ESLint/no-fake-data issues) and live Docker `--profile netlab` verification
  (`scripts/verify_phase15.py` + `scripts/verify_phase14.py`) green.

### Phase 16 — Tor v3 Onion Service Equi-X Proof-of-Work DoS Defense & Intro-Point Flood Visualizer
- **Deliverables**: Real Tor v3 `HiddenServicePoWDefensesEnabled 1`, `HiddenServicePoWQueueRate`, `HiddenServicePoWQueueBurst`,
  `HiddenServiceEnableIntroDoSDefense`, `HiddenServiceEnableIntroDoSRatePerSec`, and `HiddenServiceEnableIntroDoSBurstPerSec`
  `torrc` generation, `tor --verify-config` validation, and live `SIGNAL RELOAD` enforcement (`backend/app/geo/onion_pow.py`,
  `torrc.py`, `defenses/service.py`); one-click **"Launch Onion Intro-Point Flood"** and **"Toggle Equi-X PoW Defense"**
  controls in Globe Command Dock, PiP Mini-Globe / Split-View HUD, Attack Laboratory, and Defence Laboratory; 3D main-globe &
  PiP Mini-Globe `OnionPowVfxLayer` rendering live red flood swarms vs. legitimate client pulses, rotating Equi-X shield dome,
  and amber Intro-DoS rings around Introduction Point relays; live Recharts plots for dynamic Equi-X puzzle effort scaling,
  priority-queue throttling, and legitimate client survival latency (`docs/PHASE_16_STATUS.md`).
- **Acceptance**: Real `tor --list-modules` (`pow: yes`) and `tor --verify-config` validation on both host & Docker Tor builds;
  Equi-X PoW effort scaling, >95% flood throttling, and legitimate client survival recovery verified; full native (`111` pytest,
  `53` Vitest, `0` ruff/mypy/ESLint/no-fake-data issues) and live Docker `--profile netlab` verification
  (`scripts/verify_phase16.py` + `scripts/verify_phase15.py` + `scripts/verify_phase14.py`) green.

### Phase 17 — Final Capstone: Adaptive Circuit Padding Machine, Cryptographic Onion-Peel X-Ray, Research Bundle Export & `make verify-all` Lock
- **Deliverables**: Probabilistic Tor Circuit Padding State Machine (`padding-spec.txt` / Interspace-style adaptive WF/HS defense
  with `IDLE`, `BURST_OBSERVED`, `GAP_INJECTION` transitions, `PADDING_NEGOTIATE` / `RELAY_DROP` cell injection, live 3D globe VFX,
  and before-vs-after WF/HS classifier Recall/FPR & Mann-Whitney U / Cliff's delta / bootstrap 95% CI telemetry) in Globe Command
  Dock, Mini-Globe HUD, and Defence Laboratory (`backend/app/geo/circuit_padding.py`, `CircuitPaddingControls.tsx`,
  `CircuitPaddingTelemetryCharts.tsx`); Interactive 3-Layer Cryptographic **"Onion-Peel" Layer X-Ray** on the Globe (`Client → Guard
  [Layer 3] → Middle [Layer 2] → Exit [Layer 1]`) displaying per-hop ephemeral `CircID`, symmetric cipher envelope, propagation RTT,
  AS/jurisdiction risk badge, and 512-byte cell throughput (`backend/app/geo/onion_xray.py`, `ArcInspectorPopover.tsx`); One-Click
  **Wireshark (`.pcapng`) & Reproducible Jupyter Research Bundle Export** across Globe Command Dock, Mini-Globe HUD, Packet
  Intelligence, and Reports packaging per-namespace `.pcapng` (`client`, `bridge`, `guard`, `middle`, `exit`, `onion`), pre-tuned
  Wireshark `dfilters`/`colorfilters`/`WIRESHARK_GUIDE.md`, `experiment_telemetry.json`, runnable `reproduce_onyxs_results.ipynb`,
  and SHA-256 `MANIFEST.json` (`backend/app/geo/research_bundle.py`, `ResearchBundleExportButton.tsx`); deterministic **"Knockout
  5-Minute Viva Showcase"** preset in `VivaShowcaseBar` + root `Makefile` `verify-all` lock (`docs/PHASE_17_SPEC.md`,
  `docs/PHASE_17_STATUS.md`).
- **Acceptance**: Full `make verify-all` passes end-to-end across native (`115` pytest, `57` Vitest, `0` ruff/mypy/ESLint/no-fake-data
  issues), live Docker Compose `--profile netlab` (`verify_phase14.py` + `verify_phase15.py` + `verify_phase16.py` +
  `verify_phase17.py` including `tshark -r` PCAPNG dissection & independent `reproduce_onyxs_results.ipynb` execution), and
  `verify_clean_state.py` confirming zero leaked `onyx-*` namespaces, zero `ox*` interfaces, zero orphan Tor PIDs, and zero
  frontend asset/console errors.

### Phase 18 — Final Wrap-Up Extension: Global Multi-Node Scaling, Intelligence Agency Tradecraft, 14-Stage Teleprompter Viva Engine, Live-World Toggle, Persistent Token & Obsidian Dossier
- **Deliverables**: Persistent Operator Token card in Settings & top-bar Unlock modal (`localStorage` + auto-unlock on page load/refresh, `Clear Token`); explicit **Live World Mode: ON / OFF** switch (default OFF / Demo Topology; opt-in Tor Onionoo `/summary` + `/details` aggregation & local snapshot cache with weighted 3D country beacons) in Globe Mode & Network Architect; `1..N` Multi-Country & Multi-Instance Node Scaling across all continents explicitly including Russia (`RU`), China (`CN`), Australia (`AU`), Brazil (`BR`), Argentina (`AR`), Germany (`DE`), Singapore (`SG`), and United States (`US`); Intelligence Agency & Physical/Orbital Tradecraft Simulator (Five/Nine/Fourteen Eyes, Sovereign National DPI, Custom Coalition + 5 one-click Attack vs. Defense operations: Subsea Cable Passive Tapping vs. Disjoint/LEO Routing, Satellite Jamming/Spoofing/Orbital Hijack vs. Multi-Constellation/Subsea Failover, Active Flow Watermarking vs. S26 Shaping + CIRCPAD, Onion Intro-Point Intersection & Guard Discovery vs. Vanguards, Rogue Agency Exit SSL-Stripping/DNS Tampering vs. End-to-End `.onion` Isolation); Presentation-Polished **14-Stage Master Viva Showcase** with **Auto-Play** (`15s`/`25s`/`35s` + progress bar), **Step-by-Step Guided Mode** (`Prev`/`Replay`/`Next`), **Zen Presentation Mode (`P`)**, and large-typography **Live Teleprompter & Teacher Explainer Card** (`[WHAT TO SAY OUT LOUD]`, live `[BEFORE vs. AFTER TELEMETRY DELTA]`, `[UNDER THE HOOD]`, collapsible `[LIKELY PROFESSOR QUESTION & ANSWER]`); Master Obsidian Vault Dossier (`docs/ONYX_OBSIDIAN_DOSSIER.md`) & Phase 18 status report (`docs/PHASE_18_STATUS.md`).
- **Acceptance**: Full `make verify-all` passes end-to-end across native (`118` pytest, `61` Vitest across `17` test files, `0` ruff/mypy/tsc/ESLint/no-fake-data issues), live Docker Compose `--profile netlab` (`verify_phase14.py` through `verify_phase18.py`), and `verify_clean_state.py` with zero leaked namespaces, interfaces, orphan Tor PIDs, or missing frontend assets.

## 4. Implementation checklist (high level — 100% Complete, Phases 1–18)

- [x] P1 foundation & compatibility spike → [x] P2 deployment → [x] P3 shell & dashboard → [x] P4 Architect → [x] P5 Globe
- [x] P6 Loopback Tor & Circuit Explorer → [x] P7 labd, emulation, Namespaced Tor → [x] P8 capture & analysis
- [x] P9 Attack Lab → [x] P10 Defence Lab → [x] P11 Research → [x] P12 Experiments & reports → [x] P13 refinement → [x] P14 Geo-Infrastructure & Live Globe Visualizer → [x] P15 BGP Hijacking, RPKI/Counter-RAPTOR & Persistent PiP Mini-Globe → [x] P16 Tor v3 Onion Service Equi-X PoW DoS Defense → [x] P17 Final Capstone (Adaptive Circuit Padding Machine, Onion-Peel X-Ray, Wireshark/Jupyter Research Bundle & `make verify-all` Lock) → [x] P18 Final Wrap-Up Extension (Persistent Token, Live World Toggle, 1..N Scaling, Agency Tradecraft, 14-Stage Teleprompter Viva & Obsidian Dossier)

## 5. Technical risk register

| ID | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| R1 | NTFS project volume breaks Tor permission checks / Unix sockets / SQLite locking | High (confirmed fs) | High | ADR-010 runtime dir on ext4; startup validation; DB relocation option |
| R2 | Stem incompatibility with Python 3.14 (maintenance-mode library) | Medium | High | Phase 1 spike; pin version; fallback minimal control-protocol client behind `TorController` interface; Docker uses 3.12 |
| R3 | Scientific wheels unavailable for Python 3.14 | Low–Medium | Medium | Spike in Phase 1; allow 3.12/3.13 venv via `uv`/deadsnakes |
| R4 | Chutney cannot generate per-node addresses | Medium | Medium | Own generator replicating Chutney procedure (tor-gencert, fingerprints, templates) |
| R5 | Private network bootstrap slow/flaky (flags, voting) | Medium | Medium | Testing options (`TestingDirAuthVote*`), longer timeouts, diagnostics; CI uses cached mini-network |
| R6 | Docker LSM/seccomp blocks namespace ops in labd | Medium | Medium | PID-anchored namespaces; self-test; custom AppArmor profile; documented native alternative |
| R7 | Host contention distorts timing measurements | Medium | Medium | Load recording, warnings, repetitions, CIs; Lightweight profile for demos |
| R8 | netem/veth offload artefacts (GSO/TSO) distort packet sizes | Medium | Low–Medium | Record and optionally disable offloads; document |
| R9 | Scope size vs. student timeline | High | High | Strict phase gates; first milestone small; catalogue implemented incrementally |
| R10 | Misinterpretation of results as real-world attacks | Medium | High | Provenance everywhere; auto limitations; threshold-based conclusions |
| R11 | Snowflake/WebTunnel offline deployment infeasible | Medium | Low | Documented as experimental; obfs4 covers PT research |
| R12 | Onion-service PoW unavailable in distro Tor build | Medium | Low | Runtime detection; mark unavailable |
| R13 | Disk exhaustion by captures (62 GB free) | Medium | Medium | Quotas, ring buffers, retention policies, watchdog |

## 6. First implementation milestone (M1 = Phase 1 + Phase 2 native half)

**Goal**: a running, tested skeleton that proves the riskiest environment assumptions before any feature work.

1. `git init`, repository layout per TECHNICAL_DESIGN §11, `.gitignore`, `.env.example`.
2. Compatibility spike: create venv on Python 3.14; install FastAPI, SQLAlchemy, aiosqlite, Alembic, pydantic-settings, structlog,
   psutil, Stem, NumPy, SciPy, pandas, scikit-learn; import-test each; record results in docs.
3. Install `tor` and `tshark` (user action with sudo) and verify `tor --version`, `tshark --version`.
4. Runtime-dir validation (ext4 check, `0700` round-trip) + Tor smoke test: launch one `tor --verify-config` with a generated
   private-network torrc in the runtime dir and connect Stem to its ControlSocket (single process, no network).
5. Backend: config, logging, DB + migration, event bus, `/system/health|capabilities|environment`, `/events`, `/ws`.
6. Frontend: Vite + Tailwind shell, WS client, a status panel showing **real** health and capabilities.
7. Tests: unit (config, bus ordering, provenance enforcement), integration (API + WS replay), smoke (Stem↔Tor control socket).
8. VS Code `launch.json`/`tasks.json`; README native steps verified from a clean checkout.

**M1 exit criteria**: Phase 1 acceptance (1)–(6) pass; Stem/Python decision recorded; capability report correct on this machine.
