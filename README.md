# ONYX — Onion Network eXperimentation & Analysis

ONYX is a local-first research platform for running **private, isolated Tor networks**, applying
**kernel-level network conditions**, capturing **real packets**, running **controlled adversary and
defence experiments**, and producing **reproducible research reports**.

> **Status: Phase 1 (Project Foundation) and Phase 2 (Dual Deployment) implemented and verified.**
> The FastAPI control plane, SQLite/Alembic persistence, transactional outbox Event Bus, WebSocket replay hub,
> host capability and `psutil` resource monitor, React/TypeScript workspace shell, native VS Code workflow,
> least-privilege Docker Compose stack (`default` and `netlab` profile stub), and automated test suites are
> operational and verified across both Native (`127.0.0.1:5173`) and Docker (`127.0.0.1:8080`) with identical
> `/api/v1/system/capabilities` schemas. Phases 4–12 domain laboratories remain explicitly phase-gated (zero
> fabricated metrics) until their respective phases pass acceptance tests. See
> [docs/PHASE_1_STATUS.md](docs/PHASE_1_STATUS.md), [docs/PHASE_2_STATUS.md](docs/PHASE_2_STATUS.md), and
> [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md).

---

## What ONYX is (and is not)

| ONYX **is** | ONYX **is not** |
|---|---|
| A controller for private Tor networks (`TestingTorNetwork`) built with Chutney-style configuration | A tool for interacting with, measuring or attacking the public Tor network |
| An emulator of network conditions using Linux network namespaces, veth, bridges and `tc netem` | A full discrete-event network simulator (ns-3, Shadow) |
| A packet-capture and metadata-analysis workbench built on tcpdump/TShark | A decryptor of Tor traffic — Tor payloads remain encrypted |
| A statistics engine for correlation, fingerprinting and attack-vs-defence comparison under declared assumptions | A deanonymization tool; correlation results are statistical evidence under lab assumptions, not proof of identity |

Every node, event, measurement and result carries an explicit **provenance** label —
`real`, `simulated` or `inferred` — and a record of whether emulated network conditions were active.
See [docs/TECHNICAL_DESIGN.md](docs/TECHNICAL_DESIGN.md#2-provenance-model).

---

## Documentation map

| Document | Purpose |
|---|---|
| [PROJECT_OVERVIEW.md](docs/PROJECT_OVERVIEW.md) | Vision, scope, real-vs-simulated boundaries, specification conflicts and resolutions |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Subsystems, process model, privilege separation, data flow, architecture decisions |
| [TECHNICAL_DESIGN.md](docs/TECHNICAL_DESIGN.md) | Data models, event model, API and WebSocket contracts, database schema, frontend state |
| [NETWORK_MODEL.md](docs/NETWORK_MODEL.md) | Shared topology model, Architect/Globe synchronization, namespaces, emulation, traffic generation |
| [TOR_INFRASTRUCTURE.md](docs/TOR_INFRASTRUCTURE.md) | Tor, Chutney, Stem, circuit monitoring, onion services, pluggable transports |
| [ATTACK_LABORATORY.md](docs/ATTACK_LABORATORY.md) | Adversary Model Engine, attack scenarios, correlation, fingerprinting, Sybil, availability |
| [DEFENCE_LABORATORY.md](docs/DEFENCE_LABORATORY.md) | Isolation, padding/shaping, resilience, configuration protection, attack-vs-defence workflow |
| [PACKET_INTELLIGENCE.md](docs/PACKET_INTELLIGENCE.md) | Capture architecture, TShark dissection, packet/segment/record/cell distinctions |
| [RESEARCH_METHODOLOGY.md](docs/RESEARCH_METHODOLOGY.md) | Statistics, measurement provenance, reproducibility, ML evaluation rules |
| [EXPERIMENT_CATALOGUE.md](docs/EXPERIMENT_CATALOGUE.md) | The 30 initial scenarios: methodology, prerequisites, measurements, limitations |
| [DEPLOYMENT_DOCKER.md](docs/DEPLOYMENT_DOCKER.md) | Docker Compose deployment, permissions, profiles, capability matrix |
| [DEPLOYMENT_NATIVE.md](docs/DEPLOYMENT_NATIVE.md) | Native Linux / VS Code deployment |
| [SECURITY_MODEL.md](docs/SECURITY_MODEL.md) | Threat model, isolation verification, privileged helper, cleanup, emergency stop |
| [DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md) | 13 phases, acceptance criteria, environment findings, risks, first milestone |
| [TESTING_STRATEGY.md](docs/TESTING_STRATEGY.md) | Test levels, per-phase test procedures, CI, lab integration tests |
| [USER_GUIDE.md](docs/USER_GUIDE.md) | How a researcher uses each section of the application |

---

## Quick start

### Native (Linux, VS Code)

```bash
# One-command workspace setup (creates .env, backend/.venv, frontend deps, and runs check_env)
./scripts/setup_native.sh

# Terminal 1 — backend (http://127.0.0.1:8000, API docs at /docs)
cd backend
source .venv/bin/activate
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Terminal 2 — frontend (http://127.0.0.1:5173)
cd frontend
npm run dev
```

### Docker

```bash
cp .env.example .env
docker compose up -d --build                      # frontend http://127.0.0.1:8080, backend http://127.0.0.1:8000
docker compose --profile netlab up -d --build     # adds least-privilege labd container (Phase 2 stub; RPC in Phase 7)
docker compose exec backend python -m app.cli check-env
docker compose exec backend python -m app.cli token
docker compose --profile netlab down
docker compose logs -f
```

### Verification

```bash
backend/.venv/bin/python scripts/verify_phase2.py   # full Docker + netlab + persistence + Native parity check
```

### Ports

| Component | Native | Docker (host side) |
|---|---|---|
| Frontend | `127.0.0.1:5173` (Vite dev server) | `127.0.0.1:8080` (nginx) |
| Backend API + WebSocket | `127.0.0.1:8000` | `127.0.0.1:8000` |
| Lab daemon | Unix socket `$ONYX_RUNTIME_DIR/labd.sock` | Unix socket on shared volume `onyx-run` |

All listeners bind to loopback by default.

---

## Safety statement

ONYX must only be used against infrastructure it creates itself. Tor processes launched by ONYX run
with `TestingTorNetwork 1`, private directory authorities only, and exit policies restricted to the lab
address space. The platform refuses to start network experiments whose isolation it cannot verify.
See [docs/SECURITY_MODEL.md](docs/SECURITY_MODEL.md).

## License

See [LICENSE](LICENSE).
