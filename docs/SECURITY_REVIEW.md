# ONYX — Phase 13 Security Review & Threat-Model Walk-Through

**Date:** `2026-12-15`  
**Scope:** Full walk-through against [`docs/SECURITY_MODEL.md`](SECURITY_MODEL.md) covering control-plane API, authentication/CSRF, privilege separation (`onyx-labd`), container hardening, Tor isolation, Lab-CA PKI, and third-party dependency audits (`pip-audit`, `npm audit`).

---

## 1. Dependency Vulnerability Audits

| Ecosystem | Tool | Baseline (Pre-Phase 13) | Remediation Applied | Post-Phase 13 Result |
|---|---|---|---|---|
| **Python Backend (`backend/.venv`)** | `pip-audit` | `0` known vulnerabilities | Added `pip-audit>=2.7` to `backend/requirements-dev.txt` and Phase 13 gate | **`0` vulnerabilities** |
| **Node.js Frontend (`frontend/`)** | `npm audit` | **6 vulnerabilities** (`2 critical` in `tinypool`/`vitest`, `1 high` in `vite`, `3 moderate` in `@vitest/mocker`/`esbuild`/`vite-node`) | Upgraded `vite` → `^8.4.3`, `vitest` → `^5.1.2`, `@vitejs/plugin-react` → `^6.3.1`; migrated `vite.config.ts` chunking to Rolldown `codeSplitting.groups` | **`0` vulnerabilities (`0` critical / `0` high / `0` moderate / `0` low)** |

---

## 2. Threat-Model Walk-Through & Remediations

| Threat / Control (`SECURITY_MODEL.md`) | Codebase Inspection Result | Phase 13 Hardening / Verification |
|---|---|---|
| **T1 — Privilege Escalation via `onyx-labd`** | Closed JSON-RPC allow-list over `AF_UNIX` (`0660`) with `SO_PEERCRED` UID checks; zero generic exec; `capdrop_exec` clears ambient/effective caps for children; Docker `labd` runs with `privileged: false`, `network_mode: none`, `cap_drop: [ALL]`, `cap_add: [NET_ADMIN, NET_RAW, SYS_ADMIN]` (`CapEff = 0000000000203000`). | Added Hypothesis RPC fuzz test (`test_phase13_torrc_public_network_isolation_and_labd_rpc_fuzzing`) confirming arbitrary methods and injected payloads are strictly rejected. |
| **T2 — Public Tor Network Leakage** | `audit_torrc()` rejects any non-lab `DirAuthority`, `FallbackDir`, `Bridge`, or non-lab `ExitPolicy`; `validate_bridge_line()` and `build_webtunnel_offline_plan()` enforce loopback / `ONYX_LAB_CIDR` containment. | Upgraded `validate_bridge_line()` and `webtunnel.py` to parse and enforce strict lab-CIDR / `*.onyx.lab` containment on WebTunnel `url=https://...` endpoints; verified public IPs (`8.8.8.8`) and domains (`example.com`) are rejected with `422`. |
| **T3 — Cross-Site Requests (CSRF) & DNS Rebinding** | `TrustedHostMiddleware` enforces `ONYX_ALLOWED_HOSTS`; `CORSMiddleware` restricts origins; state-changing endpoints require `Bearer` token OR `HttpOnly; SameSite=Strict` cookie + `X-ONYX-CSRF` + allowed `Origin`. | Verified by `test_phase13_security_headers_host_origin_csrf_and_token_rotation` (bad `Host` → `400`, bad `Origin` → `403`, wrong `X-ONYX-CSRF` → `403`, unauthenticated → `401`). |
| **T4 — Missing Security Headers in Native Mode & Nginx CSP** | **Finding (Medium):** Prior to Phase 13, `X-Content-Type-Options`, `X-Frame-Options`, and `Referrer-Policy` were only set in `nginx.conf` (absent in native Uvicorn mode), `nginx.conf` lacked `Content-Security-Policy` and `Permissions-Policy`, and `/api/v1/auth/*` lacked `Cache-Control: no-store`. | **Fixed:** Added defensive security headers middleware directly in `backend/app/main.py` (`nosniff`, `DENY`, `same-origin`, `Permissions-Policy`, `Cache-Control: no-store` on `/api/v1/auth/*`) and added strict CSP + `Permissions-Policy` + `client_max_body_size 132m` to `deployment/docker/nginx.conf`. |
| **T5 — Unbounded Upload Memory Exhaustion** | **Finding (Medium):** `POST /api/v1/captures/import` previously called `await file.read()` into memory before checking `MAX_IMPORT_BYTES`. | **Fixed:** Replaced with 1 MiB chunked streaming read in `backend/app/api/routes/captures.py`, aborting immediately with HTTP `413 CAPTURE_UPLOAD_TOO_LARGE` once `total_bytes > MAX_IMPORT_BYTES`. Verified in `test_phase13_capture_upload_limit_and_path_traversal_containment`. |
| **T6 — Bootstrap Token Lifecycle & Rotation** | **Finding (Low):** `TokenManager.rotate_token()` existed in `core/security.py` and `USER_GUIDE.md §3.17` documented rotation, but no REST endpoint or Settings UI action was exposed. | **Fixed:** Added `POST /api/v1/auth/rotate` (operator-authenticated, audit-logged, rotates `0600` file, invalidates prior sessions, refreshes caller cookie/CSRF without exposing raw token) and wired into `SettingsPage.tsx`. |
| **T7 — Subprocess Injection & Dangerous Sinks** | Audited entire `backend/app`, `backend/labd`, and `frontend/src`: **0** uses of `shell=True`, `yaml.load()`, `eval()`, `exec()`, `pickle`, `os.system()`, `dangerouslySetInnerHTML`, or `innerHTML`. | Confirmed clean by static code scan and `ruff`. |
| **T8 — Secret & Key Material Containment** | API bootstrap token (`0600`) and Phase 13 Lab-CA / WebTunnel private keys (`0600`) live strictly under POSIX `ONYX_RUNTIME_DIR` (`0700` dirs), never inside the git repo, database, or exported reports. | Verified `0o600` file mode assertions in `test_phase13_refinement.py` for both rotated API tokens and Lab-CA/leaf keys. |

---

## 3. Open High-Severity Findings

**Open Critical / High Findings:** **`0`**  
**Open Medium Findings:** **`0`** (all findings identified during the Phase 13 walk-through were remediated and covered by automated regression tests).
