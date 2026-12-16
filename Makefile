# ONYX — Root Verification & Build Automation Makefile (Phases 1–18 Complete Lock)

SHELL := /usr/bin/env bash
BACKEND_PYTHON := backend/.venv/bin/python
BASE_URL ?= http://127.0.0.1:8080

.PHONY: help verify-native verify-docker verify-clean verify-all

help:
	@echo "ONYX Verification Targets:"
	@echo "  make verify-native  - Run OpenAPI check, ruff, mypy, pytest, tsc, eslint, no-fake-data, vitest, vite build"
	@echo "  make verify-docker  - Build & boot Docker Compose --profile netlab and run live verifiers (Phases 14–18)"
	@echo "  make verify-clean   - Assert zero leaked onyx-* namespaces, ox* interfaces, orphan Tor PIDs & live frontend assets"
	@echo "  make verify-all     - Run complete end-to-end verification lock (native + docker + clean hygiene)"

verify-native:
	@echo "=== [1/3] ONYX Native Static, Unit, Integration & Build Verification ==="
	./scripts/gen_types.sh --check
	cd backend && .venv/bin/ruff check app labd
	cd backend && .venv/bin/mypy app/core app/geo app/api/routes/geo.py labd
	cd backend && .venv/bin/pytest -q
	cd frontend && npm run typecheck
	cd frontend && npm run lint
	cd frontend && npm run lint:no-fake-data
	cd frontend && npm test
	cd frontend && npm run build

verify-docker:
	@echo "=== [2/3] ONYX Docker Compose --profile netlab Live Stack Verification (Phases 14–18) ==="
	docker compose --profile netlab up -d --build --wait
	@TOKEN="$$(docker exec onyx-backend-1 cat /run/onyx/api-token)" && \
	$(BACKEND_PYTHON) scripts/verify_phase14.py --base-url $(BASE_URL) --token "$$TOKEN" && \
	$(BACKEND_PYTHON) scripts/verify_phase15.py --base-url $(BASE_URL) --token "$$TOKEN" && \
	$(BACKEND_PYTHON) scripts/verify_phase16.py --base-url $(BASE_URL) --token "$$TOKEN" && \
	$(BACKEND_PYTHON) scripts/verify_phase17.py --base-url $(BASE_URL) --token "$$TOKEN" && \
	$(BACKEND_PYTHON) scripts/verify_phase18.py --base-url $(BASE_URL) --token "$$TOKEN"

verify-clean:
	@echo "=== [3/3] ONYX Post-Verification Clean-State Hygiene Lock ==="
	$(BACKEND_PYTHON) scripts/verify_clean_state.py --base-url $(BASE_URL)

verify-all: verify-native verify-docker verify-clean
	@echo ""
	@echo "========================================================================"
	@echo "  ONYX PHASE 1–18 FULL SYSTEM VERIFICATION (make verify-all): PASSED"
	@echo "========================================================================"
