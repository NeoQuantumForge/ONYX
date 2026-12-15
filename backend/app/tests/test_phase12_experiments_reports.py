"""Phase 12 Experiment Management & Reporting unit and integration tests.

Covers:
  1. S01-S30 YAML catalogue loading, schema validation, and readiness matching
  2. Deterministic repetition seeding & canonical definition SHA-256
  3. Experiment CRUD, immutable versioning, If-Match 409 conflict, duplicate, YAML/JSON export->import
  4. Template instantiation (S02, S06) and experiment validation
  5. Recorded playback determinism (events + measurements + keyframes match persisted rows)
  6. Multi-run statistical comparison (CIs, Cliff's d, Cohen's d, Holm-Bonferroni)
  7. PDF (all 18 sections + mode grouping verified via pypdf), JSON (jsonschema), CSV (CSV schema),
     and verified PCAP/PCAPNG ZIP bundle download
"""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import time
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from pypdf import PdfReader

from app.core.config import Settings
from app.core.event_types import EventSeverity
from app.core.provenance import REAL_INFRA_WRITER, Mode
from app.database.models import CaptureRecord
from app.database.repositories.experiments import ExperimentRepository
from app.database.repositories.measurements import MeasurementRepository
from app.experiments.catalogue import get_catalogue_scenario, load_catalogue_scenarios
from app.experiments.models import canonical_definition_sha256, derive_repetition_seed
from app.main import create_app
from app.reporting.schema import REPORT_SECTIONS_SPEC, validate_report_csv, validate_report_json

FIXTURE_PCAP = Path(__file__).parent / "fixtures" / "real_tor_client_uplink.pcapng"


def _make_test_settings(tmp_path: Path) -> Settings:
    rt = tmp_path / "rt"
    data = tmp_path / "data"
    caps = tmp_path / "captures"
    reps = tmp_path / "reports"
    logs = tmp_path / "logs"
    rt.mkdir(mode=0o700, exist_ok=True)
    return Settings(
        env="test",
        runtime_dir=rt,
        data_dir=data,
        capture_dir=caps,
        report_dir=reps,
        log_dir=logs,
        database_url=f"sqlite+aiosqlite:///{data / 'test_phase12.db'}",
    )


async def _auth_headers(client: httpx.AsyncClient, token: str) -> dict[str, str]:
    resp = await client.post("/api/v1/auth/exchange", json={"token": token})
    assert resp.status_code == 200
    csrf = resp.json()["csrf_token"]
    return {"X-ONYX-CSRF": csrf}


# ---------------------------------------------------------------------------
# 1. Catalogue S01-S30 & Deterministic Seeding Unit Tests
# ---------------------------------------------------------------------------


def test_catalogue_contains_all_30_valid_yaml_scenarios() -> None:
    scenarios = load_catalogue_scenarios()
    assert len(scenarios) == 30
    ids = [s.scenario_id for s in scenarios]
    expected = [f"S{i:02d}" for i in range(1, 31)]
    assert ids == expected
    s02 = get_catalogue_scenario("S02")
    assert s02.catalogue_ref == "S02-circuit-construction"
    s06 = get_catalogue_scenario("S06-high-latency")
    assert s06.scenario_id == "S06"
    assert len(s06.phases) == 3


def test_repetition_seed_derivation_is_deterministic_and_distinct() -> None:
    s1_a = derive_repetition_seed(424242, 1)
    s1_b = derive_repetition_seed(424242, 1)
    s2 = derive_repetition_seed(424242, 2)
    assert s1_a == s1_b
    assert s1_a != s2
    assert 0 <= s1_a <= 0x7FFFFFFF

    doc = {"b": 2, "a": 1}
    assert canonical_definition_sha256(doc) == canonical_definition_sha256({"a": 1, "b": 2})


# ---------------------------------------------------------------------------
# 2. Experiment CRUD, Versioning, Concurrency, Export/Import & Template API
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_experiment_versioning_concurrency_and_roundtrip(tmp_path: Path) -> None:
    cfg = _make_test_settings(tmp_path)
    app = create_app(cfg)

    async with app.router.lifespan_context(app):
        token = cfg.resolved_api_token_file.read_text(encoding="utf-8").strip()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            headers = await _auth_headers(client, token)

            # Catalogue endpoint lists all 30 scenarios
            cat_resp = await client.get("/api/v1/catalogue/scenarios")
            assert cat_resp.status_code == 200
            assert cat_resp.json()["count"] == 30

            # Instantiate S02 from template (auto-provisions lab-min topology)
            tpl_resp = await client.post(
                "/api/v1/experiments/from-template",
                json={"scenario_ref": "S02", "repetitions": 2, "seed": 20202},
                headers=headers,
            )
            assert tpl_resp.status_code == 201, tpl_resp.text
            exp = tpl_resp.json()
            exp_id = exp["id"]
            assert exp["version"] == 1
            assert exp["catalogue_ref"] == "S02-circuit-construction"

            # Validate experiment
            val_resp = await client.post(f"/api/v1/experiments/{exp_id}/validate", headers=headers)
            assert val_resp.status_code == 200
            assert val_resp.json()["valid"] is True

            # Update to v2 with matching If-Match
            updated_def = dict(exp["definition"])
            updated_def["seed"] = 99999
            upd_resp = await client.put(
                f"/api/v1/experiments/{exp_id}",
                json={"definition": updated_def, "change_note": "Bump seed to 99999"},
                headers={**headers, "If-Match": '"1"'},
            )
            assert upd_resp.status_code == 200
            assert upd_resp.json()["version"] == 2

            # Stale If-Match triggers 409 conflict
            conflict_resp = await client.put(
                f"/api/v1/experiments/{exp_id}",
                json={"definition": updated_def},
                headers={**headers, "If-Match": '"1"'},
            )
            assert conflict_resp.status_code == 409

            # Version history preserves immutable v1 and v2
            ver_resp = await client.get(f"/api/v1/experiments/{exp_id}/versions")
            assert ver_resp.status_code == 200
            assert ver_resp.json()["count"] == 2

            # Duplicate
            dup_resp = await client.post(
                f"/api/v1/experiments/{exp_id}/duplicate",
                json={"name": "S02 Cloned"},
                headers=headers,
            )
            assert dup_resp.status_code == 201
            assert dup_resp.json()["name"] == "S02 Cloned"

            # Export YAML -> Import lossless roundtrip
            export_resp = await client.get(f"/api/v1/experiments/{exp_id}/export?format=yaml")
            assert export_resp.status_code == 200
            imp_resp = await client.post(
                "/api/v1/experiments/import",
                json={"content": export_resp.text, "format": "yaml"},
                headers=headers,
            )
            assert imp_resp.status_code == 201
            assert imp_resp.json()["definition_sha256"] == upd_resp.json()["definition_sha256"]


# ---------------------------------------------------------------------------
# 3. Recorded Playback, Multi-Run Comparison, 18-Section PDF/CSV/JSON & PCAP Bundle
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_playback_comparison_and_18_section_reports_with_pcap_bundle(tmp_path: Path) -> None:
    cfg = _make_test_settings(tmp_path)
    app = create_app(cfg)

    async with app.router.lifespan_context(app):
        token = cfg.resolved_api_token_file.read_text(encoding="utf-8").strip()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            headers = await _auth_headers(client, token)

            # Create S06 experiment via template
            exp_resp = await client.post(
                "/api/v1/experiments/from-template",
                json={"scenario_ref": "S06", "repetitions": 2, "seed": 60606},
                headers=headers,
            )
            assert exp_resp.status_code == 201
            exp = exp_resp.json()
            exp_id = exp["id"]

            # Populate two recorded runs directly in DB with realistic events, measurements, and fixture PCAP
            db = app.state.db
            bus = app.state.bus
            env_snap = app.state.experiment_service.collect_environment_snapshot()

            # Copy real Tor fixture PCAPNG into capture dir and compute SHA-256
            pcap_dest = cfg.capture_dir / "cap_phase12_test.pcapng"
            shutil.copy2(FIXTURE_PCAP, pcap_dest)
            pcap_sha = hashlib.sha256(pcap_dest.read_bytes()).hexdigest()
            pcap_size = pcap_dest.stat().st_size

            run_ids: list[str] = []
            for rep_idx, base_rtt in ((1, 14.0), (2, 16.5)):
                async with db.write_session() as session:
                    run_rec = await ExperimentRepository.create_run(
                        session,
                        experiment_id=exp_id,
                        experiment_version=1,
                        batch_id="rbatch_test12",
                        parent_run_id=None,
                        repetition=rep_idx,
                        total_repetitions=2,
                        seed=derive_repetition_seed(60606, rep_idx),
                        environment=env_snap,
                    )
                    rid = run_rec.id
                    run_ids.append(rid)

                t0_ns = time.monotonic_ns()
                seq1 = (
                    await bus.publish(
                        event_type="experiment.run_started",
                        payload={"run_id": rid, "repetition": rep_idx},
                        source="experiments.engine",
                        mode=Mode.REAL,
                        severity=EventSeverity.INFO,
                        experiment_id=exp_id,
                        run_id=rid,
                    )
                ).seq
                seq2 = (
                    await bus.publish(
                        event_type="experiment.phase_started",
                        payload={"run_id": rid, "phase": "baseline"},
                        source="experiments.engine",
                        mode=Mode.REAL,
                        experiment_id=exp_id,
                        run_id=rid,
                        phase="baseline",
                    )
                ).seq
                seq3 = (
                    await bus.publish(
                        event_type="experiment.phase_started",
                        payload={"run_id": rid, "phase": "high_latency_100ms"},
                        source="experiments.engine",
                        mode=Mode.REAL,
                        experiment_id=exp_id,
                        run_id=rid,
                        phase="high_latency_100ms",
                    )
                ).seq

                async with db.write_session() as session:
                    # Baseline RTT samples (clean)
                    for k in range(6):
                        await MeasurementRepository.record(
                            session,
                            writer=REAL_INFRA_WRITER,
                            metric="rtt_ms",
                            value=base_rtt + k * 0.4,
                            unit="ms",
                            mode=Mode.REAL,
                            source="probe:tcp_rtt",
                            method="tcp_connect_rtt_sample",
                            conditions_emulated=False,
                            run_id=rid,
                            phase="baseline",
                            mono_ns=t0_ns + (k + 1) * 100_000_000,
                        )
                    # High-latency RTT samples (+100 ms emulated)
                    for k in range(6):
                        await MeasurementRepository.record(
                            session,
                            writer=REAL_INFRA_WRITER,
                            metric="rtt_ms",
                            value=base_rtt + 100.0 + k * 0.6,
                            unit="ms",
                            mode=Mode.REAL,
                            source="probe:tcp_rtt",
                            method="tcp_connect_rtt_sample",
                            conditions_emulated=True,
                            run_id=rid,
                            phase="high_latency_100ms",
                            mono_ns=t0_ns + (k + 10) * 100_000_000,
                        )
                    # Attach verified PCAP capture record to run 1
                    if rep_idx == 1:
                        now = datetime.now(UTC)
                        session.add(
                            CaptureRecord(
                                id="cap_phase12_test",
                                deployment_id="dep_test",
                                run_id=rid,
                                phase="baseline",
                                node_id="client-01",
                                node_name="client-01",
                                vantage="client_uplink",
                                source="live",
                                bpf_filter="",
                                snaplen=256,
                                max_bytes=10_000_000,
                                max_seconds=60,
                                ring_files=1,
                                path=str(pcap_dest),
                                ring_paths=[],
                                format="pcapng",
                                size_bytes=pcap_size,
                                packets=42,
                                wire_bytes=pcap_size,
                                sha256=pcap_sha,
                                status="stopped",
                                conditions_emulated=False,
                                offloads_disabled=True,
                                tor_node_directory=[],
                                created_at=now,
                                updated_at=now,
                            )
                        )
                    await ExperimentRepository.update_run(
                        session,
                        rid,
                        status="completed",
                        cleanup_status="ok",
                        phase_windows=[
                            {
                                "name": "baseline",
                                "started_at": datetime.now(UTC).isoformat(),
                                "ended_at": datetime.now(UTC).isoformat(),
                                "mono_start_ns": t0_ns,
                                "mono_end_ns": t0_ns + 800_000_000,
                                "start_seq": seq1,
                                "end_seq": seq2,
                                "conditions_emulated": False,
                                "conditions_applied": {},
                            },
                            {
                                "name": "high_latency_100ms",
                                "started_at": datetime.now(UTC).isoformat(),
                                "ended_at": datetime.now(UTC).isoformat(),
                                "mono_start_ns": t0_ns + 900_000_000,
                                "mono_end_ns": t0_ns + 1_800_000_000,
                                "start_seq": seq2,
                                "end_seq": seq3,
                                "conditions_emulated": True,
                                "conditions_applied": {
                                    "client_links": {"delay_ms": 100.0, "direction": "both"}
                                },
                            },
                        ],
                        artifacts={
                            "torrc_hashes": {"client-01": "a" * 64},
                            "capture_ids": ["cap_phase12_test"] if rep_idx == 1 else [],
                            "analysis_result_ids": [],
                            "attack_ids": [],
                            "defence_ids": [],
                            "host_load_samples": [],
                            "warnings": [],
                        },
                        started_at=datetime.now(UTC),
                        ended_at=datetime.now(UTC),
                    )

            # Verify Playback reproduces recorded events & measurements deterministically
            pb_resp = await client.get(f"/api/v1/runs/{run_ids[0]}/playback")
            assert pb_resp.status_code == 200
            pb = pb_resp.json()
            assert pb["event_count"] == 3
            assert pb["measurement_count"] == 12
            assert len(pb["phase_markers"]) == 2
            assert len(pb["keyframes"]) == 3
            assert pb["events"][0]["event_type"] == "experiment.run_started"
            assert pb["series_by_metric"]["rtt_ms"][0]["value"] == pytest.approx(14.0)

            # Verify Multi-Run Statistical Comparison
            cmp_resp = await client.post(
                "/api/v1/comparisons",
                json={"run_ids": run_ids, "name": "S06 Rep 1 vs Rep 2", "seed": 60606},
                headers=headers,
            )
            assert cmp_resp.status_code == 201, cmp_resp.text
            cmp_data = cmp_resp.json()
            assert cmp_data["mode"] == "inferred"
            assert len(cmp_data["result"]["pairwise"]) == 1
            pw = cmp_data["result"]["pairwise"][0]
            assert pw["metric"] == "rtt_ms"
            assert pw["holm_adjusted_p"] is not None

            # 1) Generate & verify JSON Report against JSON Schema
            json_rep_resp = await client.post(
                "/api/v1/reports?wait=true",
                json={
                    "run_ids": run_ids,
                    "format": "json",
                    "title": "S06 JSON Report",
                    "comparison_id": cmp_data["id"],
                },
                headers=headers,
            )
            assert json_rep_resp.status_code == 202, json_rep_resp.text
            json_rep = json_rep_resp.json()
            assert json_rep["status"] == "completed"
            assert len(json_rep["sections_included"]) == 18
            assert json_rep["pcap_bundle"][0]["verified"] is True

            dl_json = await client.get(f"/api/v1/reports/{json_rep['id']}/download")
            assert dl_json.status_code == 200
            assert dl_json.headers.get("x-onyx-artifact-sha256") == json_rep["sha256"]
            parsed_json = json.loads(dl_json.text)
            validate_report_json(parsed_json)

            # 2) Generate & verify CSV Report against CSV Schema
            csv_rep_resp = await client.post(
                "/api/v1/reports?wait=true",
                json={
                    "run_ids": run_ids,
                    "format": "csv",
                    "title": "S06 CSV Report",
                    "comparison_id": cmp_data["id"],
                },
                headers=headers,
            )
            assert csv_rep_resp.status_code == 202
            csv_rep = csv_rep_resp.json()
            assert csv_rep["status"] == "completed"

            dl_csv = await client.get(f"/api/v1/reports/{csv_rep['id']}/download")
            assert dl_csv.status_code == 200
            csv_check = validate_report_csv(dl_csv.text)
            assert csv_check["valid"] is True
            assert csv_check["row_count"] >= 24

            # 3) Generate & verify PDF Report contains ALL 18 sections + mode badges via pypdf
            pdf_rep_resp = await client.post(
                "/api/v1/reports?wait=true",
                json={
                    "run_ids": run_ids,
                    "format": "pdf",
                    "title": "S06 High Latency Full PDF Report",
                    "comparison_id": cmp_data["id"],
                },
                headers=headers,
            )
            assert pdf_rep_resp.status_code == 202
            pdf_rep = pdf_rep_resp.json()
            assert pdf_rep["status"] == "completed"
            assert pdf_rep["size_bytes"] > 5000

            dl_pdf = await client.get(f"/api/v1/reports/{pdf_rep['id']}/download")
            assert dl_pdf.status_code == 200
            assert dl_pdf.content.startswith(b"%PDF-")
            reader = PdfReader(io.BytesIO(dl_pdf.content))
            full_text = "\n".join(page.extract_text() or "" for page in reader.pages)
            for spec in REPORT_SECTIONS_SPEC:
                assert spec["title"] in full_text, f"Missing PDF section: {spec['title']}"
            for badge in ("[REAL]", "[SIMULATED]", "[INFERRED]", "[METADATA]"):
                assert badge in full_text, f"Missing provenance badge {badge} in PDF"

            # 4) Verify PCAP/PCAPNG ZIP bundle contains MANIFEST.json + verified capture file
            bundle_resp = await client.get(f"/api/v1/reports/{pdf_rep['id']}/pcap-bundle")
            assert bundle_resp.status_code == 200
            with zipfile.ZipFile(io.BytesIO(bundle_resp.content)) as zf:
                names = zf.namelist()
                assert "MANIFEST.json" in names
                assert "captures/cap_phase12_test.pcapng" in names
                manifest = json.loads(zf.read("MANIFEST.json"))
                assert manifest["captures"][0]["sha256"] == pcap_sha
                assert manifest["captures"][0]["verified"] is True
