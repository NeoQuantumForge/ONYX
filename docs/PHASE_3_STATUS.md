# ONYX — Phase 3 Implementation Status & Verification Report

**Status:** Phase 3 (Frontend Foundation) complete and verified on `2026-12-08`.  
**Host Verified:** Ubuntu 26.04.1 LTS (Linux 7.0.0-44-generic), Python `3.14.4` (native) / `3.12.16` (Docker), Node.js `v22.22.1`, Docker Engine `29.1.3`, Docker Compose `v2.40.3`.

---

## 1. Completed & Verified Deliverables

| Deliverable | Implementation | Verification Evidence |
|---|---|---|
| **OpenAPI-Generated TypeScript API Contract** | Added typed Pydantic response models (`backend/app/api/schemas.py`, wired across `system.py`, `auth.py`, `events.py`), `python -m app.cli openapi`, `scripts/gen_types.sh` (`openapi-typescript`), generated `frontend/src/types/openapi.generated.ts`, and mapped `frontend/src/types/api.ts` directly to `components["schemas"]` | `./scripts/gen_types.sh --check` passes (`0` drift); backend `test_openapi_schema_exposes_typed_phase1_to_3_contracts` passes |
| **Design Tokens & Component Library** | Formalized navy/charcoal & cyan CSS custom properties + shared status palette (`tailwind.config.js`, `src/index.css`); reusable `src/components/ui/` library: `Panel`, `MetricTile` (hover source attribution & `—` empty/gated states), `StatusBadge`, `ProvenanceBadge` (`REAL`/`SIM`/`INFERRED` + `⚙ EMULATED`), sortable/searchable `DataTable`, and Recharts `LiveTimeSeriesChart` | Typecheck, ESLint, Vitest component tests, and live visual review in browser pass |
| **Modular Zustand Stores & Hardened Single WebSocket Client** | Split state per `ARCHITECTURE.md §7` into `eventStore` (monotonic seq-ordered deduplicating ring buffer), `metricsStore` (bounded live series seeded from REST snapshot), `systemStore`, `uiStore` (shared `selectedInspection` & `selectedNodeId`), plus empty Phase 4–12 foundation stores (`topologyStore`, `runtimeStore`, `experimentStore`). Hardened `services/ws.ts` with exponential backoff, heartbeat ping/pong timeout detection, `snapshot_required` resync, and `since_seq` replay + REST reconciliation on reconnect | 6/6 store & WS-lifecycle Vitest tests pass (`stores.test.ts`); live backend-kill → disconnect → restart → reconnect verified both programmatically (`scripts/verify_phase3.py`) and in a live browser tab (`0` duplicate events) |
| **App Shell, 17-Section Navigation, Shared Inspector & Bottom Drawer** | `AppShell.tsx` + `InspectorPanel.tsx`: top header with topology/experiment context, live WS status pill + seq counter, active profile, operator session unlock, always-visible red **Emergency Stop** with confirmation banner; live WebSocket disconnected/reconnecting alert banner with `Retry Now`; all 17 spec sections (`Overview`, `Event Timeline`, `Settings` active; 14 sections render honest `PhaseGatePage` with `"Not implemented in this phase"` and live host prerequisite checks); collapsible Right Inspector sharing selection across views; expandable Bottom Event Drawer | Verified in `App.test.tsx` and live browser walkthrough |
| **Overview Dashboard, Event Timeline & Settings** | `OverviewPage.tsx` bound strictly to `/api/v1/system/*` + live 2 s WebSocket `psutil` metrics with Recharts CPU % & Available RAM MiB charts, hover source attribution on every tile, searchable/sortable capability & binary `DataTable`s, and honest `— (Phase N)` tiles; `EventTimelinePage.tsx` with `category`, `severity`, `mode`, text search, pause/resume buffering, and server-filtered history sync; `SettingsPage.tsx` with session auth, profile switcher, admission preview, and diagnostics | Dashboard values verified against live `/api/v1/system/health` and `/api/v1/system/resources` in browser; `0` console errors |
| **ESLint & CI Guard Against Fabricated Numeric Mock Data** | Added ESLint 9 flat config (`frontend/eslint.config.js` forbidding `Math.random()` in pages) and `scripts/check_no_fake_data.py` (`npm run lint:no-fake-data`) scanning `frontend/src/pages/` for mock identifiers, `Math.random()`, hard-coded telemetry object literals, hard-coded series tuples, and hard-coded JSX metric values | `npm run lint` and `npm run lint:no-fake-data` pass with `0` issues; `test_no_fake_data_guard_passes_on_real_pages_and_blocks_fabricated_metrics` confirms all 5 synthetic violation patterns are caught |

---

## 2. Live Verification Evidence

### 2.1 End-to-End Automated Script (`scripts/verify_phase3.py`)

Command:
```bash
backend/.venv/bin/python scripts/verify_phase3.py
```

Observed results:
1. **OpenAPI Type Sync & No-Fake-Data Guard:** `./scripts/gen_types.sh --check` → `OK`; `scripts/check_no_fake_data.py` → `0` violations.
2. **Frontend Static, Test & Build Pipeline:** `tsc --noEmit`, `eslint .`, `vitest run` (13/13 passed), and `vite build` all passed cleanly.
3. **Live Native Proxy + WebSocket Metrics + Backend Restart/Reconnect:**
   - Observed live `psutil` WebSocket series: `["host_cpu_percent", "host_ram_available_mib"]`.
   - Initial head sequence: `3`; after backend stop, restart, and live profile change mutations while disconnected, reconnecting with `since_seq: 3` replayed strictly unique monotonic sequences `[4, 5, 6, 7]` (`new_head_seq: 7`, zero duplicates).
4. **Docker Compose Rebuild & Health Check:**
   - `docker compose up -d --build` built the updated Phase 3 Recharts/TypeScript frontend and backend cleanly; `http://127.0.0.1:8080/healthz` and `/api/v1/system/health` returned `200 OK` (`status: ok`, SQLite WAL healthy), followed by clean `docker compose down`.

### 2.2 Live Browser E2E Verification (`http://127.0.0.1:5173`)

Verified interactively in a real browser against the live native backend + Vite proxy (`0` console/page errors throughout):
1. **API-to-Dashboard Parity:**
   - `/api/v1/system/health` (`status: ok`, `sqlite (wal)`, `active_profile: lightweight`, `as_of_seq: 9`) matched the Overview `Control Plane & DB` tile, header `CONNECTED | seq #9`, and `Profile: lightweight`.
   - `/api/v1/system/resources` (`cpu_logical_cores: 16`, `effective_tor_process_ceiling: 12`, `min_free_ram_reserve_bytes: 2.50 GiB`) matched `Host CPU Utilization` (`16 logical threads`), `Host Available RAM`, and `Dynamic Tor Budget` (`12 daemons · reserve 2.50 GiB`).
   - Both Recharts live area charts (`Host CPU Utilization` and `Host Available RAM`) rendered SVG series updating live over WebSocket (growing from `4` → `9` → `35` → `63` samples).
   - All 6 Phase 4–10 tiles displayed honest `— (Phase N)` placeholders.
2. **Inspector, Bottom Drawer, Event Timeline & Phase Gate:**
   - Clicking `traffic_emulation` opened the shared Right Inspector showing `UNAVAILABLE`, `REAL`, status reason, and Phase 7 remedy.
   - Expanding the Bottom Event Drawer displayed `#9` down to `#1` in order.
   - Event Timeline filtered cleanly by `category=system` and rendered full Event Envelope JSON.
   - Navigating to `Network Architect` rendered `SCHEDULED FOR PHASE 4`, `Not implemented in this phase`, and `Host Prerequisite: topology_architect (HOST READY)` with zero fabricated charts/tables.
3. **Live Backend Kill → Disconnected State → Restart → Automatic Reconnect (No Reload):**
   - Killing the live Uvicorn backend immediately transitioned the open tab to `DISCONNECTED | seq #9`, displayed `[data-testid="ws-disconnected-banner"]` (`Backend stream DISCONNECTED (attempt #5) — live updates paused; events will resume automatically from seq #9 without duplicates.` + `Retry Now`), and marked both charts `STALE`.
   - Restarting the backend automatically transitioned the same tab back to `CONNECTED | seq #10`, cleared the disconnected banner and `STALE` badges, resumed live chart samples, and showed Event Timeline sequence numbers `[10, 9, 8, 7, 6, 5, 4, 3, 2, 1]` with **`0` duplicates**.

### 2.3 Automated Static & Test Suites

| Command | Result |
|---|---|
| `cd backend && .venv/bin/pytest -v` | **23 passed, 0 failed, 0 skipped** (includes 2 new Phase 3 OpenAPI contract & no-fake-data guard tests) |
| `cd backend && .venv/bin/ruff check . ../scripts/check_no_fake_data.py ../scripts/verify_phase3.py` | **0 issues** |
| `cd backend && .venv/bin/mypy app/core labd` | **0 issues across 14 source files** (strict mode) |
| `cd frontend && npm run typecheck && npm run lint && npm run lint:no-fake-data && npm run gen:types:check` | **All clean (`0` errors, `0` warnings)** |
| `cd frontend && npm test && npm run build` | **13/13 Vitest passed (`stores.test.ts` + `App.test.tsx`), production `vite build` succeeded with code-split `recharts` chunk** |

---

## 3. What Works vs. Remaining Work

- **Works (Verified):** Full Phase 3 Frontend Foundation — OpenAPI-generated TypeScript API contracts, navy/charcoal + cyan design tokens, reusable UI component library including Recharts live time-series charts, modular Zustand stores, hardened single WebSocket client with automatic disconnect detection and duplicate-free `since_seq` reconnect, 17-section navigation shell with honest `"Not implemented in this phase"` gating for Phases 4–12, shared collapsible Right Inspector, expandable Bottom Event Drawer, live Overview/Event Timeline/Settings pages, Emergency Stop flow, ESLint + CI no-fake-data guard, and verified Docker + Native parity.
- **Remaining / Next Phase:** Proceed to **Phase 4 (Network Architect)** — versioned topology/node/link DB models & CRUD API with optimistic concurrency (`If-Match` / `409`), topology validation rules, lossless JSON/YAML import/export, and React Flow 2D editor feeding `topologyStore`.
