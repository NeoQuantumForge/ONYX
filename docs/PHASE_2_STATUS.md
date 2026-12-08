# ONYX — Phase 2 Implementation Status & Verification Report

**Status:** Phase 2 (Dual Deployment — Docker + Native Linux / VS Code) complete and verified on `2026-12-08`.  
**Host Verified:** Ubuntu 26.04.1 LTS (Linux 7.0.0-44-generic, cgroup v2), Docker Engine `29.1.3`, Docker Compose `v2.40.3`, Python `3.14.4` (native) / `3.12.16` (Docker), Node.js `v22.22.1`, Tor `0.4.9.11`, `obfs4proxy` `0.0.14`, TShark `4.6.4`, `ethtool` `6.19`, `nftables` `1.1.6`.

---

## 1. Completed & Verified Deliverables

| Deliverable | Implementation | Verification Evidence |
|---|---|---|
| **Backend Container (`Dockerfile.backend`)** | `python:3.12-slim` with `DEBIAN_FRONTEND=noninteractive`, `tor`, `tor-geoipdb`, `obfs4proxy`, `tshark`, `tcpdump`, `iproute2`, `ethtool`, non-root `onyx` user (`ONYX_UID`/`ONYX_GID`), `0700` `/run/onyx`, single-worker Uvicorn, Python `urllib` healthcheck | Builds cleanly; `onyx-backend-1` reaches `(healthy)` in ~5–6 s; runs with `cap_drop: [ALL]`, `no-new-privileges:true`, `read_only: true`, `/tmp` tmpfs, POSIX ext4 volumes |
| **Frontend Container & Reverse Proxy (`Dockerfile.frontend`, `deployment/docker/nginx.conf`)** | `node:22-alpine` build stage → `nginxinc/nginx-unprivileged:1.27-alpine`; proxies `/api/` and `/ws` (with WebSocket upgrade & `Origin` forwarding) to `backend:8000`; security headers; `default_type text/plain` on `/healthz`; zero proxy-side token injection (audit F02) | Builds cleanly; runs with `cap_drop: [ALL]`, `no-new-privileges:true`, `read_only: true` + tmpfs (`/tmp`, `/var/cache/nginx`); serves SPA on `127.0.0.1:8080`; `/healthz` returns single `text/plain` `Content-Type` |
| **Compose Stack & `netlab` Profile Stub (`docker-compose.yml`, `deployment/docker/labd.Dockerfile`, `backend/labd/`)** | Default profile (`backend` + `frontend`, loopback-only host bindings `127.0.0.1:8000` / `127.0.0.1:8080`, named POSIX volumes `onyx-db` & `onyx-run`) + `netlab` profile `labd` container (`network_mode: none`, `privileged: false`, `cap_drop: [ALL]`, `cap_add: [NET_ADMIN, NET_RAW, SYS_ADMIN]`, `read_only: true`, `stop_grace_period: 30s`, `python -m labd.healthcheck`) | `docker compose --profile netlab up -d --build` reaches `(healthy)` for all 3 services; `labd` verifies `CapEff = 0000000000203000` (only the 3 granted caps, `privileged_detected: false`) and `interfaces = ['lo']`; intentionally does **not** bind `labd.sock` so Phase 7 features stay honestly gated |
| **Native Setup & Capability Detection (`scripts/setup_native.sh`, `scripts/check_env.py`, `backend/app/infrastructure/capabilities.py`)** | Clean native setup supporting custom `ONYX_VENV`, non-destructive `requirements.lock` handling (`--update-lock` opt-in), `npm ci`, Python/Node checks; `dumpcap` probe recognizes restricted-ACL `/usr/bin/dumpcap` installed by Ubuntu `tshark` | `bash -n scripts/setup_native.sh` clean; `scripts/check_env.py` reports all installed host tools including `/usr/bin/dumpcap`, `tor`, `obfs4proxy`, `tshark`, `nft`, `ethtool`, `docker` |
| **VS Code Developer Workflow (`.vscode/*`)** | `launch.json` (`Backend: FastAPI (Uvicorn)`, `Backend: Pytest (Current File/All)`, `Frontend: Chrome against Vite` with `preLaunchTask: frontend: dev`, `Full Stack: Backend + Frontend` compound with `stopAll: true`), `tasks.json`, `settings.json`, `extensions.json` | Validated by automated JSON/schema consistency test (`test_vscode_configurations_are_valid_and_consistent`) |
| **Automated Deployment Tests & E2E Verifier** | `backend/app/tests/test_deployment.py` + `scripts/verify_phase2.py` | Full test suite + live end-to-end verification pass (see Section 2) |

---

## 2. Live Verification Evidence

### 2.1 End-to-End Dual-Deployment Script (`scripts/verify_phase2.py`)

Command:
```bash
backend/.venv/bin/python scripts/verify_phase2.py
```

Observed results:
1. **Docker default + `netlab` stack startup:** `backend`, `frontend`, and `labd` all built and reached `healthy`.
2. **Nginx proxy, auth/CSRF, and WebSocket (`http://127.0.0.1:8080`):**
   - `GET /healthz` → `200 OK`, single `Content-Type: text/plain` header.
   - `GET /` → `200 OK`, ONYX SPA HTML served.
   - `GET /api/v1/system/health` → `status: ok`, SQLite WAL healthy.
   - `POST /api/v1/auth/exchange` → `200 OK`, sets `HttpOnly; SameSite=Strict` `onyx_session` cookie + CSRF token.
   - `PUT /api/v1/system/profile` without `X-ONYX-CSRF` → `403 Forbidden`; with valid `X-ONYX-CSRF` → `200 OK` (`profile: research`, `as_of_seq: 7`).
   - `ws://127.0.0.1:8080/ws` (`Origin: http://127.0.0.1:8080`, subprotocol `onyx.v1`) → received live `event` replay frames, `subscribed`, and `pong`.
3. **Least-privilege `labd` (`netlab` profile stub):**
   - `status: phase2_stub`, `rpc_implemented: false`, `required_present: true`, `privileged_detected: false`, `cap_eff_hex: 0000000000203000`, `network.interfaces: ['lo']` (`loopback_only: true`).
   - Backend `GET /api/v1/system/capabilities` confirmed `labd_reachable: false` (no false Phase 7 claim).
4. **Volume persistence across `docker compose down` → `docker compose up -d`:**
   - Persisted `active_profile = "research"` and strictly monotonic event sequence (`as_of_seq: 7 -> 9`) across container teardown and recreation, then cleanly restored `lightweight`.
5. **Native stack (`http://127.0.0.1:5173` → `127.0.0.1:8000`) & schema parity:**
   - Vite dev server served SPA and proxied `/api/v1/*` and `/ws` (`['event', 'subscribed', 'pong']`).
   - `/api/v1/system/capabilities` JSON schema matched 100% between Docker and Native (`14` tools, `9` features, identical field keys).

### 2.2 Automated Static & Test Suites

| Command | Result |
|---|---|
| `cd backend && .venv/bin/pytest -v` | **21 passed, 0 failed, 0 skipped** (includes 5 new Phase 2 deployment/security/VS Code/labd tests) |
| `cd backend && .venv/bin/ruff check . ../scripts/verify_phase2.py` | **0 issues** |
| `cd backend && .venv/bin/mypy app/core labd` | **0 issues across 14 source files** (strict mode) |
| `cd frontend && npm run typecheck && npm test && npm run build` | **`tsc --noEmit` clean, 5/5 Vitest passed, production `vite build` succeeded** |
| `docker compose config --quiet && docker compose --profile netlab config --quiet` | **Valid** |

---

## 3. Engineering Findings Recorded During Phase 2

1. **Nginx `/healthz` duplicate `Content-Type` header:** Caught during live curl inspection (`add_header Content-Type` appended a second header alongside `application/octet-stream`); fixed via `default_type text/plain;`.
2. **`CAP_DAC_OVERRIDE` drop on `labd` vs `0700` `/run/onyx`:** Because `labd` runs with `cap_drop: [ALL]` + `cap_add: [NET_ADMIN, NET_RAW, SYS_ADMIN]` (`CapEff = 0000000000203000`), uid 0 in `labd` cannot bypass DAC permissions on a `0700` directory owned by uid `1000`. Documented in `docs/DEPLOYMENT_DOCKER.md §5` so Phase 7 provisions a dedicated socket subdirectory or group-writable runtime layout while keeping per-Tor `DataDirectory` directories strictly `0700`.
3. **Ubuntu `dumpcap` restricted permissions:** Installing `tshark` with non-root capture disabled (as recommended in `docs/DEPLOYMENT_NATIVE.md`) leaves `/usr/bin/dumpcap` unreadable for execute by `other` (`rwxr-xr--+ root:wireshark`). Updated `probe_tool(..., allow_restricted_install=True)` for `dumpcap` so host capability reports accurately reflect that `dumpcap` is installed for `onyx-labd`.
4. **VS Code `launch.json` compound schema:** Moved `preLaunchTask: "frontend: dev"` from the `compounds` entry (where VS Code ignores/rejects it) onto `Frontend: Chrome against Vite` inside the `Full Stack: Backend + Frontend` compound.

---

## 4. What Works vs. Remaining Work

- **Works (Verified):** Full Docker Compose deployment (`default` + `netlab` stub), read-only least-privilege containers, SQLite WAL persistence across restarts, Nginx reverse proxy + WebSocket + cookie/CSRF auth, Native Uvicorn + Vite stack, 100% `/api/v1/system/capabilities` schema parity, VS Code tasks/launch configs, and automated verification suite.
- **Note on IDE GUI check:** `.vscode/launch.json` and `.vscode/tasks.json` are schema-verified and consistent, and Uvicorn + Vite launch cleanly from those exact commands; interactive breakpoint stepping in the VS Code GUI should be exercised inside VS Code itself.
- **Next Phase:** Proceed to **Phase 3 (Frontend Foundation)** hardening/polish (generated OpenAPI TypeScript types, live resource charts, reconnect/disconnect UX tests, CI check against fabricated numeric mock data) or **Phase 4 (Network Architect)** as planned in `docs/DEVELOPMENT_ROADMAP.md`.
