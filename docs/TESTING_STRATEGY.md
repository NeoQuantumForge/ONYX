# ONYX — Testing Strategy

## 1. Principles

- A feature is complete only when its phase acceptance criteria (see [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md#3-phases))
  pass through automated tests or a scripted, repeatable verification procedure.
- Tests that need real infrastructure (Tor, labd, capabilities) are **never replaced by mocks when claiming a capability**.
  Mocks are only for unit-level logic. Capability claims in the matrix need evidence from integration or lab tests.
- Tests that cannot run in an environment are **skipped and say why** (e.g. `SKIPPED: labd not available`). They are not counted as passing.
- Every test that involves randomness uses a fixed seed.

## 2. Test levels

| Level | Scope | Tooling | Requires | Where it runs |
|---|---|---|---|---|
| Static | Lint, formatting, types | ruff, mypy (strict for `core/`, `labd/`), ESLint, `tsc --noEmit` | — | Every commit / CI |
| Unit (backend) | Pure logic: validation, torrc rendering & audit, address planning, statistics, event ordering, provenance enforcement | pytest, hypothesis | — | CI |
| Unit (frontend) | Stores, reducers that apply events, components | Vitest, React Testing Library | — | CI |
| Contract | OpenAPI schema ↔ generated TS types; WebSocket message schemas; event payload registry | schemathesis (API fuzzing), snapshot of OpenAPI | Backend | CI |
| Integration | API + DB + bus + WS; repositories against SQLite **and** PostgreSQL | pytest + httpx AsyncClient, testcontainers (PostgreSQL, optional) | — / Docker for PG | CI |
| Tor integration (`-m tor`) | Loopback private network, Stem controllers, circuits, onion service | pytest, real `tor` + Chutney | `tor`, Chutney | Dev machine; CI job with Tor installed |
| Lab (`-m lab`) | labd ops, namespaces, tc/netem effect measurement, nftables, capture | pytest, real labd | labd with capabilities | Dev machine (sudo); privileged CI runner optional |
| End-to-end | Browser flows: Architect↔Globe sync, run an experiment, panic | Playwright | Full stack | Dev machine; CI (Unprivileged Mode subset) |
| Performance | Globe FPS, WS throughput, bus latency, analysis runtime | Playwright traces, pytest-benchmark | Full stack | Before release (Phase 13) |
| Security | labd RPC fuzzing, path traversal, Host/Origin checks, token enforcement, dependency audit | hypothesis, schemathesis, pip-audit, npm audit | — | CI + Phase 13 review |
| Deployment | Docker stack build/health; native setup from clean checkout | `docker compose`, shell scripts | Docker | Phase 2, then every release |

Pytest markers: `unit` (default), `integration`, `tor`, `lab`, `slow`, `e2e`. The default run executes `unit` + `integration`.

## 3. Test fixtures and data

- **Topology fixtures**: `lab-small`, `lab-min` (3 authorities, 5 relays, 1 client), `invalid-*` (one per validation rule).
- **PCAP fixtures**: small captures generated with Scapy where the correct answer is known (packet counts, sizes, TCP retransmissions,
  TLS record lengths), plus a short real Tor-over-loopback capture recorded in Phase 8 and committed with its SHA-256.
- **Synthetic time series** with known correlation and lag, for testing the research engine.
- **Event streams**: recorded JSONL sequences used for frontend reducer tests and for playback tests.
- **Golden files**: generated torrcs for fixture topologies (line-order-insensitive comparison); report JSON schema.

## 4. Critical correctness tests (cross-phase)

| Concern | Test |
|---|---|
| Lab never references the public network | Torrc audit property test: random generated configs never contain non-lab `DirAuthority`/`FallbackDir`/`Bridge`; injected public entries are rejected |
| Exits restricted to the lab | Rendered exit policies ⊆ lab CIDR (Namespaced) or lab ports on 127.0.0.1 (Loopback) |
| Containment | Lab test: probe from every namespace to a non-lab address fails; host routing table and nftables are the same before and after a run |
| Provenance | A model module trying to write a `real` measurement raises; every API result exposes `mode`; UI snapshot tests render badges |
| Event ordering and replay | Concurrent publishers → strictly increasing `seq`; WS reconnect with `since_seq` gives no gaps and no duplicates |
| Adversary visibility | Analysis run under a profile cannot read captures from vantages outside the profile (`ADVERSARY_VISIBILITY_VIOLATION`) |
| ML leakage | Fingerprinting split test: no visit session appears in both train and test; scaler fitted only on training data |
| Cleanup | After normal stop and after panic: no `onyx-*` namespaces, `ox*` interfaces, `inet onyx` tables or lab PIDs left (checked by labd inventory **and** independently by `ip`/`nft`/`ps`) |
| Crash recovery | Kill labd and backend during a run (SIGKILL); on restart the journal-driven cleanup removes everything and the run is marked `interrupted` |
| No fake data | CI check that page components do not contain hard-coded metric values; e2e asserts dashboard numbers equal the API responses |

## 5. Per-phase test procedures

| Phase | Automated tests | Scripted verification |
|---|---|---|
| 1 Foundation | Settings parsing; runtime-dir validator (NTFS refused, ext4 accepted — tested using temp dirs on both filesystems on this machine); bus ordering; WS replay; health/capabilities endpoints | `scripts/check_env.py` output matches the installed tools |
| 2 Deployment | Compose config validation (`docker compose config`); container health checks | Clean-clone native setup; `docker compose up --build`; persistence across `down`/`up`; VS Code compound launch |
| 3 Frontend | Store/reducer unit tests; component tests with mocked API; e2e: dashboard equals API, reconnect behaviour | Visual review against design tokens |
| 4 Architect | Validation rules (one test per rule); versioning/409; import/export round-trip hash equality; e2e editor flows | Build a 14-node topology manually |
| 5 Globe | Projection math (lat/lon → vector); e2e sync Architect→Globe < 1 s; selection sharing | FPS measurement with 200 nodes |
| 6 Tor (loopback) | `-m tor`: bootstrap within timeout; ≥ 10 circuits fully mapped; exit stream to lab HTTP succeeds; onion service reachable with intro/rend identified; registry equals `GETINFO circuit-status`; cleanup leaves no tor PIDs | Circuit Explorer walkthrough |
| 7 Simulation | `-m lab`: netem delay/loss/rate effect tests with tolerances (roadmap P7); partition/heal; containment probe; panic inventory; labd RPC fuzzing; Namespaced bootstrap | Live condition change during a run, observed in charts |
| 8 Capture | Scapy-fixture TShark parsing; byte totals vs interface counters ≤ 2 %; export/import packet-count equality; size-layer separation | Open an export in Wireshark (native) |
| 9 Attack | Measured circuit fraction equals a direct count from CIRC events; visibility enforcement; drop-rate effect significance test; watchdog trip; Sybil MC vs analytic approximation | Run S13 and S22 from the UI |
| 10 Defence | Isolation excludes the node from new circuits; drift detection; cover-traffic overhead measured; comparison table produced with R ≥ 5 | Run S29 for a chosen attack/defence pair |
| 11 Research | Statistics vs SciPy reference values; bootstrap CI coverage simulation; known-lag recovery; leakage test; input-hash traceability | Reproduce one analysis result from stored inputs |
| 12 Experiments | Definition versioning; seeds stored; playback equals recorded timeline; report has all 18 sections; CSV/JSON schema validation | Run S02 and S06 twice and compare |
| 13 Refinement | Full suite natively and in Docker; security tests; performance budgets | Demo scenarios scripted end to end |

## 6. Tolerances for measured effects

Emulation tests compare measurements with configured values using tolerances justified by timer resolution and host load:
delay ±10 % or ±5 ms (whichever is larger), loss within a binomial 99 % interval for the probe count, rate cap ≤ configured + 5 %.
If the host is under load (CPU > 80 % during the test), the test is retried once and then reported as `inconclusive` rather than pass/fail.

## 7. Continuous integration

- **Job `static+unit`** (every push): ruff, mypy, ESLint, tsc, pytest unit, Vitest.
- **Job `integration`**: API/DB/WS tests on SQLite; nightly also on PostgreSQL.
- **Job `tor`**: Ubuntu runner with `tor` + pinned Chutney; loopback tests (no extra capabilities needed).
- **Job `docker`**: build images, `docker compose up`, health check, smoke e2e (default profile).
- **Lab tests** need `CAP_NET_ADMIN`/`SYS_ADMIN`. They run on the development machine (or on a self-hosted privileged runner if
  one becomes available) and their results are attached to phase completion reports.

## 8. Reporting test evidence

Each phase completion report includes: the commit hash, test command lines, pass/skip/fail counts with skip reasons, measured values for
tolerance-based tests, and any updates to the capability matrix in [DEPLOYMENT_DOCKER.md](DEPLOYMENT_DOCKER.md#9-capability-matrix-docker-vs-native).
