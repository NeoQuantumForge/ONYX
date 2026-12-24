---
title: "ONYX — Complete Project Knowledge Base & Master Technical Vault"
aliases:
  - ONYX
  - ONYX Project
  - ONYX Master Vault
  - Onion Network eXperimentation & Analysis Platform
tags:
  - onyx
  - onyx/architecture
  - onyx/tor
  - onyx/security
  - onyx/networking
  - onyx/viva
  - computer-networks
  - privacy-enhancing-technologies
  - semester-03-capstone
course: "Computer Networks — Semester 03 Project"
repository: "https://github.com/NeoQuantumForge/ONYX"
license: "MIT"
status: "Complete (Phases 1–18 Verified + Final Submission)"
source_loc: "~150,000"
api_endpoints: 185
db_tables: 25
labd_rpc_methods: 42
experiment_scenarios: 30
ui_modules: 18
automated_tests: "189 (121 pytest + 68 vitest)"
updated: 2026-12-25
---

# ONYX — Onion Network eXperimentation & Analysis Platform

> [!tip] Interactive 3D Knowledge Graph Hub
> Open **Graph View (`Ctrl + G`)** or the **3D Graph** plugin to explore all 54 interconnected ONYX nodes, starting from [[00 - ONYX Knowledge Graph Hub]], [[Architecture Overview]], [[FastAPI Control Plane]], [[onyx-labd Privileged Daemon]], [[Private TestingTorNetwork]], [[Geo-Infrastructure Service]], [[Attack Laboratory]], [[Defence Laboratory]], [[Research Engine & Statistics]], [[Experiment Engine & S01-S30 Catalogue]], [[Frontend Command Center (18 Modules)]], and [[14-Stage Master Viva Teleprompter]].

> [!abstract] Project Overview
> **ONYX** is a self-contained, local-first, privilege-separated **Tor Anonymity & Global Network Infrastructure Laboratory** built across **18 verified engineering phases**. It orchestrates genuine private Tor networks (`TestingTorNetwork 1`) inside isolated Linux network namespaces (`10.66.0.0/16`), enforces kernel-level network conditions (`tc netem`, `tbf`, `nftables`, Linux policy routing `table 166`), captures real per-namespace `.pcapng` traces dissected via TShark, executes statistically rigorous attack-vs-defence evaluations (Mann-Whitney U, Cliff's $\delta$, bootstrap 95% CIs, Holm-Bonferroni), generates reproducible **18-section PDF/JSON/CSV/PCAP research reports**, and visualizes every physical, orbital, routing, cryptographic, and intelligence-agency interaction live on a **3D Obsidian Monochrome Globe**, **Network Architect**, and **Telemetry Wall SOC View**.

> [!info] Quick Navigation (In-Note Table of Contents)
> - [[#1. Executive Scope, Provenance & Scientific Ethics]]
> - [[#2. Codebase Metrics & Technology Stack]]
> - [[#3. System Architecture & Decision Records (ADR-001 to ADR-010)]]
> - [[#4. Privileged Lab Daemon (onyx-labd) & Kernel Emulation]]
> - [[#5. Private Tor Infrastructure, Pluggable Transports & Tunnel Lab]]
> - [[#6. Geo-Infrastructure Physics, Satellites, BGP/RAPTOR & Agency Tradecraft]]
> - [[#7. Packet Intelligence & Dissection Pipeline]]
> - [[#8. Attack & Defence Laboratories]]
> - [[#9. Research Methodology, Statistics & ML Integrity]]
> - [[#10. Complete Experiment Catalogue (S01–S30)]]
> - [[#11. 18-Section Reproducible Research Reports]]
> - [[#12. Frontend Command Center & Telemetry Wall SOC View]]
> - [[#13. Database Schema (25 Tables) & REST/WS API Surface (185 Endpoints)]]
> - [[#14. Security Model, Hardening Audit & Performance Profiling]]
> - [[#15. Deployment, Operations, CI/CD & Verification Runbook]]
> - [[#16. Phase 1–18 Engineering History & Final Polish]]
> - [[#17. 14-Stage Master Viva Teleprompter & Professor Q&A]]
> - [[#18. Honest Engineering Caveats & Project Deliverables Map]]

---

## 1. Executive Scope, Provenance & Scientific Ethics

### What ONYX Is — and Is Not

| ONYX **is** | ONYX **is not** |
|---|---|
| A controller for **private** Tor networks (`TestingTorNetwork 1`) inside RFC 1918 `10.66.0.0/16` namespaces | A tool for interacting with, measuring, or attacking the **public** Tor network |
| A kernel-level emulator using Linux network namespaces, `veth`, bridges, `tc netem/tbf`, `nftables`, and policy routing | A discrete-event simulator (`ns-3`, `Shadow`) |
| A packet-capture & metadata workbench built on `dumpcap` / `tcpdump` / `TShark` + PyArrow Parquet | A decryptor of Tor traffic — Tor payloads remain encrypted |
| A reproducible statistical engine for attack-vs-defence evaluation under declared lab assumptions | A deanonymization tool; results are statistical evidence under lab assumptions, never identity proof |

### Mandatory Three-Tier Provenance Model

Every node, event, measurement, chart, PCAPNG comment, and report section in ONYX is tagged by `backend/app/core/provenance.py` (`Mode` + `ProvenanceWriter`). A module restricted to `SIMULATED` cannot emit `REAL` records — attempting to do so raises `ProvenanceViolationError`.

| Provenance Tag | Enforced Writer | Meaning |
|---|---|---|
| **`REAL`** | `REAL_INFRA_WRITER` | Measured directly from live isolated Tor processes (Stem ControlSocket), Linux kernel interfaces (`netns`, `tc netem`), `onyx_probe`, or TShark packet dissections |
| **`SIMULATED`** | `SIMULATION_MODEL_WRITER` | Produced by deterministic physical/protocol models (subsea fiber propagation, LEO/MEO/GEO satellite shells, DPI rules, tunnel lab models) |
| **`INFERRED`** | `ANALYTICS_WRITER` | Derived via statistical or ML inference (correlation, website fingerprinting, anomaly detection, hypothesis tests, effect sizes) |

Every measurement record also stores `conditions_emulated: bool` indicating whether kernel `tc netem` or geo-physics shaping was active during collection.

> [!warning] Ethical & Network Isolation Boundary
> - ONYX **never** connects to the public Tor network for experiments. All Tor daemons run with `TestingTorNetwork 1`, private `DirAuthority` keys inside `ONYX_RUNTIME_DIR`, and `ExitPolicy` strictly bounded to `10.66.0.0/16`.
> - **Live World Mode** (aggregated public relay distribution from `https://onionoo.torproject.org/`) is strictly **OFF by default** (`Default Demo`) so ONYX runs deterministically offline with zero external network calls.
> - **Zero Fake Data** is enforced automatically in CI and `make verify-native` via `scripts/check_no_fake_data.py`.

---

## 2. Codebase Metrics & Technology Stack

### Verified Source Code Breakdown

| Layer / Directory | Files | Lines of Code | Primary Role |
|---|---:|---:|---|
| `backend/app/` (production packages) | 147 `.py` | 57,937 | FastAPI control plane, 10 subsystems, geo, protocols, reporting, research |
| `backend/app/tests/` | 22 `.py` | 8,155 | 121 `pytest` unit, integration, security & Hypothesis fuzz tests |
| `backend/labd/` | 23 `.py` | 6,374 | Least-privilege kernel daemon (`netns`, `veth`, `tc`, `nftables`, `route`, `cap`, `proc`) |
| `scripts/` | 23 `.py` + `.sh` | 6,620+ | Environment checks, Phase 2–18 verifiers, clean-state lock, profiler, demo runner |
| `frontend/src/` (`.tsx`) | 78 `.tsx` | 45,408 | 18 UI pages, 3D R3F Globe, React Flow Architect, Telemetry Wall SOC, labs |
| `frontend/src/` (`.ts`, hand-written) | 33 `.ts` | 10,635 | Zustand stores, WebSocket client, API client, geo/projection helpers, 68 Vitest specs |
| `frontend/src/types/openapi.generated.ts` | 1 `.ts` | 14,138 | Auto-synced OpenAPI TypeScript contract (`scripts/gen_types.sh --check`) |
| **Total Codebase** | **~340+ files** | **~150,000 LOC** | **~52.6% Python · ~46.7% TypeScript/TSX · HTML/Shell/Docker/YAML** |

### Backend Package Inventory (`backend/app/`)

| Package | Files | Lines | Core Responsibilities |
|---|---:|---:|---|
| `app/geo/` | 14 | 9,017 | Physics, 47 countries, subsea cables, LEO/MEO/GEO satellites, BGP/RAPTOR, Equi-X PoW, CIRCPAD, Onion-Peel X-Ray, Agency Tradecraft, Live World Onionoo, Research Bundle |
| `app/tests/` | 22 | 8,155 | Automated test suite (Phases 1–18 + tunnel lab + API/WS/DB/config) |
| `app/infrastructure/` | 14 | 7,459 | `labd_client`, Tor process/Chutney supervisor, Stem control clients, namespace & capability detection |
| `app/api/` | 21 | 6,864 | 15 FastAPI REST routers (185 endpoints), Pydantic v2 schemas, WebSocket replay hub |
| `app/research/` | 8 | 4,761 | SciPy statistics, cross-correlation, session-disjoint WF ML, anomaly detection, pairwise comparison, seeded helpers |
| `app/attacks/` | 7 | 4,450 | Adversary Model Engine, visibility enforcement, compromise/Sybil/selective drop/availability attacks, watchdog |
| `app/experiments/` | 8 | 4,106 | Experiment CRUD/versioning, S01–S30 catalogue, 7-gate preflight, multi-rep scheduler, playback, showcase runner |
| `app/database/` | 26 | 3,991 | SQLAlchemy 2.x async engine (`aiosqlite` WAL), 25 ORM tables, Alembic migrations, repositories |
| `app/defenses/` | 5 | 3,808 | S24 isolation, S25 padding/cover traffic, S26 shaping, config drift auditor, defence comparisons |
| `app/capture/` | 5 | 2,703 | Per-namespace `.pcapng` capture manager, TShark field extraction, flow tables, PyArrow Parquet caching |
| `app/protocols/` | 6 | 2,628 | Protocol registry, pluggable transports (`obfs4`, `webtunnel`), `torrc`/bridge auditor, Lab-CA PKI, Tunnel Lab |
| `app/network/` | 7 | 2,360 | Versioned topology CRUD (`409` optimistic concurrency), nodes/links, L3/Tor validator, emulation controller |
| `app/reporting/` | 7 | 2,266 | Canonical 18-section schema validator, ReportLab PDF, matplotlib figures, JSON/CSV/PCAP bundle exporter |
| `app/core/` | 10 | 1,669 | `pydantic-settings`, typed `EventBus`, provenance guard, token/CSRF security, background jobs, permissions |
| `app/traffic/` | 2 | 960 | Active probe orchestrator (`onyx_probe`), traffic generators, interface counter telemetry |
| `app/monitoring/` & `app/visualization/` | 4 | 442 | `psutil` host resource monitor, dynamic admission, layout/globe projections |

### Complete Technology Stack

| Layer | Technologies & Libraries |
|---|---|
| **Backend Runtime** | Python 3.11+ (tested 3.12 Docker / 3.14 native), FastAPI, Uvicorn, Pydantic v2, `pydantic-settings`, `jsonschema`, `structlog`, `psutil`, `PyYAML`, `python-multipart` |
| **Persistence** | SQLAlchemy 2.x (async), `aiosqlite` (SQLite WAL mode, PostgreSQL/asyncpg-ready), Alembic |
| **Analytics & Reporting** | NumPy, SciPy, scikit-learn, PyArrow (Parquet), ReportLab, Matplotlib |
| **Frontend** | React, TypeScript 5.7, Vite 8 (Rolldown), Tailwind CSS, Zustand, Three.js, `@react-three/fiber`, `@react-three/drei`, `@xyflow/react`, Recharts, `lucide-react` |
| **Kernel & Network Tooling** | Linux `netns`, `veth`, bridges, `iproute2` (`tc netem` / `tbf` / policy routing `table 166`), `nftables` (`inet onyx`), Tor 0.4.9.x, Stem, Chutney, `obfs4proxy`/`lyrebird`, `dumpcap`/`tcpdump`, `tshark` |
| **Quality, Security & Dev** | `pytest`, `pytest-asyncio`, `hypothesis`, `httpx`, `scapy`, `pypdf`, `ruff`, `mypy`, `pip-audit`, Vitest, Testing Library, ESLint, `openapi-typescript`, CodeQL, Dependabot |

---

## 3. System Architecture & Decision Records (ADR-001 to ADR-010)

### 3-Tier Privilege-Separated Architecture

```mermaid
flowchart TB
    subgraph UI["Frontend Command Center (React + TypeScript + Three.js R3F + React Flow)"]
        SHELL["AppShell · Persistent Operator Token · Emergency Panic · Zen Mode (P)"]
        ARCH["Network Architect (2D React Flow + Live World Toggle)"]
        GLOBE["3D Globe Mode · PiP Mini-Globe · 14-Stage Viva Teleprompter"]
        SOC["Telemetry Wall SOC View · Baseline Diffing · Split-View"]
        LABS["Attack · Defence · Packet Intel · Traffic Research · Protocol/Tunnel · Experiments · Reports"]
    end

    subgraph API["FastAPI Control Plane — onyx-backend (Unprivileged · cap_drop ALL)"]
        REST["185 REST Endpoints (/api/v1/*) · SameSite=Strict Cookie + CSRF + Bearer"]
        WS["Transactional Outbox EventBus + WebSocket Replay Hub (/api/v1/ws)"]
        DB[("SQLite WAL / Alembic\n25 Portable Tables")]
        GEO["GeoInfrastructureService (Physics · Cables · Satellites · DPI · BGP · PoW · CIRCPAD · Agency)"]
        ENG["10 Domain Subsystems (Tor/Stem · Emulation · Capture/TShark · Attacks · Defences · Research · Reports)"]
    end

    subgraph KERNEL["Least-Privilege Kernel Helper — onyx-labd (AF_UNIX · SO_PEERCRED · network_mode none)"]
        RPC["Closed 42-Method Pydantic JSON-RPC + Resource Journal"]
        NS["PID-Anchored Linux NetNS (onyx-*) · RFC 1918 10.66.0.0/16"]
        TC["tc netem / tbf Shaping (~200 km/ms Fiber RTT + Jamming)"]
        FW["nftables (inet onyx) National DPI · Partitions · BGP Table 166 Policy Routing"]
        TOR["Private Tor 0.4.9.x Daemons (ControlSocket · Equi-X PoW · CIRCPAD · obfs4/WebTunnel)"]
        CAP["dumpcap / tcpdump Per-Namespace .pcapng + onyx_probe / httpd / loadgen"]
    end

    SHELL --> REST
    GLOBE <--> WS
    SOC <--> WS
    ARCH --> REST
    LABS --> REST
    REST --> GEO & ENG
    GEO & ENG --> DB & WS
    GEO & ENG <-->|"AF_UNIX JSON-RPC"| RPC
    RPC --> NS & TC & FW & TOR & CAP
    TOR -.->|"Unix ControlSocket (Stem)"| ENG
```

### 10-Subsystem Dependency Architecture

```mermaid
flowchart TD
    EXP["10. Experiments\n(Orchestrator)"] --> ATK["5. Attack Lab"] & DEF["6. Defence Lab"] & CAPM["7. Packet Intel"] & RES["8. Research Engine"]
    ATK --> TOR["3. Tor Infrastructure"] & EMU["4. Network Emulation + Traffic"] & CAPM
    DEF --> TOR & EMU
    TOR --> INF["1. Infrastructure Manager (labd client)"]
    EMU --> INF
    CAPM --> INF
    TOR & EMU & CAPM & ATK & DEF --> NET["2. Network Architect (Topology)"]
    VIZ["9. Visualization Engine"] --> NET
    ALL["All Subsystems"] -.-> CORE["core (config · events · security · provenance)"] & DBL["database (SQLAlchemy · Alembic)"]
```

- **Strict Layering:** `core` and `database` have zero domain dependencies. `research` reads stored artefacts only (never mutates live infrastructure), guaranteeing statistical reproducibility. `experiments` is the sole cross-subsystem orchestrator.

### Command → Event Bus → Dual-View Synchronization Flow

```mermaid
sequenceDiagram
    participant UI as Architect / Lab UI
    participant API as FastAPI REST
    participant SVC as Domain Service
    participant DB as SQLite (WAL)
    participant BUS as EventBus
    participant WS as /api/v1/ws
    participant G as 3D Globe & Telemetry Wall

    UI->>API: PATCH /api/v1/topologies/{id} (If-Match: version)
    API->>SVC: Validate + apply mutation
    SVC->>DB: Commit state + increment version
    SVC->>BUS: Publish topology.node_updated (seq N)
    BUS->>DB: Persist event to outbox table
    BUS->>WS: Fan-out monotonic seq N
    WS-->>UI: Event seq N
    WS-->>G: Event seq N
    Note over UI,G: Zustand stores + labMutationBus reconcile identically;<br/>reconnects replay via ?since_seq=N
```

### Architecture Decision Records (ADRs)

| ADR | Architectural Decision | Rejected Alternatives & Rationale |
|---|---|---|
| **ADR-001** | Modular monolith control plane + minimal privileged `onyx-labd` daemon | Root backend (unsafe); microservices (unjustified operational overhead) |
| **ADR-002** | Tor control via Unix `ControlSocket` + cookie auth in `ONYX_RUNTIME_DIR` | TCP `ControlPort` inside namespaces (unreachable from host namespace without routing leaks) |
| **ADR-003** | Dual Tor backends: **Loopback** (Chutney, zero capabilities) & **Namespaced** (generated `torrc`s via `labd`) | Chutney-only (no per-node kernel emulation); Shadow (not real Linux/Tor execution) |
| **ADR-004** | Single `EventBus`, single WebSocket, monotonic `seq`-numbered persisted events | Per-view channels (causes Architect vs. Globe state drift) |
| **ADR-005** | Mandatory provenance (`REAL` / `SIMULATED` / `INFERRED`) enforced in backend writers | UI-only badges (risk of silently mixing simulated and measured values) |
| **ADR-006** | Never patch/modify Tor binaries for simulated adversaries | Patched Tor forks (maintenance burden and ethical/scope risk) |
| **ADR-007** | SQLAlchemy 2.x async + Alembic on SQLite WAL (PostgreSQL-ready) | Raw `sqlite3` (migration fragility, poor portability) |
| **ADR-008** | React Flow (`@xyflow/react`) for 2D Architect, React Three Fiber for 3D Globe | Single Three.js canvas for both (poor 2D schematic UX) |
| **ADR-009** | Matplotlib + ReportLab for 18-section PDF reports | WeasyPrint (heavy native deps); Plotly+Kaleido (headless Chromium dependency) |
| **ADR-010** | Runtime state (sockets, Tor keys, Lab-CA) on POSIX filesystem (`ONYX_RUNTIME_DIR`) | Workspace NTFS directory (Tor `0700` permission checks and Unix sockets fail on NTFS) |

---

## 4. Privileged Lab Daemon (onyx-labd) & Kernel Emulation

`onyx-labd` isolates all kernel privileges away from FastAPI. In Docker (`--profile netlab`), `labd` runs with `network_mode: none`, `privileged: false`, `read_only: true`, `cap_drop: [ALL]`, and `cap_add: [NET_ADMIN, NET_RAW, SYS_ADMIN]`.

### Key Design Guarantees
- **Closed Typed RPC:** Newline-delimited JSON over `AF_UNIX` (`0660`) verified with `SO_PEERCRED` UID checks and Pydantic schemas (`backend/labd/schemas.py`). **Zero generic shell/exec operations.**
- **Strict Resource Ownership:** Only manages namespaces matching `^onyx-[a-z0-9]{4,12}-[a-z0-9]{1,12}$`, interfaces prefixed `ox*`, addresses within `10.66.0.0/16`, and the dedicated `nftables` table `inet onyx`.
- **Append-Only Resource Journal:** Every created namespace, veth, bridge, rule, capture, and child process is written to `labd-journal.jsonl` so `lab.cleanup`, `lab.panic`, and startup crash recovery leave zero leaked host resources.
- **Unprivileged Child Execution:** `capdrop_exec.py` clears ambient/effective capabilities (`PR_SET_NO_NEW_PRIVS`) and sets `RLIMIT_NOFILE`/`RLIMIT_AS` before launching `tor`, `obfs4proxy`, `onyx_httpd`, `onyx_loadgen`, `onyx_trafficgen`, or `onyx_probe`.
- **Active Probes (`backend/labd/tools/onyx_probe.py`):** Uses `time.monotonic_ns()` inside client namespaces to measure TCP RTT (`run_tcp_rtt`), UDP loss & RFC 3550 jitter (`run_udp_seq`), HTTP goodput/TTFB (`run_http_download`), Tor SOCKS TTFB (`run_tor_ttfb`), and **containment verification** (`run_containment_probe` attempts outbound connections to `1.1.1.1:80`, `8.8.8.8:53`, `192.0.2.1:80` — all **must fail** for preflight containment to pass).

> [!note]- All 42 Closed `onyx-labd` RPC Methods (Click to Expand)
> - **Namespaces (`ns.*`):** `ns.create`, `ns.delete`
> - **Links & Bridges (`link.*`):** `link.create_bridge`, `link.create_veth`, `link.set_state`, `link.stats`
> - **Traffic Control (`tc.*`):** `tc.apply`, `tc.clear`, `tc.show`
> - **Firewall & DPI (`fw.*`):** `fw.apply_country_dpi`, `fw.clear_country_dpi`, `fw.egress_lockdown`, `fw.partition`, `fw.heal_partition`, `fw.selective_drop`, `fw.clear_selective_drop`, `fw.selective_drop_stats`, `fw.isolate_node`, `fw.unisolate_node`, `fw.isolation_stats`
> - **BGP Policy Routing (`route.*`):** `route.apply_bgp_hijack`, `route.clear_bgp_hijack`, `route.list_bgp_hijack`
> - **Process Supervision (`proc.*`):** `proc.spawn`, `proc.stop`, `proc.signal`, `proc.status`, `proc.tor_keygen`, `proc.read_tor_artifact`, `proc.set_auth_approved_routers`, `proc.run_probe`
> - **Packet Capture (`cap.*`):** `cap.start`, `cap.stop`, `cap.status`, `cap.validate_filter`
> - **Lab Lifecycle & Hygiene (`lab.*`):** `lab.ping`, `lab.info`, `lab.inventory`, `lab.self_test`, `lab.verify_isolation`, `lab.cleanup`, `lab.panic`

---

## 5. Private Tor Infrastructure, Pluggable Transports & Tunnel Lab

### Private `TestingTorNetwork` Lifecycle
- Supports both **Loopback Mode** (zero capabilities via Chutney/local Tor) and **Namespaced Mode** (per-node `onyx-*` namespaces with private `DirAuthority` keygen via `tor --keygen`, custom `torrc` auditing, and RFC 1918 exit policies).
- **Stem ControlSocket Supervision:** Connects across namespace boundaries via Unix domain sockets inside `ONYX_RUNTIME_DIR` using cookie auth, streaming live `CIRC`, `STREAM`, `ORCONN`, `BW`, `CIRC_BW`, `HS_DESC`, and `STATUS_CLIENT` events into the `EventBus`.
- **v3 Onion Services & Equi-X PoW (Phase 16):** Configures genuine Tor v3 hidden services with `HiddenServicePoWDefensesEnabled 1` and `HiddenServiceEnableIntroDoSDefense` (Proposal 327), verified via `tor --verify-config` and applied live via `SIGNAL RELOAD`.

### Cryptographic 3-Layer Onion-Peel & Agency Countermeasure Flow

```mermaid
sequenceDiagram
    participant C as Client (CN / RU)
    participant B as WebTunnel Bridge (SG)
    participant G as Entry Guard (DE · L3)
    participant M as Middle / Vanguard (AR · L2)
    participant E as Exit / Rendezvous (US / BR · L1)

    Note over C,B: National DPI Active → Pierced via WebTunnel HTTPS (TLS 1.3 / 443)
    C->>G: Fixed 512-byte Cell wrapped in L3(ntor) + L2(ntorv3) + L1(Inner TLS)
    Note over G: Guard peels Layer 3 (ephemeral CircID)<br/>Sees Client IP only; blind to destination
    G->>M: Forward L2 + L1 (CIRCPAD RELAY_DROP + S26 Shaping destroy Watermark SNR)
    Note over M: Middle peels Layer 2 (ephemeral CircID)<br/>Layer-2/3 Vanguards block Intro-Point Guard Discovery
    M->>E: Forward L1 (Conflux Proposal 329 dual disjoint leg reassembly)
    Note over E: Exit peels Layer 1 (or .onion Rendezvous keeps E2E Ed25519/Curve25519)<br/>Equi-X PoW throttles Intro-Point DoS >95%
```

### Protocol Laboratory, Offline WebTunnel & Tunnel Observatory
- **Lab-CA PKI (`backend/app/protocols/webtunnel.py`):** Per-installation private CA and TLS 1.3 fronting reverse proxy strictly confined to lab CIDRs and `*.onyx.lab` (public IPs/domains rejected with HTTP `422`).
- **Pluggable Transports:** Side-by-side bridge configuration & auditing (`plain`, `obfs4`, `webtunnel`) with `validate_bridge_line()` and `audit_torrc()`.
- **Tunnel Observatory & Interactive Tunnel Attack Suite:** Real-time ORCONN / bridge channel observation, SOCKS probes, and interactive tunnel attack/mitigation execution (`/api/v1/protocols/tunnels/*`).

---

## 6. Geo-Infrastructure Physics, Satellites, BGP/RAPTOR & Agency Tradecraft

### Pure-Math Network Physics (`backend/app/geo/physics.py` & `satellites.py`)
Zero heavy GIS dependencies (`geopy`/`pyproj` not required) — pure standard-library math:
- **Great-Circle Distance (Haversine):** Uses Earth mean radius $R = 6371\,\text{km}$ with realistic corridor multipliers ($1.22\times$ terrestrial land, $1.15\times$ submarine cable corridors).
- **Silica Fiber Propagation RTT:** With single-mode silica refractive index $n \approx 1.47$, light propagates at $v_{\text{fiber}} \approx 200\,\text{km/ms}$:
  $$\text{RTT}_{\text{fiber}} = \frac{d_{\text{corridor}}\,(\text{km})}{200\,\text{km/ms}} \times 2$$
- **Kernel Enforcement:** Calculated latencies and corridor jitter are pushed directly into Linux interfaces via `tc qdisc replace dev ox* root netem delay ...`.
- **Orbital Satellite Shells** (catalogue-modeled per orbital node):

| Shell | Altitude Range | Modeled RTT | Trade-Off Profile |
|---|---:|---:|---|
| **LEO** | 550 – 710 km | 29 – 43 ms | Low latency, bypasses terrestrial coastal taps; periodic handover jitter (~5–7 ms) |
| **MEO** | 8,062 – 9,200 km | 128 – 148 ms | Broad regional footprint, moderate latency |
| **GEO** | 35,786 km | 562 – 592 ms | High propagation delay (~600 ms), wide hemispherical coverage |

### Global Infrastructure, Failure & Routing Labs (Phases 14–18)
- **47 Countries & Intelligence Jurisdictions:** Tagged with realistic ASNs, landing coordinates, and **Five Eyes / Nine Eyes / Fourteen Eyes** jurisdiction warnings (`countries.py`), plus 1..N multi-country scaling across all continents (`RU, CN, AU, BR, AR, DE, SG, US`).
- **Submarine Cable Severing & Failover (`cables.py`):** Offline Natural Earth + submarine cable GeoJSON; toggling a cable (e.g., MAREA transatlantic) injects `100%` `tc netem` loss and triggers automatic failover (`geo.circuit_failover`) to intact corridors or satellites.
- **National DPI Censorship & Bypass:** `onyx-labd` installs real `nftables` blocking rules (`fw.apply_country_dpi`) dropping standard Tor / `obfs4`; switching to a WebTunnel HTTPS bridge pierces the censor (`effective_blocked: false`).
- **Conflux Multipath (Proposal 329):** Pairs two hop-disjoint 3-hop circuits (`Leg A` + `Leg B`) for measurable aggregate goodput gains (`+40%–85%`) and burst fragmentation across distinct subsea corridors.
- **BGP Prefix Hijacking & Asymmetric RAPTOR (`bgp.py`):** Installs real Linux policy routing (`table 166`) + `nftables` TCP ACK return-path marking (`route.apply_bgp_hijack`) to divert Guard traffic through a rogue AS; mitigated by **RFC 6811 RPKI/ROV** invalidation + **Counter-RAPTOR** Guard evacuation.
- **Adaptive Circuit Padding (`circuit_padding.py`):** Models and controls Tor's CIRCPAD / WTF-PAD state machine (`IDLE → BURST_OBSERVED → GAP_INJECTION`, `PADDING_NEGOTIATE` / `RELAY_DROP`, `CircuitPadding 1` via `SETCONF`), reducing WF recall from `~91.4%` to `~31.0%` at `~35.5%` cell overhead.
- **Agency Tradecraft Profiles (`agency_tradecraft.py`):** Five end-to-end physical/orbital/cryptographic operations pairing attack vs. defence:
  1. `subsea_tap` ("Upstream" cable tapping → Disjoint / LEO satellite mitigation: correlation `94.2% → 11.4%`)
  2. `satellite_jam_spoof` (RF uplink jamming/spoofing → Authenticated subsea failover: loss `74.5% → 0.2%`)
  3. `flow_watermark` (Active Guard timing watermark → S26 `tc` shaping + CIRCPAD: SNR `+14.6 dB → -7.2 dB`)
  4. `guard_sybil_eclipse` & `rogue_exit_tamper` (Exit SSL-strip/DNS forgery → S24 isolation + zero-exit `.onion`: leaks `7 → 0`)
  5. `intro_point_dos_guard_hunt` (Onion Intro-Point DoS & Guard discovery → Equi-X PoW + Layer-2/3 Vanguards: flood throttled `>95%`, guard discovery risk `88.7% → 3.8%`)

---

## 7. Packet Intelligence & Dissection Pipeline

- **Capture Architecture (`backend/app/capture/`):** `onyx-labd` launches `dumpcap`/`tcpdump` inside target namespaces (`CAP_NET_RAW` only, `-Z` privilege drop) into quota-capped ring-buffered `.pcapng` files (header-only snaplen by default). BPF filters are validated safely via `tcpdump -d`.
- **Streaming Upload Hardening:** `POST /api/v1/captures/import` streams in 1 MiB chunks and aborts immediately with HTTP `413 CAPTURE_UPLOAD_TOO_LARGE` above `MAX_IMPORT_BYTES` (preventing memory exhaustion).
- **Dissection & Protocol Layer Honesty:** `tshark.py` extracts structured fields into **PyArrow Parquet** caches, explicitly separating **IP packets (`ip.len`)**, **TCP segments (`tcp.len`)**, **TLS 1.3 records (`tls.record.length`)**, and **inferred 512/514-byte Tor cell counts** — never pretending encrypted payloads are decrypted.
- **One-Click Research Bundle Export (Phase 17):** `POST /api/v1/geo/research-bundle/export` packages 6 per-namespace `.pcapng` captures, pre-tuned Wireshark display filters, raw telemetry JSON, SHA-256 manifest, and a runnable Jupyter notebook (`reproduce_onyxs_results.ipynb`).

---

## 8. Attack & Defence Laboratories

### Attack Laboratory (`backend/app/attacks/`)
- **Adversary Model Engine (`adversary.py`):** Enforces strict **vantage-point visibility boundaries** — an adversary profile can only inspect observations from nodes/links it explicitly controls (`POST /adversary-profiles/{id}/visibility-check`).
- **Controlled Lab Attacks:** Relay vantage designation (Guard/Middle/Exit/Multi-relay: S13–S16), Traffic Correlation (S17), Packet-Size & Timing Analysis (S18–S19), Website Fingerprinting (S20), Hybrid Deployed + Monte-Carlo Sybil Simulation (S21), Kernel Selective Packet Dropping via `nftables` (S22), and Hard-Capped Availability Degradation (S23).
- **Watchdog Safety Caps:** Automatically halts any attack or experiment if host CPU exceeds `90%` for `30 s` or available RAM drops below `1 GB`.

### Defence Laboratory (`backend/app/defenses/`)
- **S24 Compromised-Node Isolation:** Supports network-level (`nftables`), process-level, and directory-authority rejection (`proc.set_auth_approved_routers`).
- **S25 Traffic Padding & Cover Traffic:** Evaluates Tor padding options (`CircuitPadding 1`) and clearly labelled ONYX cover-traffic generators.
- **S26 Kernel Traffic Shaping:** Smooths client uplinks using `tc tbf`/`htb` to measure timing-feature degradation vs. throughput cost.
- **Config Drift Auditor (`audit.py`):** Inspects active `torrc` and runtime flags for security regressions.
- **Phased Attack-vs-Defence Comparison (S29):** Runs `baseline → attack → attack+defence → defence-only` across $R$ seeded repetitions and computes statistical trade-off tables.

---

## 9. Research Methodology, Statistics & ML Integrity

> [!tip] Determinism & Statistical Rigor (`backend/app/research/`)
> Every experiment run uses a master deterministic seed (default **`424242`**) from which per-generator and per-analysis seeds are derived. Missing samples are **never silently imputed**; every aggregate reports $n$, units (SI), provenance mode, and warm-up exclusion (default `10 s` after phase transitions).

### Core Statistical & Signal Formulations
- **RFC 3550 Jitter Estimator** (`onyx_probe.py`):
  $$J_i = J_{i-1} + \frac{|D(i-1, i)| - J_{i-1}}{16}$$
- **Descriptive & Interval Statistics (`statistics.py`):** Sample standard deviation ($\text{ddof}=1$), percentiles ($p_5, p_{25}, p_{50}, p_{75}, p_{95}, p_{99}$), Student-$t$ CIs, Wilson score CIs for failure rates, and **seeded percentile/block bootstrap 95% CIs** (2,000–10,000 resamples).
- **Hypothesis Testing & Effect Sizes (`comparison.py`):**
  - Non-parametric **Mann-Whitney U**, **2-sample Kolmogorov-Smirnov**, and **Welch's $t$-test**.
  - **Cliff's $\delta$** (with Romano magnitude bands) and pooled **Cohen's $d$** ($\text{ddof}=1$).
  - **Holm-Bonferroni** family-wise error rate adjustment across multi-metric comparisons.
- **Flow Correlation (`correlation.py`):** Pearson (with Fisher-$z$ CI), Spearman (bootstrap CI), lag-recovering normalized cross-correlation over $\pm L$ windows with permutation/surrogate significance, and Dynamic Time Warping (DTW).

### Machine Learning Anti-Leakage Rules (`fingerprinting.py`)
1. Every ML classifier (combined **k-Fingerprinting + CUMUL** Random Forest) is paired with non-ML baselines (chance baseline, majority class).
2. Datasets are split strictly by **independent session / page visit** *before* any feature scaling or selection — never split by packet.
3. Train/CV/test splits are SHA-256 hashed and stored; test sets are evaluated once per reported result.
4. Open-world evaluations report base-rate-adjusted precision alongside accuracy, macro P/R/F1, FPR, and confusion matrices.
5. No opaque "anonymity score" — all composite indicators expose explicit documented formulas.

---

## 10. Complete Experiment Catalogue (S01–S30)

All 30 scenarios ship as versioned YAML templates under `experiments/scenarios/SNN-<slug>.yaml`.
**Prerequisite Codes:** `L` = Loopback Tor · `N` = Namespaced (`labd` + `NET_ADMIN`/`SYS_ADMIN`) · `C` = Capture (`NET_RAW`) · `PT` = Pluggable Transport (`obfs4`) · `SIM` = Simulation Model.

### Experiment Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Validated : validate()
    Validated --> Preflight : run()
    Preflight --> Refused : isolation / permission / resource check failed
    Preflight --> Deploying : 7-gate preflight PASS
    Deploying --> Running
    Running --> Running : phase transition (baseline → attack → defence)
    Running --> Stopping : stop() / completion / watchdog / panic
    Stopping --> CleaningUp
    CleaningUp --> Completed
    CleaningUp --> CompletedWithCleanupErrors
    Refused --> Draft
```

### Normal Operation (S01–S05)

| ID | Scenario | Prereq | Key Measurements |
|---|---|---|---|
| **S01** | Private Tor network initialization | `L` | Time to first consensus, per-client bootstrap time, flags assigned vs. requested |
| **S02** | Circuit construction | `L` | Build-time distribution (`CIRC`), failure rate & reasons, hop-role distribution |
| **S03** | Circuit monitoring | `L` | Circuit lifetime, `MaxCircuitDirtiness` rotation, reuse, guard stability |
| **S04** | Multiple-client traffic | `L` (`N`) | Per-client goodput/TTFB, relay BW, Jain fairness index |
| **S05** | Onion-service availability | `L` | Descriptor publish/fetch times, time-to-connect, intro/rend points, success rate |

### Network Conditions (S06–S12)

| ID | Scenario | Prereq | Key Measurements |
|---|---|---|---|
| **S06** | High latency (50/150/300 ms) | `N` | RTT, TTFB, circuit build time, `BUILDTIMEOUT_SET` adaptation |
| **S07** | Variable jitter (10–100 ms normal/pareto) | `N` | RFC 3550 jitter, TCP retransmissions, throughput, TTFB variance, reorder side-effects |
| **S08** | Bandwidth restriction (`tbf` 0.5/2/10 Mbit/s) | `N` | Goodput, queueing delay, Tor `BW` |
| **S09** | Packet loss (0.5–10% random / Gilbert-Elliott) | `N` | Throughput collapse curve, retransmissions, circuit failures |
| **S10** | Network partition (`nftables`) | `N` | Circuit failures, consensus split impact, heal → recovery time |
| **S11** | Relay failure (process kill) | `L`/`N` | Stream failures, affected circuits, rebuild latency |
| **S12** | Circuit recovery under faults | `N` | Censored recovery-time distribution under combined latency/loss + relay failure |

### Adversarial Research (S13–S23)

| ID | Scenario | Prereq | Key Measurements |
|---|---|---|---|
| **S13** | Simulated malicious guard | `L+C` (`N`) | % client circuits traversing guard, client IPs & metadata observed |
| **S14** | Simulated malicious middle | `L+C` | Hop exposure, observable neighbour relays (sees neither client nor destination) |
| **S15** | Simulated malicious exit | `L+C` | Plaintext HTTP vs. TLS share, lab destinations observed |
| **S16** | Multiple-relay adversary (Guard + Exit) | `L+C` | % end-to-end compromised circuits, time-to-first dual-end exposure |
| **S17** | Traffic correlation | `N+C` | Pearson/Spearman/xcorr with CIs, top-$k$ accuracy, ROC/AUC, base-rate precision |
| **S18** | Packet-size analysis | `C` | IP/TCP/TLS size histograms, 2-sample KS tests across conditions |
| **S19** | Timing analysis | `N+C` | Inter-arrival time (IAT) & burst stats under `netem` jitter |
| **S20** | Website fingerprinting (closed/open world) | `L+C` (`N`) | Accuracy, macro P/R/F1, FPR, confusion matrix, chance baseline |
| **S21** | Sybil simulation | `L` + `SIM` | Deployed $k$-relay compromise fraction + Monte-Carlo $P(\text{compromise})$ with CIs |
| **S22** | Selective packet dropping | `N` | Circuit/stream failure rate, TCP retransmissions, client recovery behaviour |
| **S23** | Controlled availability degradation | `L` (`N`) | Bounded flood impact on victim build time, CPU/RSS/FDs under watchdog cap |

### Defensive Research (S24–S30)

| ID | Scenario | Prereq | Key Measurements |
|---|---|---|---|
| **S24** | Compromised-node isolation | `N` / `L` | Time to exclusion (network vs. authority rejection), transient circuit failures |
| **S25** | Traffic padding comparison | `L+C` | $\Delta$ attack metric, bandwidth overhead, latency cost (CIRCPAD + ONYX cover) |
| **S26** | Traffic shaping comparison (`tbf`/`htb`) | `N+C` | $\Delta$ timing-feature utility vs. goodput penalty |
| **S27** | Bridge configuration comparison | `N+C+PT` | Plain vs. `obfs4` vs. WebTunnel bootstrap time, overhead, size/timing signatures |
| **S28** | Anomaly detection | `L`/`N` | TP/FP/TN/FN, precision/recall/F1, detection latency against lab ground truth |
| **S29** | Attack-vs-defence comparison | Pair-dep | Phased baseline/attack/attack+defence/defence-only $\times R$ reps, effect sizes & CIs |
| **S30** | Network recovery comparison | `N` | Recovery-time distributions & availability % across restart/bridge/isolation policies |

---

## 11. 18-Section Reproducible Research Reports

Every report exported via `POST /api/v1/reports` (PDF via ReportLab + Matplotlib, JSON validated against `REPORT_JSON_SCHEMA`, CSV validated against 23 canonical columns, plus downloadable SHA-256 verified PCAP bundle `.zip`) strictly conforms to all **18 provenance-grouped sections** (`backend/app/reporting/schema.py`):

| # | Section Title | Provenance Group | # | Section Title | Provenance Group |
|---:|---|---|---:|---|---|
| **1** | Title & Executive Provenance Summary | `METADATA` | **10** | Defence Configuration & Audit | `REAL` |
| **2** | Experiment Identification & Reproducibility | `METADATA` | **11** | Methodology & Measurement Protocol | `METADATA` |
| **3** | Objective & Hypothesis | `METADATA` | **12** | Observations (Event Timeline Excerpt) | `REAL` |
| **4** | Topology (Diagram & Table) | `REAL` | **13** | Packet-Analysis Findings & PCAP Artefacts | `REAL` |
| **5** | Infrastructure & Environment Snapshot | `REAL` | **14** | Performance Measurements | `REAL` |
| **6** | Tor Configuration & Deviations from Defaults | `REAL` | **15** | Statistical Results (CIs, Effect Sizes, $n$) | `INFERRED` |
| **7** | Network Conditions per Phase | `REAL` | **16** | Figures & Visual Evidence | `INFERRED` |
| **8** | Adversary Model & Visibility Scope | `SIMULATED` | **17** | Validity & Limitations | `METADATA` |
| **9** | Attack Scenario Execution | `SIMULATED` | **18** | Conclusions | `INFERRED` |

---

## 12. Frontend Command Center & Telemetry Wall SOC View

Built with React, TypeScript, Tailwind CSS, Zustand (11 domain stores + `labMutationBus` for instant post-mutation diff synchronization), React Flow, Recharts, and React Three Fiber.

### All 18 Workspace Modules (`frontend/src/components/navigation.ts`)

| Group | Module | Key Capabilities |
|---|---|---|
| **Core & Topology** | **Overview** | Control-plane health, host CPU/RAM gauges, capability matrix, provenance scope |
| | **Network Architect** | 2D drag-and-drop React Flow canvas, Tor role palette, L3/Tor validator, `409` optimistic locking, JSON/YAML export/import |
| | **Globe Mode** | 3D R3F Earth with **5 themes** (default: **Obsidian Monochrome**), Natural Earth borders, subsea cables, orbital rings, 3D attack/defence VFX, Arc & Node Inspectors, Live Command Dock, **Zen Presentation Mode (`P`)**, **14-Stage Viva Teleprompter**, persistent draggable **PiP Mini-Globe** |
| | **Telemetry Wall** *(SOC View)* | Read-only live SOC dashboard synchronizing KPIs, baseline diffing, country/ASN/protocol mix, top circuits, submarine cable/satellite status, and 50/50 split-view alongside the 3D Globe |
| **Tor & Protocols** | **Tor Infrastructure** | Private `TestingTorNetwork` deployment, consensus viewer, daemon status, `torrc` security audit |
| | **Circuit Explorer** | Live `CIRC` lifecycle, hop flags, stream attachment, v3 onion intro/rend roles, Onion-Peel X-Ray |
| | **Protocol Laboratory** | Offline Lab-CA PKI, WebTunnel planner, transport capability matrix, bridge-line validation |
| | **Tunnel Observatory** | Live bridge/PT channel telemetry, ORCONN states, SOCKS probes, interactive tunnel attack suite |
| **Security Labs** | **Attack Laboratory** | S13–S23 execution, cross-transport DPI/WF resilience diagnostics, multi-country outage impact modeling |
| | **Defence Laboratory** | S24–S30 controls, config drift auditor, S29 attack-vs-defence statistical comparisons with CIs |
| | **Adversary Console** | Adversary Model Engine profile editor & vantage-point visibility verification |
| **Packet & Analytics** | **Packet Intelligence** | Live `.pcapng` capture control, TShark flow/packet tables, size histograms, clock-synced event timeline |
| | **Traffic Research** | Correlation suite, session-disjoint Website Fingerprinting ML, anomaly detection, reproducibility verification |
| | **Performance Laboratory** | Kernel `tc netem/tbf` shaping, `nftables` partitions, active RTT/jitter/goodput/Tor probes, live charts |
| **Operations** | **Experiment Builder** | S01–S30 catalogue browser, multi-phase YAML editor, seeded repetition scheduler, viva-ready run comparisons |
| | **Event Timeline** | Centralized monotonic `seq`-ordered event stream across all subsystems with filtering |
| | **Reports** | 18-section provenance-grouped PDF/JSON/CSV generator & SHA-256 PCAP bundle downloader |
| | **Settings** | Persistent Operator Token unlock/auto-unlock & rotation, resource profiles (`Lightweight`/`Research`/`Advanced`), diagnostics |

---

## 13. Database Schema (25 Tables) & REST/WS API Surface (185 Endpoints)

### Database Schema (`backend/app/database/models.py` — 25 Tables)

| Domain | Tables |
|---|---|
| **Core & Ops (4)** | `events`, `audit_log`, `background_jobs`, `system_settings` |
| **Topology & Runtime (7)** | `topologies`, `nodes`, `links`, `topology_revisions`, `deployments`, `node_runtime`, `measurements` |
| **Tor & Captures (3)** | `circuits`, `streams`, `captures` |
| **Attack & Defence (4)** | `adversary_profiles`, `attacks`, `defences`, `defence_comparisons` |
| **Research, Experiments & Reports (7)** | `analysis_jobs`, `analysis_results`, `experiments`, `experiment_versions`, `runs`, `experiment_comparisons`, `reports` |

> [!note]- Complete REST & WebSocket API Inventory — 185 Endpoints Across 15 Routers (Click to Expand)
> All REST routes are mounted under `/api/v1`, plus the WebSocket replay hub at `WS /api/v1/ws?since_seq=N`.
> - **Geo-Infrastructure (`/geo` — 32 endpoints):** `GET /state`, `GET /countries`, `GET /cables/geojson`, `POST /topologies/build`, `PATCH /topologies/{id}/nodes/{node_id}/country`, `POST /topologies/{id}/apply-physics`, `POST /cables/{id}/toggle`, `POST /satellites/{id}/toggle`, `POST /satellites/shell/{shell}/toggle`, `POST /nodes/{id}/transport`, `POST /censorship/{cc}`, `POST /censorship/{cc}/bypass`, `POST /conflux/enable|disable`, `POST /command`, `POST /command/clear`, `POST /bgp/hijack|raptor|clear`, `POST /rpki/toggle`, `POST /onion-pow/flood|defense`, `POST /circuit-padding/toggle`, `GET /circuits/xray`, `POST /research-bundle/export`, `GET /research-bundle/{id}/download`, `GET /live-world`, `POST /live-world/toggle`, `POST /agency/profile|operation`, `GET /impact`, `POST /reset`
> - **Experiments & Runs (27 endpoints):** `GET /catalogue/scenarios[/{ref}]`, `GET|POST /experiments`, `GET /experiments/showcase`, `POST /experiments/showcase/{id}/run`, `POST /experiments/from-template|import`, `GET|PUT|DELETE /experiments/{id}`, `POST /experiments/{id}/duplicate|validate|runs`, `GET /experiments/{id}/versions[/{v}]`, `GET /experiments/{id}/export`, `GET /runs[/{id}]`, `POST /runs/{id}/stop|rerun`, `GET /runs/{id}/measurements|events|playback`, `GET|POST /comparisons`, `GET /comparisons/{id}`
> - **Topologies (`/topologies` — 18 endpoints):** CRUD on topologies, nodes, links; `POST /import`, `POST /{id}/validate|revisions|duplicate`, `GET /{id}/revisions[/{rev}]`, `GET /{id}/export`
> - **Attacks & Adversaries (14 endpoints):** CRUD on `/adversary-profiles`, `POST /adversary-profiles/{id}/visibility-check`, `GET /adversary-profiles/{id}/observations`, `GET /attacks/catalogue|watchdog`, `GET|POST /attacks`, `GET /attacks/{id}`, `POST /attacks/{id}/stop`, `POST /models/sybil`
> - **Tor (`/tor` — 13 endpoints):** `GET /installation`, `POST /presets/{id}`, `GET /nodes/{id}/status|torrc|raw-circuit-status`, `POST /nodes/{id}/newnym`, `GET|POST /circuits`, `GET /circuits/{id}`, `GET /streams`, `GET /consensus`, `POST /probes/socks`, `GET /tunnels`
> - **Captures (`/captures` — 12 endpoints):** `POST /validate-filter`, `POST|GET /`, `POST /import`, `GET|DELETE /{id}`, `POST /{id}/stop`, `GET /{id}/download|summary|flows|packets|timeline`
> - **Protocols & Tunnels (`/protocols` — 11 endpoints):** `GET /transports|options`, `POST /validate-options|validate-bridge-line|audit-torrc|webtunnel/plan|apply`, `GET /tunnels/state`, `POST /tunnels/action|attack`, `POST /tunnels/attack/{id}/stop`
> - **Defences (`/defences` — 10 endpoints):** `GET /catalogue|health`, `POST /config-audit`, `GET|POST /comparisons`, `GET /comparisons/{id}`, `GET|POST /`, `GET /{id}`, `POST /{id}/deactivate`
> - **System (`/system` — 9 endpoints):** `GET /health|capabilities|resources|environment|diagnostics|labd`, `PUT /profile`, `POST /labd/self-test|panic`
> - **Deployments (`/deployments` — 7 endpoints):** `GET|POST /`, `POST /preflight`, `GET /{id}`, `POST /{id}/stop`, `GET /{id}/nodes`, `POST /{id}/nodes/{node_id}/restart`
> - **Emulation (`/emulation` — 7 endpoints):** `GET /state`, `PUT|DELETE /links/{id}/conditions`, `POST /partitions`, `DELETE /partitions/{id}`, `POST /nodes/{id}/fail|recover`
> - **Research Analysis (`/analysis` — 7 endpoints):** `GET /datasets`, `POST|GET /jobs`, `GET /jobs/{id}`, `GET /results[/{id}]`, `POST /results/{id}/reproduce`
> - **Traffic & Probes (`/traffic` — 7 endpoints):** `POST /probes`, `POST /probes/baseline`, `POST|GET /generators`, `DELETE /generators/{id}`, `GET /measurements|interface-counters`
> - **Reports (`/reports` — 6 endpoints):** `POST|GET /`, `GET|DELETE /{id}`, `GET /{id}/download|pcap-bundle`
> - **Auth (`/auth` — 4 endpoints):** `GET /status`, `POST /exchange|rotate|logout`
> - **Events (`/events` — 1 endpoint):** `GET /`

---

## 14. Security Model, Hardening Audit & Performance Profiling

### 5-Layer Defense-in-Depth Isolation Model

```mermaid
flowchart TD
    L1["Layer 1 — Configuration\nTestingTorNetwork 1 · Lab-Only DirAuthority · ExitPolicy ⊆ 10.66.0.0/16"] --> L2
    L2["Layer 2 — Network\nNamespaces without default route · Core bridge without uplink · nftables egress lockdown"] --> L3
    L3["Layer 3 — Privilege\nUnprivileged backend (cap_drop ALL) · labd closed 42-method RPC · capdrop_exec children"] --> L4
    L4["Layer 4 — Resource Governance\nProfile caps (12 / 30 / 60 Tor procs) · Capture quotas · Attack limits · CPU/RAM watchdog"] --> L5
    L5["Layer 5 — Procedural Hygiene\n7-gate preflight + containment probe · Audit log · labd journal · Emergency Panic"]
```

### Resource Governance Profiles

| Limit | Lightweight | Research | Advanced |
|---|---:|---:|---:|
| Max Tor processes | 12 | 30 | 60 |
| Max concurrent deployments | 1 | 1 | 3 |
| Max capture size (per-file / total) | 512 MB / 5 GB | 2 GB / 20 GB | 4 GB / 50 GB |
| Max attack connections / rate | 500 / 50 s⁻¹ | 2,000 / 200 s⁻¹ | 10,000 / 1,000 s⁻¹ |
| Watchdog emergency cutoff | Host CPU > 90% for 30 s or Free RAM < 1 GB | Same | Same |

### Security Hardening Audit (Phase 13 + CI CodeQL)
- **Dependency Audits:** `pip-audit` = **`0` vulnerabilities**; `npm audit` = **`0` vulnerabilities** (after upgrading Vite 8.4.3 / Vitest 5.1.2).
- **Zero Dangerous Sinks:** `0` occurrences of `shell=True`, `yaml.load()`, `eval()`, `exec()`, `pickle`, `os.system()`, `dangerouslySetInnerHTML`, or `innerHTML` across the entire repo.
- **API & Browser Defense:** Strict loopback binding (`127.0.0.1`), `TrustedHostMiddleware`, strict CORS, 256-bit `0600` bootstrap token with live rotation (`POST /api/v1/auth/rotate`), `HttpOnly; SameSite=Strict` cookie + `X-ONYX-CSRF`, defensive security headers (`nosniff`, `X-Frame-Options: DENY`, `Permissions-Policy`, `Cache-Control: no-store` on `/auth/*`, strict Nginx CSP).
- **Fuzz & Regression Coverage:** Hypothesis fuzz tests confirm arbitrary `labd` RPC methods/payloads are rejected; `400`/`401`/`403`/`413`/`422` security boundaries are covered by automated tests.
- **Open High / Medium Findings:** **`0` Critical · `0` High · `0` Medium**.

### Performance Profiling Benchmarks (`scripts/profile_performance.py`)

| Workload | Measured Performance | Budget Target | Headroom |
|---|---|---|---|
| EventBus + SQLite WAL (`300` persisted events) | `469.8–556.2 events/s` (`p95: 2.93–3.72 ms`) | `p95 < 25 ms` | **6.7×** |
| Stats + 400-bin XCorr + 1,000-resample Bootstrap + DTW | **`287.54 ms`** | `< 1,500 ms` | **5.2×** |
| Website Fingerprinting ML (120 sessions, kFP+CUMUL RF + 3-fold CV + 5-repeat perm importance) | **`807.83 ms`** *(optimized from `4,568 ms` — **5.65× speedup** via batched `clf.predict()`)* | `< 3,000 ms` | **3.7×** |
| Real Tor PCAPNG Dissection + PyArrow Parquet (248 pkts) | **`339.39 ms`** (`95.5%` external `tshark` I/O) | `< 2,500 ms` | **7.4×** |
| 18-Section ReportLab PDF Render | **`40.52 ms`** | `< 2,000 ms` | **49×** |
| Frontend Production Build (Vite 8 / Rolldown, 2,796 modules) | **`1.03 s`** (`three` gzip `236 kB`, `recharts` `178 kB`) | `< 10 s` | **PASS** |

- **Rust Extension Decision:** Formally **`DEFER_RUST_STAY_PYTHON_C_EXTENSIONS`** — every hot path clears its interactive budget by **3.7×–49×** via NumPy/SciPy/Cython/PyArrow/SQLite C extensions.

---

## 15. Deployment, Operations, CI/CD & Verification Runbook

### Default Ports & Runtime Paths

| Component | Native Linux | Docker Compose | Notes |
|---|---|---|---|
| **Frontend UI** | `127.0.0.1:5173` (Vite) | `127.0.0.1:8080` (Nginx) | Strict loopback binding |
| **Backend API + WS** | `127.0.0.1:8000` | `127.0.0.1:8000` | OpenAPI docs at `/docs` |
| **Lab Daemon (`onyx-labd`)** | `$ONYX_RUNTIME_DIR/labd.sock` | Shared volume `onyx-run` / `onyx-lab` | Optional (`--profile netlab`) |

### Quick-Start Commands

```bash
# Option A — Native Linux
./scripts/setup_native.sh
cd backend && source .venv/bin/activate && uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
cd frontend && npm run dev

# Option B — Docker Compose (Full Kernel Netlab)
cp .env.example .env
docker compose --profile netlab up -d --build --wait
docker exec onyx-backend-1 cat /run/onyx/api-token

# Emergency Stop (even if backend is unresponsive)
python -m app.cli panic
# or: sudo ./scripts/onyx-labd.sh panic
```

### Verification Lock (`Makefile`) & CI/CD

| Target / Workflow | Checks Executed |
|---|---|
| `make verify-native` | `./scripts/gen_types.sh --check`, `ruff`, `mypy`, `pytest` (121 tests), `tsc --noEmit`, `eslint`, `check_no_fake_data.py`, `vitest` (68 tests), `vite build` |
| `make verify-docker` | Boots `docker compose --profile netlab` and executes live `verify_phase14.py` through `verify_phase18.py` |
| `make verify-clean` | Runs `scripts/verify_clean_state.py` asserting `0` leaked `onyx-*` namespaces, `0` `ox*` links, `0` orphan Tor PIDs, `labd clean=True`, HTTP `200` on built assets |
| `make verify-all` | Full end-to-end lock (`verify-native` + `verify-docker` + `verify-clean`) |
| **GitHub Actions** | `.github/workflows/ci.yml` (Backend Python 3.11 + Frontend Node 20), `.github/workflows/codeql.yml` (SAST), `.github/dependabot.yml` |

> [!tip] 30-Second Zero-Terminal Live Demo Setup
> 1. Run `docker compose --profile netlab up -d --wait` and copy token from `docker exec onyx-backend-1 cat /run/onyx/api-token`.
> 2. Open `http://127.0.0.1:8080` → **Settings → Operator Session & Token**, paste token with **"Remember & Auto-Unlock on Load"** checked → **Save & Unlock**.
> 3. Refresh (`F5`) to confirm auto-unlock. Open **Globe Mode**, verify **Topology Source: Default Demo** (OFF), and press **`P`** for **Zen Presentation Mode**.
> 4. Run **Guided Mode** (`Prev` / `Replay` / `Next`) or **Auto-Play** (`15s` / `25s` / `35s`).

---

## 16. Phase 1–18 Engineering History & Final Polish

| Phase | Domain | Core Verified Deliverables |
|---|---|---|
| **P1** | Foundation | FastAPI factory, SQLite WAL + Alembic, typed `EventBus` + WS replay, `/system/*`, `0600` token, POSIX runtime guard |
| **P2** | Dual Deployment | Multi-stage Dockerfiles, `docker-compose.yml` (`--profile netlab`), Nginx proxy, native setup script |
| **P3** | Frontend Shell | Multi-section AppShell, `REAL`/`SIMULATED`/`INFERRED` badges, WS reconnect banner, Emergency Panic, `check_no_fake_data.py` |
| **P4** | Network Architect | Versioned topologies (`409` optimistic concurrency), immutable revisions, React Flow canvas, validator, JSON/YAML import/export |
| **P5** | 3D Globe Mode | React Three Fiber globe, offline Natural Earth borders, LOD/instanced glyphs, live Architect↔Globe sync |
| **P6** | Tor Infrastructure | Native private `TestingTorNetwork`, `torrc` audit, Stem ControlSocket supervisor, live circuits/streams, v3 onion services |
| **P7** | Kernel Simulation | Privileged `onyx-labd` RPC daemon, `onyx-*` namespaces, veth links, `tc netem/tbf`, `nftables` partitions, `onyx_probe`, panic cleanup |
| **P8** | Packet Intelligence | Per-namespace `dumpcap`/`tcpdump` ring buffers, TShark dissection, Parquet cache, IP/TCP/TLS histograms, PCAPNG import/export |
| **P9** | Attack Laboratory | Adversary Model Engine with visibility checks, S13/S16/S17/S20/S21/S22/S23, selective drop, watchdog caps, Sybil |
| **P10** | Defence Laboratory | S24 isolation, S25 cover traffic & padding, S26 kernel shaping, config drift auditor, attack-vs-defence comparisons |
| **P11** | Research Engine | SciPy Mann-Whitney U, Cliff's $\delta$, bootstrap 95% CIs, Holm-Bonferroni, lag-recovering correlation, session-disjoint WF ML |
| **P12** | Experiments & Reports | Experiment Builder, S01–S30 YAML catalogue, seeded multi-rep scheduler, playback, 18-section PDF/CSV/JSON + PCAP bundle |
| **P13** | Polish & Security | `cProfile` profiling (5.65× WF speedup), threat-model audit (0 vulns, CSP, chunked uploads, token rotation), offline Lab-CA WebTunnel |
| **P14** | Geo-Infrastructure | 5 Globe themes (**Obsidian Monochrome**), 47 countries + 5/9/14-Eyes, ~200 km/ms fiber RTT, subsea cables, LEO/MEO/GEO satellites, `nftables` DPI + WebTunnel bypass, Conflux Prop. 329, Live Command Dock |
| **P15** | BGP/RAPTOR & PiP | Real `onyx-labd` Linux policy routing (`table 166`) + asymmetric RAPTOR TCP ACK diversion, RFC 6811 RPKI/ROV + Counter-RAPTOR, draggable PiP Mini-Globe & 50/50 split-view |
| **P16** | Equi-X PoW DoS | Real Tor v3 `HiddenServicePoWDefensesEnabled 1` + `HiddenServiceEnableIntroDoSDefense` (`tor --verify-config` & `SIGNAL RELOAD`), 3D flood swarm vs. Equi-X shield VFX |
| **P17** | Final Capstone | Adaptive Circuit Padding State Machine (CIRCPAD), 3-Layer Onion-Peel X-Ray, One-Click Wireshark + Jupyter Research Bundle `.zip`, `make verify-all` lock |
| **P18** | Global Wrap-Up & Viva | Persistent Operator Token, opt-in **Live World Mode** (Onionoo, default OFF), 1..N multi-country scaling, 5 Agency Tradecraft Ops, **14-Stage Viva Showcase**, Zen Mode (`P`), Teleprompter |
| **Post-P18** | SOC, CI & Submission | **Telemetry Wall SOC View** + `labMutationBus` post-mutation diff sync, Interactive Tunnel Attack Suite, Run Comparisons readability upgrade, CodeQL & Dependabot, Obsidian banner/screenshots, final report/slides/demo videos |

---

## 17. 14-Stage Master Viva Teleprompter & Professor Q&A

Each stage corresponds to the live guided showcase inside ONYX's **Globe Mode** (`VivaShowcaseBar.tsx`).

### Stage 1 — Multi-Country Kernel Namespace Topology
- **Spoken Script:** *"Here we are seeing ONYX dynamically construct a multi-country Tor laboratory spanning eight nations across every major continent: Russia, China, Australia, Brazil, Argentina, Germany, Singapore, and the United States. Every client, bridge, guard, middle, exit, and onion service node is assigned a realistic Autonomous System number, geographic landing coordinates, and intelligence jurisdiction tag. Under the hood, ONYX isolates each node inside its own Linux network namespace on our private RFC 1918 laboratory subnet so no experimental traffic ever leaks onto the public Internet."*
- **Telemetry Delta:** Baseline → 17+ scaled nodes across 8 nations (`RU, CN, AU, BR, AR, DE, SG, US`).
- **Under the Hood:** `POST /api/v1/geo/topologies/build`, `onyx-*` netns, `10.66.0.0/16` + `nftables` containment.
> [!question]- Q: Does ONYX ever connect to the real public Tor network when scaling multi-country nodes?
> **A:** Never. Every deployed Tor daemon uses `TestingTorNetwork 1` with private `DirAuthority` keys generated inside the isolated runtime directory, and `onyx-labd` enforces strict RFC 1918 containment so zero packets leave the local host.

### Stage 2 — Great-Circle Fiber Distance Physics & Kernel `tc netem` Latency Shaping
- **Spoken Script:** *"Here we are seeing ONYX calculate real great-circle and submarine-cable optical distances between every pair of countries on the globe. Because light travels through silica glass fiber at roughly 200 kilometers per millisecond, a hop from Sao Paulo to Frankfurt or Sydney to Ashburn naturally incurs distinct propagation delay and jitter. Instead of faking numbers in the UI, ONYX pushes those exact millisecond delays straight into the Linux kernel using `tc netem` on each namespace's virtual Ethernet interface."*
- **Telemetry Delta:** `0 ms` loopback → realistic multi-continental fiber RTT (`~200 km/ms` + corridor jitter).
- **Under the Hood:** `POST /api/v1/geo/topologies/{id}/apply-physics`, haversine + corridor multiplier, `tc qdisc replace dev ox* root netem delay ...`.
> [!question]- Q: Why is optical fiber latency ~200 km/ms instead of the 300 km/ms vacuum speed of light?
> **A:** Single-mode silica fiber has a refractive index around `1.47`, slowing light to ~204,000 km/s (~200 km/ms), and subsea cables route along ocean-floor corridors rather than straight geodesics.

### Stage 3 — 3-Layer Onion Cryptography & Live Circuit Peel X-Ray
- **Spoken Script:** *"Here we are seeing the cryptographic heart of Tor visualized through ONYX's interactive 3-Layer Onion-Peel X-Ray. Every fixed 512-byte Tor cell leaves the client wrapped in three nested symmetric encryption layers negotiated via the ntor and ntorv3 Curve25519 handshakes. As the packet crosses the Guard, Middle, and Exit relays, each hop peels exactly one layer using its ephemeral 32-bit Circuit ID—so the Guard knows who the client is, the Exit sees the destination, and no single relay ever knows both."*
- **Telemetry Delta:** Opaque TLS stream → 3 inspected cryptographic layers (`Layer 3 Guard → Layer 2 Middle → Layer 1 Exit`) with per-hop `CircID`, cipher envelope, RTT, and 512-byte cell throughput.
- **Under the Hood:** `GET /api/v1/geo/circuits/xray`, ephemeral 32-bit `CircID`, `TLS 1.3 + AES-128-CTR / ntorv3 + SHA3-256`, 514-byte Link v4 cell framing.
> [!question]- Q: Why does Tor pad all relay traffic into fixed 512-byte cells?
> **A:** Fixed-size cells prevent trivial packet-length correlation across hops, forcing adversaries to rely on subtler inter-packet timing bursts or volume fingerprinting.

### Stage 4 — Conflux Multipath Traffic Splitting (Proposal 329)
- **Spoken Script:** *"Here we are seeing Tor's Proposal 329 Conflux multipath engine splitting a single logical stream across two geographically disjoint 3-hop circuits simultaneously. Notice how Leg A and Leg B traverse completely separate Guard and Middle relays before recombining at the Exit, eliminating single-path bandwidth bottlenecks. Not only does Conflux deliver a measurable aggregate throughput gain, it also fragments packet-timing bursts across distinct subsea corridors, complicating passive single-link observation."*
- **Telemetry Delta:** Single leg goodput → Dual disjoint legs (`Leg A` + `Leg B`) with `+40%–85%` aggregate throughput gain.
- **Under the Hood:** `POST /api/v1/geo/conflux/enable`, hop-disjoint circuit pairing, low-RTT cell scheduling & dual-color 3D globe arcs.
> [!question]- Q: How does Conflux prevent out-of-order TCP stalls when Leg A and Leg B have different latencies?
> **A:** Proposal 329 uses sequence-numbered `CONFLUX_LINK`/`CONFLUX_SWITCH` cells with an RTT-aware low-RTT scheduler and bounded reassembly queue at the Client and Exit endpoints.

### Stage 5 — Subsea Cable Physical Severing & Automatic Circuit Failover
- **Spoken Script:** *"Here we are seeing what happens when a ship anchor or sabotage physically severs the MAREA transatlantic submarine cable mid-transmission. ONYX immediately injects 100% packet loss via Linux `tc netem` on every circuit traversing that cable corridor and pans the camera straight to the ocean-floor break. Within moments, the lab detects the severed path and automatically fails circuits over to alternate intact subsea cables or orbiting satellite links, trading extra milliseconds of RTT for continuous availability."*
- **Telemetry Delta:** MAREA Operational (`0%` loss) → MAREA Severed (`100%` loss) → Failover intact corridor / satellite active.
- **Under the Hood:** `POST /api/v1/geo/cables/marea/toggle`, `tc netem loss 100%`, automatic path recalculation & `geo.circuit_failover` event.
> [!question]- Q: Does Tor natively understand submarine cables?
> **A:** No — Tor operates at Layer 4/7 over TCP/TLS; when a Layer-1 cable cut induces BGP reconvergence or TCP timeouts, Tor's circuit-build timeout and ORConn keepalives close stalled circuits and rebuild over surviving paths.

### Stage 6 — Subsea Cable Passive Tapping ("Upstream" Agency Correlation) vs. Disjoint/Satellite Mitigation
- **Spoken Script:** *"Here we are seeing an intelligence agency 'Upstream' passive collection scenario where optical fiber splitters tap submarine cable landing stations. Even when every single Tor relay in our circuit is completely honest, observing both the client ingress leg and the exit egress leg on tapped cables yields over 94% timing correlation confidence. When we engage ONYX's Disjoint and LEO Satellite Mitigation, the ingress leg lifts off the tapped submarine corridor onto an orbital hop—breaking dual-end visibility and collapsing correlation confidence down to roughly 11%."*
- **Telemetry Delta:** Dual-End Upstream Correlation `94.2%` → `11.4%` after Disjoint/LEO routing.
- **Under the Hood:** `POST /api/v1/geo/agency/profile` (`five_eyes`), `POST /api/v1/geo/agency/operation` (`subsea_tap: attack → mitigate`), ingress switch to `leo_satellite`.
> [!question]- Q: Why can passive subsea tapping deanonymize Tor without breaking AES or Curve25519?
> **A:** Tor is a low-latency anonymity network; an observer watching both ingress and egress ends can match encrypted inter-packet timing bursts and byte volumes purely from metadata without decrypting payloads.

### Stage 7 — LEO/MEO/GEO Satellite Switching & Jamming/Spoofing Hijack vs. Multi-Path Failover
- **Spoken Script:** *"Here we are seeing ONYX's orbital constellation simulator contrasting Low, Medium, and Geostationary Earth Orbit relay physics—from 30 milliseconds in LEO up to nearly 600 milliseconds in GEO. Next, an adversary launches RF uplink jamming and orbital signal spoofing against our active LEO satellite, driving packet loss past 74% and injecting massive handover latency. Activating Authenticated Multi-Constellation and Subsea Failover immediately evacuates the jammed orbital link back to verified terrestrial subsea fiber, restoring near-zero packet loss."*
- **Telemetry Delta:** Orbital Packet Loss `74.5%` / `+168 ms` jitter → `0.2%` loss / `+14 ms` after authenticated failover.
- **Under the Hood:** `POST /api/v1/geo/agency/operation` (`satellite_jam_spoof: attack → mitigate`), real `tc netem` loss/jitter injection on client namespace uplink, failover to `subsea_fiber`.
> [!question]- Q: How do LEO satellites compare to subsea fiber for Tor latency and security?
> **A:** LEO (~550 km) achieves competitive 25–45 ms RTT and can bypass local terrestrial ISPs or tapped coastal landing stations, at the cost of periodic handover jitter (~5–7 ms) and susceptibility to RF jamming or rogue ground gateways.

### Stage 8 — Countrywide National DPI Censorship (China/Russia) & WebTunnel HTTPS-Bridge Bypass
- **Spoken Script:** *"Here we are seeing a Sovereign National Deep Packet Inspection firewall engage on our client nation, actively blocking standard Tor TLS handshakes, directory authorities, and even obfs4 bridges. In the live kernel, `onyx-labd` installs real `nftables` firewall rules that drop all standard Tor ORPort traffic leaving the censored client namespace. When we switch the client onto a WebTunnel HTTPS bridge, Tor wraps its stream inside an indistinguishable HTTP/2 Upgrade over TLS 1.3 on port 443—piercing the national censor cleanly as shown by the emerald bypass arc."*
- **Telemetry Delta:** Standard Tor & `obfs4` `BLOCKED` → `PIERCED via WEBTUNNEL` (`effective_blocked: false`).
- **Under the Hood:** `POST /api/v1/geo/censorship/{CC}` (`active_probing_obfs4_block` via `labd` `nftables`), `POST /api/v1/geo/censorship/{CC}/bypass` (`webtunnel`).
> [!question]- Q: Why is WebTunnel harder for a state DPI censor to block than traditional obfs4 bridges?
> **A:** `obfs4` looks like high-entropy random bytes that modern entropy-based censors flag and drop, whereas WebTunnel mimics genuine HTTPS traffic hosted behind standard reverse proxies with valid TLS 1.3 handshakes and secret URL paths.

### Stage 9 — Attack: End-to-End Timing Correlation & Website Fingerprinting Probe
- **Spoken Script:** *"Here we are seeing two classic traffic-analysis attacks run against our live multi-country circuits: End-to-End Timing Correlation and Client-Uplink Website Fingerprinting. The crimson correlation beam highlights how a global observer aligns burst patterns between Guard and Exit, while the concentric waves at the client uplink show a Website Fingerprinting classifier achieving over 91% recall on undefended traffic. Importantly, ONYX enforces strict session-disjoint train/test splits and chance baselines in our Research Engine so every reported attack accuracy score is statistically honest."*
- **Telemetry Delta:** Chance baseline `10%` → Undefended WF Recall `~91.4%` + active Guard↔Exit correlation beam.
- **Under the Hood:** `POST /api/v1/geo/command` (`timing_correlation` S16/S17 + `website_fingerprinting` S20).
> [!question]- Q: What is the threat-model difference between Website Fingerprinting and End-to-End Timing Correlation?
> **A:** Website Fingerprinting requires only a single local passive observer between Client and Entry Guard (e.g., an ISP), whereas End-to-End Timing Correlation requires visibility at both circuit ingress and egress simultaneously.

### Stage 10 — Defence: Adaptive Circuit Padding State Machine (WTF-PAD / CIRCPAD) & S25 Cover Traffic
- **Spoken Script:** *"Here we are seeing ONYX's primary traffic-analysis defense engage: Tor's Adaptive Circuit Padding State Machine (CIRCPAD / Interspace) combined with S25 Cover Traffic. Watch the state machine transition from `IDLE` to `BURST_OBSERVED` to `GAP_INJECTION`, negotiating `PADDING_NEGOTIATE` frames and injecting `RELAY_DROP` decoy cells into suspicious inter-packet silence gaps. For roughly 30 to 36 percent bandwidth overhead, Website Fingerprinting classifier recall drops sharply from over 91% down toward 31%, backed by Mann-Whitney U significance and large Cliff's delta effect size."*
- **Telemetry Delta:** WF/HS Recall `91.4% → ~31.0%` ($p < 10^{-4}$, Cliff's $\delta = -0.85$ large), Cell Overhead `+35.5%`.
- **Under the Hood:** `POST /api/v1/geo/circuit-padding/toggle` (`CircuitPadding 1` via ControlSocket `SETCONF`), `s25_cover_traffic`.
> [!question]- Q: Why does adaptive circuit padding outperform naive constant-rate padding?
> **A:** Constant-rate padding demands 200%–400% bandwidth overhead that Tor relays cannot afford, whereas adaptive state machines inject `RELAY_DROP` cells only into statistically revealing inter-packet gaps, slashing classifier recall at ~30–40% overhead.

### Stage 11 — Agency Tradecraft: Active Flow Watermarking vs. S26 Kernel Traffic Shaping
- **Spoken Script:** *"Here we are seeing an active intelligence-agency tradecraft technique called Flow Watermarking, where a tapped or compromised Entry Guard subtly modulates packet release intervals to stamp a binary timing signature onto the stream. At +14.6 dB signal-to-noise ratio, the watermark survives ordinary network jitter and locks onto the matching exit stream with over 96% confidence in seconds. When we engage S26 Kernel Traffic Shaping together with Adaptive Circuit Padding at the Middle hop, token-bucket pacing and injected decoy cells obliterate the timing cadence—crushing watermark SNR down to -7.2 dB."*
- **Telemetry Delta:** Watermark SNR `+14.6 dB → -7.2 dB`; Correlation Lock `96.4% → 10.8%`.
- **Under the Hood:** `POST /api/v1/geo/agency/operation` (`flow_watermark: attack → mitigate`), S26 `tc tbf/netem` shaping + CIRCPAD dampening at Middle hop.
> [!question]- Q: Why is active flow watermarking more dangerous than passive correlation, and how can it be defeated?
> **A:** Active watermarking shrinks observation time and false positives dramatically, but because it intentionally injects unnatural periodic burst delays, intermediate-hop kernel traffic shaping and adaptive padding erase its timing cadence.

### Stage 12 — Guard/Sybil Eclipse + Rogue Exit Tampering vs. S24 Node Isolation & `.onion` Isolation
- **Spoken Script:** *"Here we are seeing two relay-level threats simultaneously: a Guard/Sybil Eclipse trying to dominate circuit entry selection, and a Rogue Agency Exit relay performing SSL-stripping and forged DNS responses at the network edge. Notice the cleartext metadata leak alerts flashing on the Exit relay—because standard web exits decrypt the final Tor layer before forwarding traffic to the destination server. Deploying S24 Node Isolation immediately quarantines the malicious Guard inside an emerald containment shield, while shifting the service onto an End-to-End `.onion` Hidden Service eliminates the Exit relay entirely—reducing cleartext leaks to zero."*
- **Telemetry Delta:** Exit Cleartext/DNS Leaks `7 alerts → 0 alerts`; Compromised Guard `Eclipsed → S24 Isolated & Evacuated`.
- **Under the Hood:** `guard_sybil_eclipse` + `rogue_exit_tamper` mitigated by `s24_node_isolation` + zero-exit `.onion` Rendezvous routing.
> [!question]- Q: Why can a malicious Exit relay never strip encryption from a Tor v3 `.onion` service?
> **A:** `.onion` traffic never leaves the Tor network and never touches an Exit relay; the 56-character v3 address is the service's Ed25519 public identity key, authenticating and encrypting traffic end-to-end through a Rendezvous Point.

### Stage 13 — BGP Prefix Hijack (RAPTOR) vs. RPKI/ROV + Counter-RAPTOR Deflection
- **Spoken Script:** *"Here we are seeing a routing-layer RAPTOR attack where a rogue Autonomous System announces a more-specific `/25` BGP sub-prefix to silently pull our Guard relay traffic off its legitimate fiber path. In ONYX, this isn't merely an animation—`onyx-labd` installs real Linux policy routing in routing table 166 with `nftables` TCP ACK return-path marking so traffic physically bends through the rogue AS on the globe. When we flip ON RPKI Route Origin Validation and Counter-RAPTOR Guard Resilience, the unauthorized `/25` announcement is cryptographically rejected against RFC 6811 ROAs and ONYX automatically evacuates circuits onto hijack-resilient Guards."*
- **Telemetry Delta:** `/25` Sub-Prefix Hijacked (asymmetric RAPTOR detour) → `ROA INVALID / DEFLECTED` + Automated Guard Evacuation.
- **Under the Hood:** `POST /api/v1/geo/bgp/hijack` (`route.apply_bgp_hijack`, Linux table `166`), `POST /api/v1/geo/rpki/toggle` (RFC 6811 ROA validation + Counter-RAPTOR weighting).
> [!question]- Q: Why are asymmetric BGP paths (RAPTOR) particularly dangerous for Tor?
> **A:** Internet routing is inherently asymmetric; even if a rogue AS intercepts only the forward path OR only the TCP ACK return path, observing one direction at both circuit ends is enough to execute timing correlation.

### Stage 14 — Onion Intro-Point DoS & Guard Hunt vs. Equi-X PoW, Vanguards & Research Bundle Export
- **Spoken Script:** *"Here we are seeing our grand finale targeting a Tor v3 Onion Service with both a high-rate Introduction-Point DoS flood and an agency Guard Discovery intersection hunt. Enabling Tor's real Proposal 327 Equi-X Proof-of-Work defense dynamically scales puzzle effort so botnet floods are throttled past 95% while legitimate clients survive, and pinning Layer-2 and Layer-3 Vanguards drops Guard discovery risk below 4%. Finally, with one click ONYX exports a SHA-256 verified Research Bundle containing all six per-namespace `.pcapng` captures, pre-tuned Wireshark filters, raw telemetry JSON, and a runnable Jupyter notebook that independently reproduces every statistical test."*
- **Telemetry Delta:** Flood Throttled `>95%` / Legit Survival `>96%`; Guard Discovery Risk `88.7% → 3.8%`; SHA-256 Verified `.zip` Bundle Exported.
- **Under the Hood:** `HiddenServicePoWDefensesEnabled 1` (Equi-X) + Layer-2/Layer-3 Vanguards + `POST /api/v1/geo/research-bundle/export`.
> [!question]- Q: Why did Tor choose Equi-X Proof-of-Work instead of plain SHA-256 hashing?
> **A:** Equi-X is asymmetric and memory-hard (Equihash + Blake2b + HashX dynamic programs), making GPU/ASIC botnet parallelization costly while keeping verification lightweight for the defended onion service and fast for legitimate client CPUs.

---

## 18. Honest Engineering Caveats & Project Deliverables Map

> [!danger] Scientific Transparency — Known Limits & Hybrid Paths
> In keeping with ONYX's technical-honesty principle (highlighted in `ONYX_Presentation.pptx` Slide 10 & `RESEARCH_METHODOLOGY.md §6`):
> 1. **Hybrid Baseline Suite:** Runs genuine loopback UDP/TCP probes but adds modeled offsets (`RTT +18 ms`, `Tor TTFB +265 ms`, fallback circuit-build formula) when full namespaced emulation is unavailable.
> 2. **Showcase Telemetry Scenarios:** Write preset scenario profile series (`source = showcase:<scenario>`) for deterministic viva demonstrations; future refinement should tag hybrid/showcase rows explicitly as `SIMULATED` or `INFERRED` rather than `REAL`.
> 3. **Satellite RTTs:** Use fixed per-orbital-node catalogue ranges (LEO 29–43 ms, MEO 128–148 ms, GEO 562–592 ms) rather than live orbital slant-range ephemeris geometry.
> 4. **Simulated Tunnel Lab:** Models `circ_build_ms` from base delay + inter-arrival timing models when running without live PT binaries.
> 5. **External Validity:** Small private relay counts (`TestingTorNetwork 1`), synthetic traffic, synchronized local clocks, and `EnforceDistinctSubnets 0` mean lab metrics describe the lab under declared assumptions — never the global public Tor network.

### Complete Repository & Submission Deliverables Map

| Category | Key Files |
|---|---|
| **Final Submission Package (`submission/`)** | `ONYX_Project_Report_2Pages.pdf`, `ONYX_One_Slide_Presentation.pdf`, `ONYX_One_Minute_Demo.mp4`, `ONYX_Full_Demo.mp4` |
| **Reports, Slides & Viva Tools (Root)** | `ONYX_CN_Project_Report-1.pdf`, `ONYX_Presentation.pptx`, `build_onyx_pptx.py`, `onyx_viva.html`, `README.md`, `Makefile`, `docker-compose.yml` |
| **Technical Documentation (`docs/`)** | `ARCHITECTURE.md`, `TECHNICAL_DESIGN.md`, `NETWORK_MODEL.md`, `TOR_INFRASTRUCTURE.md`, `ATTACK_LABORATORY.md`, `DEFENCE_LABORATORY.md`, `PACKET_INTELLIGENCE.md`, `RESEARCH_METHODOLOGY.md`, `EXPERIMENT_CATALOGUE.md`, `SECURITY_MODEL.md`, `SECURITY_REVIEW.md`, `PERFORMANCE_PROFILING.md`, `DEPLOYMENT_DOCKER.md`, `DEPLOYMENT_NATIVE.md`, `USER_GUIDE.md`, `DEVELOPMENT_ROADMAP.md`, `PHASE_1_STATUS.md`–`PHASE_18_STATUS.md`, `ONYX_OBSIDIAN_DOSSIER.md` |
| **Visual Evidence (`docs/screenshots/`)** | 14 high-resolution screenshots (`01_overview.png` through `14_packet_intelligence.png`) + `docs/assets/banner.svg` |
| **Generated Sample Reports (`reports/`)** | Reproducible PDF / JSON / CSV reports with Matplotlib figures (`topology.png`, `timeseries.png`, `phase_performance.png`, `comparison.png`) and `.pcapng` bundles |
| **Verification & Automation (`scripts/`)** | `setup_native.sh`, `onyx-labd.sh`, `gen_types.sh`, `check_env.py`, `check_no_fake_data.py`, `profile_performance.py`, `demo_scenarios.py`, `verify_phase2.py`–`verify_phase18.py`, `verify_clean_state.py` |
