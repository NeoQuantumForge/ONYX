# ONYX — Phase 1 Implementation Status & Verification Report

**Status:** Phase 1 (Project Foundation) complete and verified on `2026-12-08`.  
**Host Verified:** Ubuntu 26.04.1 LTS (Linux 7.0.0-44-generic), Python 3.14.4, Node.js v22.22.1, Intel Core i7-13620H / 16 GB RAM (14 GiB usable).

---

## 1. Completed & Verified Components

| Component | Implementation | Verification Evidence |
|---|---|---|
| **Configuration & Filesystem Safety** | `backend/app/core/config.py` (`pydantic-settings`, `ONYX_*` prefix, `/proc/mounts` POSIX filesystem detector, `0700` permission check, 76-byte `AF_UNIX` path budget, RFC 1918 CIDR & loopback bind checks) | Unit tests pass; refuses `ntfs3` (`/mnt/Data`) and accepts `ext4`/`tmpfs` |
| **Structured Logging & Errors** | `backend/app/core/logging.py` (`structlog` JSON/console + rotating log file + `X-Request-ID` `contextvars`), `core/errors.py` (RFC 9457 `application/problem+json`) | Verified in API integration tests |
| **Provenance Enforcement** | `backend/app/core/provenance.py` (`Mode`: `real`, `simulated`, `inferred`; module-scoped `ProvenanceWriter` blocking simulation/analytics modules from writing `real` data) | Unit tests verify `ProvenanceViolationError` on disallowed modes |
| **Database & Migrations** | `backend/app/database/` (async SQLAlchemy 2.1 + `aiosqlite` WAL mode, serialized SQLite write lock, `UTCDateTime` portable decorator, Alembic baseline `0001_phase1_foundation`, repository boundary) | 30 concurrent async event publishes complete with strictly monotonic `seq` (`1..30`) and zero `SQLITE_BUSY` errors |
| **Transactional Outbox & Event Bus** | `backend/app/core/events.py` & `event_types.py` (`stage_in_tx` atomic outbox commit + `fanout`, payload schema registry, `since_seq` replay, `snapshot_required` fallback, coalesced `metrics` stream) | Outbox rollback test proves domain failure rolls back staged events; WS reconnect test proves lossless, duplicate-free replay |
| **Background Worker Pool** | `backend/app/core/jobs.py` (`ProcessPoolExecutor` with bounded `OMP_NUM_THREADS`/`OPENBLAS_NUM_THREADS` and startup orphan job crash recovery) | Integration test verifies worker executes in separate PID with bounded threads and reconciles orphaned `running` jobs |
| **Authentication & CSRF Protection** | `backend/app/core/security.py` & `api/routes/auth.py` (`0600` local bootstrap token → `POST /api/v1/auth/exchange` → `HttpOnly; SameSite=Strict` cookie + `X-ONYX-CSRF` header, plus `Bearer` CLI support and WS `Origin` check) | Integration tests confirm forged `Origin`/`Host` `GET` cannot obtain token, missing CSRF returns `403`, cross-site Origin returns `403` |
| **System, Capabilities & Resource Telemetry** | `infrastructure/capabilities.py`, `monitoring/resources.py` (`psutil` sampler + dynamic Tor process & capture disk admission budgets), `/api/v1/system/health\|capabilities\|resources\|environment\|diagnostics\|profile\|panic`, `/api/v1/events`, `/ws`, `app/cli.py` | Tested via `pytest`, `scripts/check_env.py`, and live Uvicorn + Vite proxy smoke test |
| **Frontend Workspace Shell** | `frontend/src/` (React 18 + TypeScript + Vite 6 + Tailwind + Zustand): 17-section spec navigation, live **Overview**, **Event Timeline**, **Settings**, provenance badges, Emergency Stop, operator session unlock modal, honest **Phase Gate** panels for Phase 4–12 sections | `tsc --noEmit` clean, 5 Vitest tests pass, production `vite build` succeeds, live HTTP + WebSocket proxy verified |
| **Deployment & VS Code Scaffolding** | `Dockerfile.backend`, `Dockerfile.frontend`, `deployment/docker/nginx.conf`, `docker-compose.yml`, `.dockerignore`, `.env.example`, `scripts/setup_native.sh`, `scripts/check_env.py`, `.vscode/*` | Native scripts tested; Docker files prepared (live container build awaits `docker.io` installation on host) |

---

## 2. Audit Corrections Applied in Phase 1

1. **F02 / F21 (Auth & CSRF):** Replaced unauthenticated `GET` token bootstrap and Docker nginx token injection with `0600` bootstrap token exchange (`POST /api/v1/auth/exchange`) setting an `HttpOnly; SameSite=Strict` cookie + `X-ONYX-CSRF` validation.
2. **F07 (SQLite WAL on NTFS & Transactional Outbox):** Relocated default native `ONYX_DATA_DIR` to POSIX `~/.local/state/onyx/data` (ext4), serialized SQLite writes with `busy_timeout=30000`, and implemented atomic `stage_in_tx` transactional outbox event persistence.
3. **F08 (Event-loop isolation & Dynamic Admission):** Added `ProcessPoolExecutor` `JobRunner` with bounded BLAS/OpenMP threads and replaced static process limits with live RAM/disk reserve calculations in `monitoring/resources.py`.
4. **F10 (Snapshot Cursor & WebSocket Framing):** Added `as_of_seq` to all REST state snapshots and separated reliable `events` queues from coalesced lossy `metrics` delivery on `/ws`.
5. **F19 (Platform Self-Observability):** Added `GET /api/v1/system/diagnostics` exposing Event Bus counters, SQLite write latency, and worker-pool status.

---

## 3. Python 3.14 Compatibility Spike Results

Tested on host Python `3.14.4` in an isolated virtual environment:
- **Backend core stack:** `fastapi 0.165.2`, `uvicorn 0.56.0`, `pydantic 2.14.4`, `SQLAlchemy 2.1.10`, `aiosqlite 0.22.1`, `alembic 1.20.1`, `structlog 26.1.0`, `psutil 7.2.2` — all installed from binary wheels and passing all tests.
- **Future phase libraries:** `stem 1.8.2`, `numpy 2.5.5`, `scipy 1.18.1`, `pandas 3.1.2`, `scikit-learn 1.9.1` — all install and import cleanly on Python 3.14.4. Per the architecture audit, Phase 6 will still introduce a clean `TorControlClient` async protocol interface so Tor 0.4.9 control connections do not spawn 2 threads per daemon.

---

## 4. Remaining Limitations & Prerequisites for Subsequent Phases

- **Host packages not yet installed (require `sudo apt install`):**
  - `docker.io` — required before running live `docker compose up --build` verification in Phase 2 (`Dockerfile.backend`, `Dockerfile.frontend`, and `docker-compose.yml` are already authored).
  - `tor` (`0.4.9.11`) and `obfs4proxy` (`0.0.14`) — required for Phase 6 private Tor network deployment (`loopback_tor` currently reports `available: false` with exact install remedy in `/api/v1/system/capabilities`).
  - `tshark` / `dumpcap` (`4.6.4`) and `ethtool` — required for Phase 7–8 packet capture and veth offload control.
- **Gated UI Sections:** Sections scheduled for Phases 4–12 explicitly render `PhaseGatePage` with live host prerequisite checks rather than placeholder metrics.
