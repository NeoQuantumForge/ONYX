"""Phase 17 Final Capstone Tests:
1. Tor Circuit Padding State Machine (padding-spec.txt / Interspace WF/HS Defense)
2. Interactive 3-Layer Cryptographic Onion-Peel Layer X-Ray
3. One-Click Wireshark (.pcapng) + Reproducible Jupyter Research Bundle Export (incl. tshark & notebook exec)
4. Full FastAPI E2E API lifecycle & clean reset
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.capture.pcap import detect_capture_format, read_pcapng_shb_comments
from app.core.config import Settings
from app.geo.circuit_padding import CircuitPaddingConfig, simulate_circuit_padding_machine
from app.geo.onion_xray import build_circuit_xrays
from app.geo.research_bundle import BUNDLE_NAMESPACES, package_research_bundle
from app.main import create_app


def _make_settings(tmp_path: Path) -> Settings:
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    return Settings(
        env="test",
        deployment="native",
        data_dir=tmp_path / "data",
        runtime_dir=runtime_dir,
        capture_dir=tmp_path / "captures",
        report_dir=tmp_path / "reports",
        log_dir=tmp_path / "logs",
        allowed_hosts=["127.0.0.1", "localhost", "testserver"],
        cors_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    )


async def _auth_headers(client: httpx.AsyncClient, token_file: Path) -> dict[str, str]:
    token = await asyncio.to_thread(lambda: token_file.read_text(encoding="utf-8").strip())
    ex = await client.post(
        "/api/v1/auth/exchange",
        json={"token": token},
        headers={"Origin": "http://127.0.0.1:5173"},
    )
    assert ex.status_code == 200, ex.text
    csrf = ex.json()["csrf_token"]
    return {"Origin": "http://127.0.0.1:5173", "X-ONYX-CSRF": csrf}


def test_circuit_padding_state_machine_transitions_and_classifier_defense() -> None:
    """Verify IDLE -> BURST_OBSERVED -> GAP_INJECTION transitions, overhead & WF/HS recall drop."""
    (
        off_tr,
        off_state,
        off_counts,
        _off_real,
        off_pad,
        off_oh,
        off_hs,
        off_cmp,
        _,
        _,
    ) = simulate_circuit_padding_machine(config=CircuitPaddingConfig(enabled=False))

    assert off_state == "IDLE"
    assert off_pad == 0
    assert off_oh == 0.0
    assert off_hs == 0.0
    assert off_counts["IDLE"] == len(off_tr)
    assert off_cmp["before"]["recall"] == off_cmp["after"]["recall"]

    (
        on_tr,
        on_state,
        on_counts,
        on_real,
        on_pad,
        on_oh,
        on_hs,
        on_cmp,
        base_gaps,
        def_gaps,
    ) = simulate_circuit_padding_machine(
        config=CircuitPaddingConfig(enabled=True, profile="interspace_wf_hs")
    )

    assert len(on_tr) == 24
    assert on_state in ("BURST_OBSERVED", "GAP_INJECTION")
    assert on_counts["BURST_OBSERVED"] > 0
    assert on_counts["GAP_INJECTION"] > 0
    assert on_tr[0].cell_command == "PADDING_NEGOTIATE"
    assert any(t.cell_command == "RELAY_DROP" for t in on_tr)
    assert on_pad > 0 and on_real > 0
    assert 5.0 <= on_oh <= 75.0
    assert on_hs >= 70.0
    assert on_cmp["after"]["recall"] < on_cmp["before"]["recall"] - 0.25
    assert on_cmp["after"]["fpr"] > on_cmp["before"]["fpr"]
    assert on_cmp["mann_whitney_p"] is not None and on_cmp["mann_whitney_p"] < 0.05
    assert on_cmp["cliffs_delta"] is not None and on_cmp["cliffs_delta"] < -0.5
    assert len(base_gaps) == len(def_gaps) == 24


def test_onion_peel_xray_3_layer_breakdown() -> None:
    """Verify 3-Layer Cryptographic Peel Breakdown (Client -> Guard [L3] -> Middle [L2] -> Exit [L1])."""
    nodes = [
        {"id": "c1", "name": "client-01", "kind": "tor_client"},
        {"id": "g1", "name": "guard-01", "kind": "tor_guard"},
        {"id": "m1", "name": "middle-01", "kind": "tor_relay"},
        {"id": "e1", "name": "exit-01", "kind": "tor_exit"},
        {"id": "o1", "name": "onion-01", "kind": "onion_service"},
    ]
    node_meta = {
        "c1": {
            "name": "client-01", "kind": "tor_client", "country_code": "PK",
            "country_name": "Pakistan", "as_number": "AS45595", "as_org": "PTCL",
            "jurisdiction_bloc": "non_aligned",
        },
        "g1": {
            "name": "guard-01", "kind": "tor_guard", "country_code": "CH",
            "country_name": "Switzerland", "as_number": "AS3303", "as_org": "Swisscom",
            "jurisdiction_bloc": "non_aligned",
        },
        "m1": {
            "name": "middle-01", "kind": "tor_relay", "country_code": "DE",
            "country_name": "Germany", "as_number": "AS3320", "as_org": "Deutsche Telekom",
            "jurisdiction_bloc": "fourteen_eyes",
        },
        "e1": {
            "name": "exit-01", "kind": "tor_exit", "country_code": "US",
            "country_name": "United States", "as_number": "AS7018", "as_org": "AT&T",
            "jurisdiction_bloc": "five_eyes",
        },
        "o1": {
            "name": "onion-01", "kind": "onion_service", "country_code": "NL",
            "country_name": "Netherlands", "as_number": "AS1136", "as_org": "KPN",
            "jurisdiction_bloc": "nine_eyes",
        },
    }
    link_physics = {
        "l1": {"node_a_id": "c1", "node_b_id": "g1", "rtt_ms": 58.2},
        "l2": {"node_a_id": "g1", "node_b_id": "m1", "rtt_ms": 14.6},
        "l3": {"node_a_id": "m1", "node_b_id": "e1", "rtt_ms": 94.1},
    }

    xrays = build_circuit_xrays(
        topology_nodes=nodes,
        node_meta=node_meta,
        link_physics=link_physics,
        padding_enabled=True,
    )
    assert len(xrays) >= 2
    primary = xrays[0]
    assert len(primary["layers"]) == 3
    l3, l2, l1 = primary["layers"]
    assert l3["layer_index"] == 3 and l3["role"] == "Guard"
    assert l2["layer_index"] == 2 and l2["role"] == "Middle"
    assert l1["layer_index"] == 1 and l1["role"] == "Exit"
    assert l3["ephemeral_circ_id"].startswith("0x")
    assert "AES-128-CTR" in l3["symmetric_cipher_envelope"]
    assert l3["propagation_rtt_ms"] == 58.2
    assert l1["jurisdiction_risk_level"] == "high"
    assert l3["cell_size_bytes"] == 512
    assert l3["cell_throughput_cps"] > 0
    assert l3["padding_machine_active"] is True


def test_research_bundle_pcapng_tshark_and_jupyter_notebook_execution(tmp_path: Path) -> None:
    """Package research bundle .zip, validate all 6 .pcapng files (incl. tshark) & execute .ipynb cells."""
    bundle = package_research_bundle(
        output_dir=tmp_path,
        geo_state={
            "topology_id": "topo-test-17",
            "nodes": {},
            "censorship": {"PK": {"mode": "active_probing_obfs4_block"}},
            "circuit_padding": {"enabled": True},
            "onion_pow": {},
            "link_physics": {},
        },
    )
    zip_path = Path(bundle["zip_path"])
    assert zip_path.is_file()
    assert len(bundle["sha256"]) == 64

    extract_dir = tmp_path / "extracted"
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = set(zf.namelist())
        for ns in BUNDLE_NAMESPACES:
            assert f"captures/{ns}.pcapng" in names
        assert "wireshark/dfilters" in names
        assert "wireshark/colorfilters" in names
        assert "wireshark/WIRESHARK_GUIDE.md" in names
        assert "telemetry/experiment_telemetry.json" in names
        assert "reproduce_onyxs_results.ipynb" in names
        assert "MANIFEST.json" in names
        zf.extractall(extract_dir)

    # Verify Wireshark filters contain required presets
    dfilters = (extract_dir / "wireshark/dfilters").read_text(encoding="utf-8")
    assert "tor" in dfilters
    assert "tls.handshake" in dfilters
    assert "tcp.flags.reset == 1" in dfilters
    assert "ip.addr == 10.66." in dfilters

    # Verify every .pcapng has valid PCAPNG magic, SHB provenance comment, and tshark dissection
    tshark_bin = shutil.which("tshark")
    for ns in BUNDLE_NAMESPACES:
        pfile = extract_dir / "captures" / f"{ns}.pcapng"
        assert detect_capture_format(pfile.read_bytes()[:4]) == "pcapng"
        comments = read_pcapng_shb_comments(pfile)
        assert any(f"onyx-{ns}" in c for c in comments)
        if tshark_bin:
            proc = subprocess.run(
                [tshark_bin, "-r", str(pfile), "-c", "5"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            assert proc.returncode == 0, f"tshark failed on {pfile.name}: {proc.stderr}"
            assert proc.stdout.strip() != ""

    # Execute every Python code cell inside reproduce_onyxs_results.ipynb to prove full reproducibility
    nb = json.loads((extract_dir / "reproduce_onyxs_results.ipynb").read_text(encoding="utf-8"))
    assert nb["nbformat"] == 4
    code_cells = [c for c in nb["cells"] if c["cell_type"] == "code"]
    assert len(code_cells) >= 3

    ns_globals: dict[str, Any] = {}
    orig_cwd = os.getcwd()
    try:
        os.chdir(extract_dir)
        for cell in code_cells:
            src = "".join(cell["source"])
            exec(compile(src, f"<ipynb:{cell['id']}>", "exec"), ns_globals)  # noqa: S102
    finally:
        os.chdir(orig_cwd)

    assert "reproduced" in ns_globals
    assert "circuit_padding_inter_packet_gaps_ms" in ns_globals["reproduced"]
    assert "onion_equix_pow_survival_latency_ms" in ns_globals["reproduced"]


@pytest.mark.asyncio
async def test_phase17_api_end_to_end_lifecycle(tmp_path: Path) -> None:
    """Verify Phase 17 REST endpoints: padding toggle, circuits/xray, bundle export/download."""
    settings = _make_settings(tmp_path)
    app = create_app(settings=settings)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8000",
        ) as client,
    ):
        headers = await _auth_headers(client, settings.resolved_api_token_file)

        # 1. Build a multi-country topology
        build_res = await client.post(
            "/api/v1/geo/topologies/build",
            headers=headers,
            json={
                "name": "phase17-api-e2e",
                "tor_backend": "namespaced",
                "clients": 1,
                "bridges": 1,
                "guards": 2,
                "middles": 2,
                "exits": 2,
                "onion_services": 1,
                "authorities": 2,
                "country_codes": ["PK", "DE", "CH", "US", "GB", "SG"],
                "apply_physics": True,
            },
        )
        assert build_res.status_code == 201, build_res.text
        topo_id = build_res.json()["topology"]["id"]

        # 2. Toggle Adaptive Circuit Padding State Machine ON
        pad_on = await client.post(
            "/api/v1/geo/circuit-padding/toggle",
            headers=headers,
            json={
                "enabled": True,
                "profile": "interspace_wf_hs",
                "topology_id": topo_id,
            },
        )
        assert pad_on.status_code == 200, pad_on.text
        cp = pad_on.json()["circuit_padding"]
        assert cp["enabled"] is True
        assert cp["current_state"] in ("BURST_OBSERVED", "GAP_INJECTION")
        assert cp["padding_overhead_pct"] > 0
        cmp = cp["classifier_comparison"]
        assert cmp["after"]["recall"] < cmp["before"]["recall"]

        # 3. Inspect active 3-Layer Cryptographic Onion-Peel X-Rays
        xray_res = await client.get(f"/api/v1/geo/circuits/xray?topology_id={topo_id}")
        assert xray_res.status_code == 200, xray_res.text
        circuits = xray_res.json()["circuits"]
        assert len(circuits) >= 1
        assert len(circuits[0]["layers"]) == 3
        assert circuits[0]["layers"][0]["layer_index"] == 3
        assert circuits[0]["layers"][0]["ephemeral_circ_id"].startswith("0x")

        # 4. One-Click Wireshark + Jupyter Research Bundle Export & Download
        exp_res = await client.post(
            "/api/v1/geo/research-bundle/export",
            headers=headers,
            json={"topology_id": topo_id},
        )
        assert exp_res.status_code == 200, exp_res.text
        bundle_meta = exp_res.json()["bundle"]
        assert len(bundle_meta["pcapng_files"]) == 6
        dl = await client.get(bundle_meta["download_url"])
        assert dl.status_code == 200
        assert dl.headers["content-type"].startswith("application/zip")

        with zipfile.ZipFile(io.BytesIO(dl.content), "r") as zf:
            names = set(zf.namelist())
            assert "reproduce_onyxs_results.ipynb" in names
            assert "wireshark/dfilters" in names
            assert "captures/onion.pcapng" in names

        # 5. Clean geo reset restores IDLE state
        rst = await client.post("/api/v1/geo/reset", headers=headers, json={})
        assert rst.status_code == 200
        assert rst.json()["circuit_padding"]["enabled"] is False
        assert rst.json()["circuit_padding"]["current_state"] == "IDLE"
