---
title: "Deployment, Verification Lock & CI/CD"
cluster: "Frontend & Ops"
tags:
  - onyx/ops
  - onyx/docker
  - onyx/ci
---

# Dual Deployment, Verification Lock & CI/CD

## Deployment Modes
| Mode | Frontend | Backend | Kernel Netlab |
|---|---|---|---|
| **Native Linux** (`./scripts/setup_native.sh`) | `127.0.0.1:5173` (Vite) | `127.0.0.1:8000` (Uvicorn) | `$ONYX_RUNTIME_DIR/labd.sock` |
| **Docker Compose** (`--profile netlab`) | `127.0.0.1:8080` (Nginx) | `127.0.0.1:8000` | Shared volume `onyx-lab` (`labd` container) |

## Verification Lock (`make verify-all`)
1. **`make verify-native`:** OpenAPI TS sync, `ruff`, `mypy`, **121 `pytest` tests**, `tsc --noEmit`, `eslint`, `check_no_fake_data.py`, **68 `vitest` tests**, `vite build`.
2. **`make verify-docker`:** Boots `docker compose --profile netlab` and runs live `verify_phase14.py`–`verify_phase18.py`.
3. **`make verify-clean`:** Asserts `0` leaked `onyx-*` namespaces, `0` `ox*` links, `0` orphan Tor PIDs, and `labd clean=True`.
4. **GitHub Actions:** `ci.yml`, `codeql.yml` (SAST), and `dependabot.yml`.

## Connected Nodes
- [[Architecture Overview]] · [[onyx-labd Privileged Daemon]] · [[Security Hardening Audit (Phase 13)]] · [[Performance Profiling & Benchmarks]] · [[Phase 1-18 Engineering Roadmap]]
