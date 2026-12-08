# ONYX — Technical Design

This document defines the contracts every module must honour: identifiers, provenance, domain models,
the event model, REST/WebSocket APIs, database schema, configuration, logging and the directory layout.

## 1. Identifiers and time

- IDs are sortable, prefixed strings: `top_…`, `node_…`, `link_…`, `exp_…`, `run_…`, `cap_…`, `evt_…`,
  `circ_…` (ONYX circuit record; the Tor circuit ID is stored separately because Tor IDs are per-controller
  and reused). Human-friendly slugs (e.g. `relay-03`) are a separate `name` field, unique per topology.
- Timestamps: UTC, ISO-8601 with microseconds in the API; every event and measurement also stores
  `mono_ns` (host `CLOCK_MONOTONIC`) so captures, Tor events and probes on the same host can be aligned.
  PCAP timestamps (wall clock) are aligned using a recorded `(wall, mono)` pair at capture start.

## 2. Provenance model

Every node, event, measurement, analysis result and report section carries:

| Field | Values | Meaning |
|---|---|---|
| `mode` | `real` | Produced by real software/kernel behaviour (Tor daemon, kernel, packet capture, probe) |
| | `simulated` | Produced by an ONYX model; no corresponding real traffic or process |
| | `inferred` | Derived by analysis from other data (correlation scores, classifier outputs, cell-count estimates) |
| `conditions_emulated` | bool | `true` if artificial `tc`/nftables conditions were active on any involved path |
| `source` | string | Concrete origin, e.g. `tor.control:CIRC`, `labd.tc:stats`, `probe:tcp_rtt`, `pcap:tshark`, `model:sybil_mc` |
| `method` | string | Short description of the collection or computation method (stored with measurements) |

Rules: UI components must render the mode badge (`REAL` / `SIM` / `INFERRED`); reports group results by
mode; the API rejects attempts to store a `real` measurement from a model module (enforced by module-scoped
writer objects).

## 3. Domain models (Pydantic, abbreviated)

```python
class NodeKind(StrEnum):
    TOR_CLIENT = "tor_client"; GUARD = "guard_relay"; MIDDLE = "middle_relay"; EXIT = "exit_relay"
    BRIDGE = "bridge"; DIR_AUTH = "directory_authority"; ONION_SERVICE = "onion_service"
    INTRO_POINT = "introduction_point"; REND_POINT = "rendezvous_point"   # runtime roles, see NETWORK_MODEL §2.3
    ADVERSARY = "adversary"; ROUTER = "router"; SERVER = "server"; OBSERVER = "observer"
    SIMULATED_INFRA = "simulated_infrastructure"

class Execution(StrEnum):
    TOR_PROCESS = "tor_process"   # a real tor daemon
    LAB_HOST = "lab_host"         # a real namespace running non-Tor services (server, router, observer)
    SIMULATED = "simulated"       # exists only in models / visualization

class GeoPosition(BaseModel):
    lat: float = Field(ge=-90, le=90); lon: float = Field(ge=-180, le=180)
    basis: Literal["illustrative", "declared"] = "illustrative"

class NodeLayout(BaseModel):
    architect: tuple[float, float] | None = None
    globe: GeoPosition | None = None

class LinkConditions(BaseModel):          # maps 1:1 to netem/tbf parameters
    delay_ms: float = Field(0, ge=0, le=10_000); jitter_ms: float = Field(0, ge=0, le=5_000)
    jitter_distribution: Literal["uniform", "normal", "pareto", "paretonormal"] = "normal"
    loss_pct: float = Field(0, ge=0, le=100); loss_correlation_pct: float = Field(0, ge=0, le=100)
    duplicate_pct: float = Field(0, ge=0, le=100); reorder_pct: float = Field(0, ge=0, le=100)
    corrupt_pct: float = Field(0, ge=0, le=100); rate_kbit: int | None = Field(None, ge=8)
    direction: Literal["both", "a_to_b", "b_to_a"] = "both"

class Node(BaseModel):
    id: str; name: str; kind: NodeKind; execution: Execution
    config: dict            # kind-specific, validated by protocols/registry (e.g. TorRelayConfig)
    layout: NodeLayout; tags: list[str] = []
    adversary_profile_id: str | None = None

class Link(BaseModel):
    id: str; a: str; b: str; kind: Literal["lan", "wan", "logical"] = "wan"
    conditions: LinkConditions = LinkConditions()
    # "logical" links are drawn for semantics (e.g. client→guard preference) and never deployed

class Topology(BaseModel):
    id: str; name: str; version: int; nodes: list[Node]; links: list[Link]
    tor_backend: Literal["loopback", "namespaced"] = "namespaced"
    lab_cidr: IPv4Network          # slice of ONYX_LAB_CIDR assigned at deploy time
```

Runtime state is **not** stored in `Topology`; it lives in `Deployment`/`NodeRuntime`:

```python
class NodeRuntime(BaseModel):
    node_id: str; deployment_id: str
    status: Literal["defined", "deploying", "starting", "bootstrapping", "running",
                    "degraded", "isolated", "failed", "stopped"]
    netns: str | None; addresses: list[IPv4Interface]; pid: int | None
    tor_fingerprint: str | None; tor_flags: list[str] = []     # from consensus, never assumed
    simulated_compromise: bool = False; last_heartbeat: datetime | None
```

Experiment models:

```python
class PhaseSpec(BaseModel):
    name: str                          # "baseline", "attack", "defence", custom
    duration_s: int = Field(ge=5, le=86_400)
    conditions: dict[str, LinkConditions] = {}   # link_id -> conditions for this phase
    attack: AttackSpec | None = None; defence: DefenceSpec | None = None
    traffic: list[TrafficProfile] = []; captures: list[CaptureSpec] = []

class ExperimentDefinition(BaseModel):
    id: str; version: int; name: str; objective: str; description: str
    topology_id: str; topology_revision: int
    infrastructure: InfrastructureSpec; adversary_profile_id: str | None
    phases: list[PhaseSpec]; repetitions: int = Field(1, ge=1, le=100)
    seed: int; resource_profile: Literal["lightweight", "research", "advanced"]
    catalogue_ref: str | None          # e.g. "S17-traffic-correlation"

class Run(BaseModel):
    id: str; experiment_id: str; experiment_version: int; repetition: int
    seed: int; status: ExperimentStatus; started_at: datetime | None; ended_at: datetime | None
    environment: EnvironmentSnapshot   # tor --version, kernel, python & package versions, git commit, host profile
    cleanup_status: Literal["pending", "ok", "partial", "failed"]
```

`Measurement`:

```python
class Measurement(BaseModel):
    run_id: str | None; phase: str | None; metric: str     # e.g. "rtt_ms", "throughput_bps", "circ_build_ms"
    value: float; unit: str; ts: datetime; mono_ns: int
    subject: SubjectRef                                    # node_id / link_id / circuit_id / flow_id
    mode: Mode; conditions_emulated: bool; source: str; method: str
```

## 4. Event model

### 4.1 Envelope

```json
{
  "event_id": "evt_01JF…",
  "seq": 18452,
  "event_type": "attack.node_compromise_simulated",
  "category": "attack",
  "mode": "simulated",
  "severity": "warning",
  "timestamp": "2026-12-08T10:15:42.123456Z",
  "mono_ns": 912384712394,
  "topology_id": "top_…",
  "topology_version": 14,
  "experiment_id": "exp_…",
  "run_id": "run_…",
  "phase": "attack",
  "subject": { "node_id": "node_…", "link_id": null, "circuit_id": null },
  "source": "attacks.compromise",
  "payload": { "profile": "malicious_guard", "observation_points": ["node_…:ox3a91b0"] }
}
```

- `seq` is a global monotonically increasing integer assigned by the bus at persistence time; it is the
  ordering and replay key.
- `severity` ∈ `debug | info | notice | warning | error | critical`.
- `payload` schemas are registered per `event_type` (Pydantic models in `core/event_types.py`); unknown types are rejected.

### 4.2 Event type catalogue (initial)

| Category | Types |
|---|---|
| `topology` | `topology.created`, `.revision_saved`, `.node_created`, `.node_updated`, `.node_deleted`, `.link_created`, `.link_updated`, `.link_deleted`, `.validated` |
| `infra` | `infra.deployment_started`, `.namespace_created`, `.link_up`, `.link_down`, `.process_started`, `.process_exited`, `.node_status_changed`, `.cleanup_completed`, `.cleanup_failed`, `.panic` |
| `tor` | `tor.bootstrap_progress`, `.consensus_ready`, `.circuit_launched`, `.circuit_extended`, `.circuit_built`, `.circuit_failed`, `.circuit_closed`, `.stream_new`, `.stream_succeeded`, `.stream_failed`, `.hs_desc_published`, `.hs_desc_fetched`, `.guard_changed`, `.relay_flags_changed`, `.log_warning` |
| `emulation` | `emulation.conditions_applied`, `.conditions_cleared`, `.partition_applied`, `.partition_healed`, `.node_failure_injected`, `.node_recovered` |
| `traffic` | `traffic.generator_started`, `.generator_stopped`, `.probe_failed` |
| `capture` | `capture.started`, `.rotated`, `.stopped`, `.limit_reached`, `.analysis_completed` |
| `attack` | `attack.started`, `.node_compromise_simulated`, `.selective_drop_applied`, `.exhaustion_started`, `.stopped` |
| `defence` | `defence.activated`, `.node_isolated`, `.padding_enabled`, `.shaping_applied`, `.anomaly_detected`, `.config_drift_detected`, `.deactivated` |
| `experiment` | `experiment.created`, `.validated`, `.preflight_passed`, `.refused`, `.run_started`, `.phase_started`, `.phase_completed`, `.run_completed`, `.run_failed`, `.stopped` |
| `system` | `system.resource_warning`, `.resource_limit_breached`, `.capability_changed` |

### 4.3 Bus implementation

- In-process `asyncio` publisher with bounded per-subscriber queues. Persistence happens **before** fan-out
  (single writer task batches inserts every ≤ 50 ms) so a client that reconnects with `since_seq` never misses
  a delivered event.
- Slow WebSocket subscribers that overflow their queue are disconnected with close code `4008`; they
  reconnect and resume from `since_seq`.
- High-frequency samples (e.g. per-second throughput) are **measurements**, not events. They are streamed on
  the `metrics` topic of the same WebSocket (downsampled to ≤ 4 Hz per series) and persisted to `measurements`.

## 5. REST API (v1)

Base path `/api/v1`. JSON only. Mutations require the local API token (see SECURITY_MODEL §5) and
`If-Match` for versioned resources. Errors use RFC 9457 problem details.

| Area | Endpoints |
|---|---|
| System | `GET /system/health`, `GET /system/session` (API-token bootstrap, Origin/Host-checked, see SECURITY_MODEL §5), `GET /system/capabilities`, `GET /system/resources`, `GET /system/environment`, `PUT /system/profile`, `POST /system/panic` |
| Topologies | `GET/POST /topologies`, `GET/PATCH/DELETE /topologies/{id}`, `POST /topologies/{id}/nodes`, `PATCH/DELETE /topologies/{id}/nodes/{node_id}`, `POST /topologies/{id}/links`, `PATCH/DELETE …/links/{link_id}`, `POST /topologies/{id}/validate`, `POST /topologies/{id}/revisions`, `GET /topologies/{id}/revisions/{rev}`, `POST /topologies/{id}/duplicate`, `GET /topologies/{id}/export?format=json|yaml`, `POST /topologies/import` |
| Deployments | `POST /deployments` (topology revision → lab), `GET /deployments/{id}`, `POST /deployments/{id}/stop`, `GET /deployments/{id}/nodes` |
| Tor | `GET /tor/installation`, `GET /tor/nodes/{node_id}/status`, `GET /tor/nodes/{node_id}/torrc` (generated, redacted), `GET /tor/circuits?deployment_id=&status=`, `GET /tor/circuits/{circ_id}`, `GET /tor/streams`, `GET /tor/consensus?deployment_id=`, `POST /tor/nodes/{node_id}/newnym`, `POST /tor/circuits` (controller-directed path, lab only) |
| Emulation | `PUT /emulation/links/{link_id}/conditions`, `DELETE /emulation/links/{link_id}/conditions`, `POST /emulation/partitions`, `DELETE /emulation/partitions/{id}`, `POST /emulation/nodes/{node_id}/fail`, `POST /emulation/nodes/{node_id}/recover` |
| Traffic | `POST /traffic/generators`, `DELETE /traffic/generators/{id}`, `GET /traffic/generators` |
| Capture | `POST /captures`, `POST /captures/{id}/stop`, `GET /captures`, `GET /captures/{id}`, `GET /captures/{id}/download?format=pcap|pcapng`, `POST /captures/import`, `GET /captures/{id}/summary`, `GET /captures/{id}/packets?offset=&limit=&filter=`, `GET /captures/{id}/flows` |
| Adversary / Attack | `GET/POST /adversary-profiles`, `GET /adversary-profiles/{id}`, `GET /attacks/catalogue`, `POST /attacks` (within a run), `POST /attacks/{id}/stop`, `POST /models/sybil` (simulation job) |
| Defence | `GET /defences/catalogue`, `POST /defences`, `POST /defences/{id}/deactivate`, `POST /defences/config-audit` |
| Research | `POST /analysis/jobs` (`kind`: `statistics`, `correlation`, `fingerprinting`, `anomaly`, `comparison`), `GET /analysis/jobs/{id}`, `GET /analysis/results/{id}` |
| Experiments | `GET/POST /experiments`, `GET/PUT /experiments/{id}`, `POST /experiments/{id}/duplicate`, `POST /experiments/{id}/validate`, `POST /experiments/{id}/runs`, `POST /runs/{id}/stop`, `GET /runs/{id}`, `GET /runs/{id}/measurements`, `GET /runs/{id}/events`, `POST /comparisons`, `GET /catalogue/scenarios` |
| Events | `GET /events?since_seq=&experiment_id=&category=&limit=` |
| Reports | `POST /reports` (`run_ids`, `format`: `pdf|csv|json`), `GET /reports/{id}`, `GET /reports/{id}/download` |

Long-running operations (deployments, analysis jobs, report generation) return `202 Accepted` with a job
resource; progress arrives as events.

## 6. WebSocket protocol

Single endpoint `GET /ws` (token passed in the `Sec-WebSocket-Protocol` header as `onyx.v1, <token>`).

Client → server:
```json
{ "op": "subscribe", "topics": ["events", "metrics"], "since_seq": 18400,
  "filter": { "experiment_id": "exp_…" } }
{ "op": "ping" }
```
Server → client:
```json
{ "op": "event", "event": { …envelope… } }
{ "op": "metrics", "series": [{ "metric": "throughput_bps", "subject": {…}, "points": [[ts, v], …], "mode": "real" }] }
{ "op": "snapshot_required", "reason": "since_seq too old" }
{ "op": "pong", "server_time": "…" }
```
Events older than the retention window trigger `snapshot_required`; the client refetches REST state then
resubscribes from the latest seq.

## 7. Database schema (initial)

| Table | Key columns |
|---|---|
| `topologies` | `id`, `name`, `version`, `tor_backend`, `created_at`, `updated_at` |
| `topology_revisions` | `topology_id`, `revision`, `document` (JSON, full immutable snapshot), `sha256`, `created_at` |
| `nodes`, `links` | current editable state (normalized), FK `topology_id` |
| `deployments` | `id`, `topology_id`, `revision`, `status`, `lab_cidr`, `started_at`, `stopped_at` |
| `node_runtime` | `deployment_id`, `node_id`, `status`, `netns`, `pid`, `tor_fingerprint`, `flags` (JSON), `simulated_compromise` |
| `circuits` | `id`, `deployment_id`, `controller_node_id`, `tor_circ_id`, `purpose`, `hs_state`, `status`, `path` (JSON list of `{fingerprint,node_id,nickname}`), `build_flags`, `created_at`, `built_at`, `closed_at`, `reason`, `remote_reason` |
| `streams` | `id`, `circuit_id`, `tor_stream_id`, `target`, `status`, timestamps |
| `events` | `seq` (PK, autoincrement), `event_id`, `event_type`, `category`, `mode`, `severity`, `timestamp`, `mono_ns`, `topology_id`, `experiment_id`, `run_id`, `phase`, `subject` (JSON), `source`, `payload` (JSON) |
| `measurements` | `id`, `run_id`, `phase`, `metric`, `value`, `unit`, `ts`, `mono_ns`, `subject` (JSON), `mode`, `conditions_emulated`, `source`, `method` |
| `experiments` | `id`, `version`, `definition` (JSON), `created_at` |
| `runs` | `id`, `experiment_id`, `experiment_version`, `repetition`, `seed`, `status`, `environment` (JSON), `cleanup_status`, timestamps |
| `captures` | `id`, `run_id`, `node_id`, `interface`, `vantage`, `bpf_filter`, `path`, `format`, `size_bytes`, `packets`, `sha256`, `wall_start`, `mono_start`, `status` |
| `adversary_profiles` | `id`, `name`, `document` (JSON), `builtin` |
| `attacks`, `defences` | `id`, `run_id`, `phase`, `kind`, `config` (JSON), `status`, timestamps |
| `analysis_jobs`, `analysis_results` | `id`, `kind`, `inputs` (JSON with artefact hashes), `params`, `seed`, `result` (JSON), `mode`='inferred', `created_at` |
| `reports` | `id`, `run_ids`, `format`, `path`, `sha256`, `created_at` |
| `audit_log` | `id`, `ts`, `actor`, `action`, `target`, `outcome`, `details` |

Indexes: `events(experiment_id, seq)`, `measurements(run_id, metric, ts)`, `circuits(deployment_id, status)`.
Measurements volume is bounded by sampling rates (≤ 1 Hz per series by default; probes per profile).
If volume outgrows SQLite, the `measurements` repository can switch to PostgreSQL (optionally TimescaleDB) with no API change.

## 8. Configuration

Environment variables (all prefixed `ONYX_`; `.env` is loaded in both modes):

| Group | Variable | Default (native) | Notes |
|---|---|---|---|
| App | `ONYX_ENV` | `development` | `development` / `production` |
| | `ONYX_HOST` / `ONYX_PORT` | `127.0.0.1` / `8000` | Non-loopback bind requires `ONYX_ALLOW_REMOTE=true` |
| | `ONYX_LOG_LEVEL`, `ONYX_LOG_FORMAT` | `INFO`, `json` | |
| | `ONYX_CORS_ORIGINS` | `http://127.0.0.1:5173,http://localhost:5173` | |
| Paths | `ONYX_DATA_DIR` | `./data` (repo root) | DB, derived data |
| | `ONYX_CAPTURE_DIR` / `ONYX_REPORT_DIR` / `ONYX_LOG_DIR` | `./captures` / `./reports` / `./logs` | |
| | `ONYX_RUNTIME_DIR` | `~/.local/state/onyx/runtime` | **Must be POSIX fs** (ext4/xfs/tmpfs); validated at startup |
| Database | `ONYX_DATABASE_URL` | `sqlite+aiosqlite:///${ONYX_DATA_DIR}/onyx.db` | PostgreSQL: `postgresql+asyncpg://…` |
| Tor | `ONYX_TOR_BINARY` | `tor` (PATH) | |
| | `ONYX_CHUTNEY_PATH` | unset | Path to a Chutney checkout |
| | `ONYX_PT_OBFS4_BINARY` | `lyrebird` → fallback `obfs4proxy` | |
| | `ONYX_TOR_BOOTSTRAP_TIMEOUT_S` | `180` | |
| Lab | `ONYX_LABD_SOCKET` | `${ONYX_RUNTIME_DIR}/labd.sock` | |
| | `ONYX_LAB_CIDR` | `10.66.0.0/16` | Must be RFC 1918 and not overlap host routes (checked) |
| | `ONYX_LAB_UID` / `ONYX_LAB_GID` | invoking user | UID for Tor/lab processes |
| Capture | `ONYX_TSHARK_BINARY`, `ONYX_TCPDUMP_BINARY` | PATH | |
| | `ONYX_CAPTURE_MAX_BYTES`, `ONYX_CAPTURE_MAX_SECONDS`, `ONYX_CAPTURE_SNAPLEN` | `2GiB`, `3600`, `262144` | Per capture |
| Security | `ONYX_API_TOKEN_FILE` | `${ONYX_RUNTIME_DIR}/api-token` | Generated on first start, 0600 |
| | `ONYX_ALLOWED_HOSTS` | `127.0.0.1,localhost` | Host-header check (anti DNS rebinding) |
| Resources | `ONYX_PROFILE` | `lightweight` | `lightweight` / `research` / `advanced` |
| | `ONYX_MAX_TOR_PROCESSES` | per profile (12 / 30 / 60) | Hard cap |
| Deployment | `ONYX_DEPLOYMENT` | `native` | `native` / `docker` (affects capability detection only) |
| Frontend | `VITE_API_BASE_URL`, `VITE_WS_URL` | `/api/v1` / `/ws` | Relative paths in both modes: proxied by the Vite dev server (native) or nginx (Docker) to the backend, so the browser sees a single origin |

## 9. Logging and audit

- `structlog` JSON logs to stdout and rotating files in `ONYX_LOG_DIR` (`backend.log`, `labd.log`, `tor/<node>.log`).
- Every log line in an experiment context carries `experiment_id`, `run_id`, `node_id` via contextvars.
- Audit log (DB table + `audit.log`) records every mutating API call, every labd operation, panic and cleanup.

## 10. Error handling conventions

- Domain errors subclass `OnyxError(code, http_status, detail)`; codes are stable strings (`TOPOLOGY_VERSION_CONFLICT`,
  `CAPABILITY_UNAVAILABLE`, `ISOLATION_NOT_VERIFIED`, `RESOURCE_LIMIT`, `TOR_BOOTSTRAP_TIMEOUT`, …).
- `CAPABILITY_UNAVAILABLE` responses include `capability`, `reason`, `remedy` so the UI can explain degraded features.
- Subprocesses are always invoked with argument vectors (never `shell=True`), timeouts, and captured stderr.

## 11. Repository layout (target)

```text
ONYX/
├── backend/
│   ├── app/
│   │   ├── main.py                       # FastAPI app factory, lifespan (bus, sampler, labd client)
│   │   ├── api/routes/                   # system, topologies, deployments, tor, emulation, traffic,
│   │   │                                 # captures, adversary, attacks, defences, analysis,
│   │   │                                 # experiments, events, reports
│   │   ├── api/websocket/                # /ws hub, subscriptions
│   │   ├── core/                         # config.py, events.py, event_types.py, logging.py,
│   │   │                                 # security.py, permissions.py, errors.py, provenance.py
│   │   ├── infrastructure/
│   │   │   ├── labd_client.py            # typed RPC client
│   │   │   ├── capabilities.py           # host/tool detection
│   │   │   ├── tor/                      # torrc.py, controller.py (Stem), circuits.py, process.py
│   │   │   ├── chutney/                  # adapter for loopback backend
│   │   │   ├── namespaces/               # deployment planner (addressing, naming)
│   │   │   └── containers/               # Docker environment detection
│   │   ├── network/                      # topology.py, nodes.py, links.py, validation.py, emulation.py
│   │   ├── traffic/                      # generators.py, probes.py, profiles.py
│   │   ├── attacks/                      # adversary.py, compromise.py, traffic_analysis.py,
│   │   │                                 # sybil.py, availability.py, catalogue.py
│   │   ├── defenses/                     # isolation.py, hardening.py, recovery.py, padding.py, anomaly.py
│   │   ├── protocols/                    # registry.py, validation.py, transports.py
│   │   ├── capture/                      # tshark.py, tcpdump.py, pcap.py, flows.py
│   │   ├── research/                     # statistics.py, correlation.py, fingerprinting.py,
│   │   │                                 # anomaly_detection.py, comparison.py
│   │   ├── experiments/                  # engine.py, scheduler.py, workflows.py, replay.py, preflight.py
│   │   ├── monitoring/                   # resources.py (psutil sampler)
│   │   ├── reporting/                    # pdf.py, csv_export.py, json_export.py, figures.py
│   │   ├── visualization/                # projections for globe/timeline
│   │   ├── database/                     # engine.py, models.py, repositories/, migrations/ (Alembic)
│   │   └── tests/                        # unit/, integration/, lab/ (marked), fixtures/
│   ├── labd/                             # onyx-labd: server.py, ops/*.py, journal.py, schemas.py
│   ├── requirements.txt, requirements-dev.txt, pyproject.toml
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── app/ (router, shell)          ├── pages/ (17 sections)
│   │   ├── components/ (design system)   ├── features/ (topology-editor, circuit-explorer, timeline, …)
│   │   ├── network-visualization/ (globe, architect canvas)
│   │   ├── attack-laboratory/  ├── packet-intelligence/  ├── research/
│   │   ├── hooks/  ├── services/ (api.ts, ws.ts)  ├── stores/  └── types/ (generated from OpenAPI)
│   ├── public/textures/ (offline Earth texture)
│   ├── package.json, vite.config.ts, tailwind.config.ts, .env.example
├── experiments/ (scenarios/*.yaml, configurations/, datasets/)
├── data/  captures/  reports/  logs/            # git-ignored, persistent
├── deployment/ (docker/nginx.conf, docker/labd.Dockerfile, scripts/, systemd/onyx-labd.service)
├── docs/ (this documentation + architecture/, research/, security/, user-guide/ assets)
├── scripts/ (setup_native.sh, onyx-labd.sh, check_env.py, gen_types.sh)
├── .vscode/ (launch.json, tasks.json, extensions.json, settings.json)
├── docker-compose.yml, Dockerfile.backend, Dockerfile.frontend, .dockerignore, .env.example
├── README.md, LICENSE
```

TypeScript types for API payloads are generated from the FastAPI OpenAPI schema (`openapi-typescript`) so the
frontend and backend contracts cannot silently drift.
