# ONYX — System Architecture

## 1. Architectural style

ONYX is a **modular monolith control plane** plus a **minimal privileged lab daemon**, with a single-page
web frontend.

```mermaid
flowchart LR
  subgraph Browser
    FE["React SPA<br/>Architect / Globe / Labs"]
  end
  subgraph ControlPlane["onyx-backend (unprivileged, FastAPI)"]
    API["REST API + /ws"]
    BUS["Event Bus"]
    MODS["Domain modules (10 subsystems)"]
    DB[("SQLite / PostgreSQL")]
    TORC["Tor control clients (Stem)"]
    ANA["Analysis workers<br/>(TShark, NumPy, SciPy, sklearn)"]
  end
  subgraph Lab["onyx-labd (capability-bearing)"]
    RPC["Allow-listed RPC"]
    NS["Namespaces, veth, bridges"]
    TC["tc / netem / nftables"]
    CAP["tcpdump / dumpcap"]
    PROC["Tor & lab-service process supervisor"]
  end
  FS[("ONYX_RUNTIME_DIR<br/>control sockets, Tor data")]
  ST[("Persistent storage<br/>captures, reports, logs")]
  FE <-->|"HTTP + WebSocket (loopback)"| API
  API --> MODS --> BUS
  MODS --> DB
  MODS -->|"Unix socket JSON-RPC"| RPC
  RPC --> NS & TC & CAP & PROC
  PROC --> FS
  TORC -->|"ControlSocket (Unix)"| FS
  CAP --> ST
  ANA --> ST
```

Why this shape:
- The spec mandates a modular monolith; all domain logic, persistence and the event bus live in one process.
- Kernel networking operations require capabilities. Concentrating them in a small daemon with a closed
  operation set satisfies least privilege (spec §29.1, §30) without spreading privileges across the codebase.
- Tor daemons run **inside namespaces** but expose **Unix control sockets** in `ONYX_RUNTIME_DIR`.
  Unix sockets are reachable across network namespaces through the filesystem, so the unprivileged
  backend can use Stem directly without routing into the lab network.

## 2. Process model

| Process | Privileges | Responsibilities | Count |
|---|---|---|---|
| `onyx-backend` (Uvicorn/FastAPI) | Unprivileged user | API, WebSocket, domain logic, DB, Stem clients, analysis jobs, reports | 1 |
| `onyx-labd` | `CAP_NET_ADMIN`, `CAP_NET_RAW`, `CAP_SYS_ADMIN` (namespaces), drops to lab UID for children | Namespaces, links, tc/netem, nftables, captures, process supervision, cleanup journal | 0–1 (optional) |
| `tor` daemons | Lab UID, no capabilities, inside a namespace (or loopback) | Authorities, relays, bridges, clients, onion services | profile-limited |
| Lab services | Lab UID, inside namespaces | HTTP/HTTPS/TCP/UDP servers and traffic generators, PT binaries (obfs4proxy/lyrebird) | experiment-dependent |
| Frontend | Browser | UI only; no direct system access | 1 |

Without `onyx-labd`, ONYX runs in **Unprivileged Mode**: topology editing, globe, experiment management,
offline PCAP analysis, simulation models, reports, and **Loopback Tor** (backend launches Chutney/Tor
directly as the user — no capabilities needed). Features that need labd are disabled with an explanation
returned by `GET /api/v1/system/capabilities`.

## 3. The ten subsystems

All subsystems share **one topology model, one event bus, one configuration system and one experiment
state machine**. Module boundaries are Python packages under `backend/app/`; cross-module calls go through
service interfaces, never through each other's database tables.

| # | Subsystem | Package(s) | Owns | Depends on |
|---|---|---|---|---|
| 1 | Network Infrastructure Manager | `infrastructure/namespaces`, `infrastructure/containers`, `infrastructure/labd_client` | Lab resource lifecycle, deployment records, host capability detection | labd, events |
| 2 | Network Architect | `network/topology.py`, `nodes.py`, `links.py`, `validation` | Topology CRUD, revisions, validation | DB, events |
| 3 | Tor Infrastructure Manager | `infrastructure/tor`, `infrastructure/chutney` | torrc generation, Tor process lifecycle (via labd or locally), Stem controllers, circuit registry | 1, 2, events |
| 4 | Network Simulation Engine | `network/emulation.py`, `traffic/` | Link conditions, condition schedules, traffic generators, active probes | 1, events |
| 5 | Attack Laboratory | `attacks/` | Adversary profiles, attack scenarios, Sybil/availability models | 3, 4, 7, 8 |
| 6 | Defence Laboratory | `defenses/` | Isolation, padding/shaping, Tor DoS defences, config protection | 3, 4, 8 |
| 7 | Packet Intelligence Engine | `capture/` | Capture sessions, PCAP storage, TShark dissection, flow tables | 1, events |
| 8 | Research & Analytics Engine | `research/` | Statistics, correlation, fingerprinting, anomaly detection, comparisons | measurements, captures |
| 9 | Visualization Engine | Frontend `network-visualization/` + backend `visualization/` projections | Layout data, globe projections, timeline aggregation | 2, events |
| 10 | Experiment Management System | `experiments/` | Experiment definitions, runs, phase state machine, scheduler, replay/re-run | all |

Cross-cutting: `core/` (config, events, logging, security, permissions), `database/`, `monitoring/`
(resource sampler), `reporting/`, `protocols/` (registry & validation of Tor/PT options).

### 3.1 Dependency rules

```mermaid
flowchart TD
  EXP["experiments"] --> ATK["attacks"] & DEF["defenses"] & CAPM["capture"] & RES["research"]
  ATK --> TOR["infrastructure/tor"] & EMU["network/emulation + traffic"] & CAPM
  DEF --> TOR & EMU
  TOR --> INF["infrastructure (labd client)"]
  EMU --> INF
  CAPM --> INF
  TOR & EMU & CAPM & ATK & DEF --> NET["network (topology)"]
  ALL["every module"] -.-> CORE["core (config, events, security)"] & DBL["database"]
```

- `core` and `database` depend on nothing in the domain.
- `research` reads stored measurements/captures only; it never drives infrastructure (keeps analysis reproducible from stored data).
- `experiments` is the only orchestrator allowed to coordinate several subsystems in one workflow.

## 4. Privilege separation

`onyx-labd` exposes a **typed, closed** RPC (JSON over `SOCK_STREAM` Unix socket, newline-delimited,
schema-validated with Pydantic on both ends). There is **no** "run command" operation.

| Operation group | Examples | Validation |
|---|---|---|
| `ns.*` | `ns.create(name)`, `ns.delete(name)` | Name must match `^onyx-[a-z0-9]{4,12}-[a-z0-9]{1,12}$` |
| `link.*` | `link.create_veth(ns_a, ns_b, addr_a, addr_b)`, `link.set_state`, `bridge.create` | Interface names ≤ 15 chars, prefix `ox`; addresses inside `ONYX_LAB_CIDR` |
| `tc.*` | `tc.apply(iface, NetemSpec)`, `tc.clear(iface)` | Only lab interfaces; numeric bounds (delay ≤ 10 s, loss ≤ 100 %, rate ≥ 8 kbit) |
| `fw.*` | `fw.partition(set_a, set_b)`, `fw.drop(selector)`, `fw.egress_lockdown(ns)` | Only nftables table `inet onyx`; never touches host tables |
| `proc.*` | `proc.spawn(kind, ns, config_ref)`, `proc.signal`, `proc.stop` | `kind` ∈ fixed enum (`tor`, `obfs4proxy`, `lyrebird`, `webtunnel-server`, `onyx-httpd`, `onyx-trafficgen`, `onyx-probe`, …); binaries resolved from a configured allow-list; argument vectors built by labd from typed parameters |
| `cap.*` | `cap.start(iface, filter, limits)`, `cap.stop` | BPF filter validated by compiling with `tcpdump -d` in a sandboxed call; size/duration limits enforced |
| `lab.*` | `lab.verify_isolation`, `lab.cleanup(experiment)`, `lab.panic()` | — |

labd keeps a **resource journal** (append-only JSON lines in `ONYX_RUNTIME_DIR/labd-journal.jsonl`) of every
resource it creates, so cleanup and crash recovery do not depend on the backend's memory.

## 5. Data flow

### 5.1 Command → event → projection

```mermaid
sequenceDiagram
  participant UI as Architect Mode
  participant API as REST API
  participant SVC as Topology Service
  participant DB as Database
  participant BUS as Event Bus
  participant WS as /ws
  participant G as Globe Mode
  UI->>API: PATCH /topologies/{id} (If-Match: version)
  API->>SVC: apply command
  SVC->>DB: write + increment version (transaction)
  SVC->>BUS: topology.node_updated (seq N)
  BUS->>DB: persist event
  BUS->>WS: fan-out
  WS-->>UI: event N
  WS-->>G: event N
  Note over UI,G: Both views apply the same event to the same Zustand store
```

The frontend never mutates local state optimistically without reconciling against the event stream.

### 5.2 Runtime observation path

Tor control events (`CIRC`, `STREAM`, `ORCONN`, `BW`, `CIRC_BW`, `HS_DESC`, `STATUS_CLIENT`) → Stem listener
threads → normalized into ONYX events (`tor.circuit_built`, …) and/or measurements → bus → DB + WebSocket.

labd notifications (process exit, capture rotation, link state) are pushed over the same Unix socket as
asynchronous messages and translated into events by the Infrastructure Manager.

### 5.3 Analysis path

Capture files → TShark field extraction (`-T fields` / `-T ek`) → Parquet/Arrow flow tables in
`data/derived/` → research functions → `analysis_results` rows with provenance `inferred`, linked to input
artefact hashes.

## 6. Experiment lifecycle (orchestration)

```mermaid
stateDiagram-v2
  [*] --> Draft
  Draft --> Validated: validate()
  Validated --> Preflight: run()
  Preflight --> Refused: isolation/permission/resource check failed
  Preflight --> Deploying
  Deploying --> Running
  Running --> Running: phase transition (baseline → attack → defence)
  Running --> Stopping: stop() / completion / limit breach / panic
  Stopping --> CleaningUp
  CleaningUp --> Completed
  CleaningUp --> CompletedWithCleanupErrors
  Refused --> Draft
```

Each transition is an event. Phases inside `Running` are declared in the experiment definition and each
phase records its own measurement window, enabling within-run attack/defence comparisons.

## 7. Frontend architecture

- **Vite + React + TypeScript + Tailwind**, routing per main navigation section (17 sections).
- **Zustand stores**: `topologyStore` (normalized nodes/links keyed by id + version), `runtimeStore`
  (node status, circuits, active conditions), `eventStore` (ring buffer + last seq), `experimentStore`,
  `metricsStore` (downsampled series), `systemStore` (capabilities, resource profile).
- **One WebSocket client** (`services/ws.ts`) feeds all stores; reconnects with `since_seq` to replay missed events.
- **Architect Mode**: 2D editor built on React Flow (`@xyflow/react`) — chosen over hand-rolled SVG for
  mature drag/connect/selection handling. Positions stored in `layout.architect`.
- **Globe Mode**: React Three Fiber + Drei; instanced meshes for nodes, `Line2`/tube geometry for arcs,
  a bundled offline Earth texture (no CDN). Positions from `layout.globe`.
- Charts: Recharts for live series; heavy tables virtualized.

## 8. Persistence architecture

- SQLAlchemy 2.x ORM with **async engine** (`aiosqlite` now, `asyncpg` later) and **Alembic** migrations.
- Only portable SQL types (JSON stored via SQLAlchemy `JSON`, timestamps as timezone-aware UTC, UUIDv7-style
  sortable string IDs). SQLite runs in WAL mode.
- Large artefacts (PCAP, derived Parquet, PDF) live on disk; the DB stores path, size, SHA-256 and provenance.
- Repositories (`database/repositories/*`) are the only code that issues queries.

## 9. Configuration architecture

`pydantic-settings` with grouped settings classes, environment prefix `ONYX_`:
`AppSettings`, `DatabaseSettings`, `TorSettings`, `CaptureSettings`, `LabSettings`, `DeploymentSettings`,
`SecuritySettings`, `ResourceSettings`. Same variables in native and Docker; only defaults of paths differ,
and both resolve through `ONYX_DATA_DIR` and `ONYX_RUNTIME_DIR`. Details: [TECHNICAL_DESIGN.md](TECHNICAL_DESIGN.md#8-configuration).

## 10. Architecture decision records (summary)

| ADR | Decision | Alternatives rejected |
|---|---|---|
| 001 | Modular monolith + privileged lab daemon | Root backend (unsafe); microservices (unjustified complexity) |
| 002 | Tor control via Unix ControlSocket + cookie auth | TCP ControlPort inside namespaces (unreachable from host ns without routing) |
| 003 | Two Tor backends: Loopback (Chutney) and Namespaced (generated torrcs) | Chutney-only (no per-node emulation); Shadow simulator (not real Tor-on-kernel networking) |
| 004 | Single event bus, single WebSocket, seq-numbered persisted events | Per-view event channels (spec forbids inconsistent systems) |
| 005 | Provenance on every node, event, measurement, result | Implicit labelling in UI only |
| 006 | No modified Tor binaries for adversaries | Patched Tor (maintenance burden, ethical/scope risk) |
| 007 | SQLite + SQLAlchemy async + Alembic, PostgreSQL-ready | Raw sqlite3 (migration pain) |
| 008 | React Flow for Architect Mode, R3F for Globe | Single Three.js canvas for both (poor 2D editing UX) |
| 009 | matplotlib + ReportLab for PDF | WeasyPrint (native lib deps), Plotly+Kaleido (headless Chrome) |
| 010 | Runtime state on POSIX filesystem (`ONYX_RUNTIME_DIR`) | Project tree (NTFS: Tor permission checks and Unix sockets fail) |
