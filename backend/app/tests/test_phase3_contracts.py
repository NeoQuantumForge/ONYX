"""Phase 3 contract tests: OpenAPI schema completeness, TS typegen sync, and no-fake-data guard."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[3]
GENERATED_TS = REPO_ROOT / "frontend" / "src" / "types" / "openapi.generated.ts"
PAGES_DIR = REPO_ROOT / "frontend" / "src" / "pages"
GUARD_SCRIPT = REPO_ROOT / "scripts" / "check_no_fake_data.py"


def _load_guard_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_no_fake_data", GUARD_SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    import sys

    sys.modules["check_no_fake_data"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.unit
def test_openapi_schema_exposes_typed_phase1_to_3_contracts() -> None:
    app = create_app()
    schema = app.openapi()
    schemas = schema["components"]["schemas"]

    required_schemas = {
        "HealthResponse",
        "CapabilityReportResponse",
        "ResourceSnapshotResponse",
        "EnvironmentSnapshotResponse",
        "DiagnosticsSnapshotResponse",
        "ProfileUpdateResponse",
        "PanicResponse",
        "AuthStatusResponse",
        "TokenExchangeResponse",
        "LogoutResponse",
        "EventsListResponse",
        "EventEnvelope",
        "Mode",
        "ResourceProfile",
        "EventCategory",
        "EventSeverity",
    }
    missing = required_schemas - set(schemas.keys())
    assert not missing, f"Missing typed OpenAPI schemas: {sorted(missing)}"

    assert GENERATED_TS.is_file(), "openapi.generated.ts missing; run scripts/gen_types.sh"
    ts_text = GENERATED_TS.read_text(encoding="utf-8")
    for name in required_schemas:
        assert f"{name}:" in ts_text, f"Generated TS file missing schema '{name}'"


@pytest.mark.unit
def test_no_fake_data_guard_passes_on_real_pages_and_blocks_fabricated_metrics() -> None:
    guard = _load_guard_module()

    # 1. Real ONYX pages must have zero violations
    real_violations = guard.scan_paths([PAGES_DIR])
    assert real_violations == [], f"Unexpected violations in real pages: {real_violations}"

    # 2. Synthetic / fabricated patterns must be caught reliably
    bad_samples = [
        ("math_random", "export function Bad() { const x = Math.random(); return <div>{x}</div>; }"),
        ("mock_ident", "const mockMetrics = [{ label: 'a' }];"),
        ("hardcoded_obj", "const item = { cpu_percent: 42.5, rtt_ms: 120 };"),
        (
            "hardcoded_series",
            "const pts = [['10:00:00', 12.4], ['10:00:02', 18.9]];",
        ),
        ("hardcoded_jsx", "export function Bad() { return <div><span>14.3%</span></div>; }"),
    ]
    for label, snippet in bad_samples:
        found = guard.scan_source(Path(f"synthetic_{label}.tsx"), snippet)
        assert len(found) >= 1, f"Guard failed to catch fabricated pattern '{label}'"
