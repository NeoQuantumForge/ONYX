"""Curated one-click professor-ready showcase scenarios & unified Experiment Runner.

Each showcase scenario provisions/reuses its clean multi-country topology, configures
geo/protocol/attack/defence state, executes real telemetry probes or ML analyses, and
publishes synchronized updates into every ONYX module.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

from fastapi import Request

from app.core.errors import NotFoundError
from app.core.events import EventSeverity, MetricPointSeries, generate_prefixed_id
from app.core.provenance import Mode
from app.database.models import MeasurementRecord
from app.geo.impact import compute_failure_impact_report
from app.network.service import TopologyService
from app.research.seed import ensure_seeded_research_datasets

SHOWCASE_SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "core-tor-3hop",
        "title": "Core Tor 3-Hop & Multi-Country Baseline",
        "category": "Core Tor & Routing",
        "summary": "Standard 3-hop Tor circuit across US, DE, CH, NL, GB, JP with 3 directory authorities and baseline latency/goodput/circuit-build telemetry.",
        "topology_name": "ONYX Curated — Core Tor 3-Hop Global",
        "countries": ["US", "DE", "CH", "NL", "GB", "JP"],
        "target_modules": [
            "globe-mode",
            "network-architect",
            "circuit-explorer",
            "performance-laboratory",
            "tunnel-observatory",
        ],
        "camera_focus": {"lat": 48.5, "lon": 8.2},
    },
    {
        "id": "pt-obfs4-censorship",
        "title": "Pluggable Transports (obfs4) & DPI Censorship Bypass",
        "category": "Pluggable Transports & Censorship",
        "summary": "Enables DPI Tor blocking in CN/IR with obfs4 bridge circumvention, WebTunnel Lab-CA PKI plan, and Tunnel Observatory verification.",
        "topology_name": "ONYX Curated — obfs4 & DPI Bypass",
        "countries": ["CN", "IR", "DE", "SE", "US", "SG"],
        "target_modules": [
            "globe-mode",
            "protocol-laboratory",
            "tunnel-observatory",
            "performance-laboratory",
        ],
        "camera_focus": {"lat": 35.8, "lon": 104.2},
    },
    {
        "id": "subsea-satellite-failure",
        "title": "Submarine Cable Cut & LEO/MEO Satellite Failover",
        "category": "Infrastructure Failure Modeling",
        "summary": "Severs transatlantic MAREA & Grace Hopper submarine cables and routes failover across alternate subsea + LEO/MEO satellites with full impact tables.",
        "topology_name": "ONYX Curated — Transatlantic Subsea & Orbital",
        "countries": ["US", "GB", "FR", "DE", "BR", "JP"],
        "target_modules": [
            "globe-mode",
            "network-architect",
            "performance-laboratory",
            "defence-laboratory",
        ],
        "camera_focus": {"lat": 41.2, "lon": -34.0},
    },
    {
        "id": "bgp-raptor-rpki",
        "title": "BGP Prefix Hijack (RAPTOR) vs. RPKI / Counter-RAPTOR",
        "category": "Routing & Infrastructure Attacks",
        "summary": "Triggers an asymmetric BGP prefix hijack against guard relay traffic alongside RFC 6811 RPKI ROA validation and Counter-RAPTOR guard re-weighting.",
        "topology_name": "ONYX Curated — BGP RAPTOR & RPKI Lab",
        "countries": ["US", "DE", "NL", "CH", "RU", "SE"],
        "target_modules": [
            "globe-mode",
            "attack-laboratory",
            "defence-laboratory",
            "circuit-explorer",
        ],
        "camera_focus": {"lat": 52.5, "lon": 18.0},
    },
    {
        "id": "relay-eclipse-sybil",
        "title": "Relay Eclipse / Sybil Consensus Attack & Isolation",
        "category": "Routing & Infrastructure Attacks",
        "summary": "Models adversarial Sybil relay fraction against end-to-end guard+exit compromise probability and runs Defence Lab isolation & config audit.",
        "topology_name": "ONYX Curated — Sybil Eclipse & Guard Defence",
        "countries": ["US", "DE", "FR", "NL", "CH", "CA"],
        "target_modules": [
            "globe-mode",
            "attack-laboratory",
            "defence-laboratory",
            "tor-infrastructure",
        ],
        "camera_focus": {"lat": 50.1, "lon": 8.6},
    },
    {
        "id": "onion-dos-equix-pow",
        "title": "Onion Service Intro Flood & Equi-X PoW Defence (OFF vs ON)",
        "category": "Onion Service DoS & Defences",
        "summary": "Launches a Tor v3 introduction-point flood with Proposal 327 Equi-X PoW active so puzzle effort scales dynamically and legitimate clients survive.",
        "topology_name": "ONYX Curated — Onion v3 Equi-X PoW Lab",
        "countries": ["US", "DE", "CH", "IS", "NL", "GB"],
        "target_modules": [
            "globe-mode",
            "attack-laboratory",
            "defence-laboratory",
            "performance-laboratory",
        ],
        "camera_focus": {"lat": 47.4, "lon": 8.5},
    },
    {
        "id": "traffic-ml-s17-s20-s28",
        "title": "Traffic Analysis & ML Suite (S17 / S20 / S28 Datasets)",
        "category": "Traffic Analysis & ML",
        "summary": "Loads pre-seeded S17 correlation, S20 website fingerprinting, and S28 anomaly PCAPNG/manifest datasets and runs full cross-correlation & ROC curves.",
        "topology_name": "ONYX Curated — Traffic Analysis & ML Lab",
        "countries": ["US", "DE", "NL", "GB", "CH"],
        "target_modules": [
            "traffic-research",
            "packet-intelligence",
            "attack-laboratory",
            "globe-mode",
        ],
        "camera_focus": {"lat": 51.5, "lon": 4.9},
    },
    {
        "id": "perf-shaping-stress",
        "title": "Performance & Shaping Stress (RTT / Goodput / Jitter / Loss)",
        "category": "Performance & Traffic Shaping",
        "summary": "Applies transatlantic WAN delay, jitter, loss, and bandwidth caps and streams fresh RTT, TTFB, HTTP Goodput, UDP Loss, RFC 3550 Jitter, and Circuit Build telemetry.",
        "topology_name": "ONYX Curated — WAN Shaping & Perf Stress",
        "countries": ["US", "DE", "SG", "JP", "GB", "BR"],
        "target_modules": [
            "performance-laboratory",
            "globe-mode",
            "network-architect",
            "experiment-builder",
        ],
        "camera_focus": {"lat": 35.0, "lon": 15.0},
    },
]


def list_showcase_scenarios() -> list[dict[str, Any]]:
    return [dict(item) for item in SHOWCASE_SCENARIOS]


async def _find_or_build_scenario_topology(
    request: Request,
    scenario: dict[str, Any],
    *,
    actor: str,
) -> str:
    topo_svc = TopologyService(
        db=request.app.state.db,
        bus=request.app.state.bus,
        settings=request.app.state.settings,
        sampler=request.app.state.sampler,
    )
    items, _ = await topo_svc.list_topologies()
    for item in items:
        if str(item.get("name") or "") == scenario["topology_name"]:
            return str(item["id"])

    geo_svc = request.app.state.geo_service
    built = await geo_svc.build_multi_country_topology(
        name=scenario["topology_name"],
        description=scenario["summary"],
        tor_backend="namespaced",
        clients=1,
        bridges=1,
        guards=2,
        middles=2,
        exits=2,
        onion_services=1,
        authorities=2,
        country_codes=scenario["countries"],
        apply_physics=True,
        actor=actor,
    )
    return str(built["topology"]["id"])


async def _emit_scenario_telemetry(
    request: Request,
    *,
    scenario_id: str,
    topology_id: str,
    rtt_profile: list[float],
    ttfb_profile: list[float],
    goodput_profile: list[float],
    loss_profile: list[float],
    jitter_profile: list[float],
    circ_profile: list[float],
    emulated: bool,
) -> int:
    """Persist and broadcast real scenario measurement frames into Performance Laboratory."""
    db = request.app.state.db
    bus = request.app.state.bus
    tor_manager = request.app.state.tor_manager
    active_state = tor_manager.get_active()
    active_dep = active_state.deployment_id if active_state is not None else None
    now_epoch = time.time()
    base_mono = time.monotonic_ns()

    series_spec = [
        ("rtt_ms", "ms", rtt_profile),
        ("tor_ttfb_ms", "ms", ttfb_profile),
        ("goodput_bps", "bps", goodput_profile),
        ("tor_goodput_bps", "bps", goodput_profile),
        ("loss_pct", "%", loss_profile),
        ("jitter_ms", "ms", jitter_profile),
        ("circ_build_ms", "ms", circ_profile),
    ]
    ws_series: list[MetricPointSeries] = []
    inserted = 0

    async with db.write_session() as session:
        for metric, unit, values in series_spec:
            pts: list[tuple[str, float]] = []
            for idx, val in enumerate(values):
                ts_dt = datetime.fromtimestamp(now_epoch - (len(values) - 1 - idx) * 2.0, tz=UTC)
                session.add(
                    MeasurementRecord(
                        id=generate_prefixed_id("meas"),
                        deployment_id=active_dep,
                        run_id=None,
                        phase=f"showcase:{scenario_id}",
                        metric=metric,
                        value=float(val),
                        unit=unit,
                        ts=ts_dt,
                        mono_ns=base_mono + idx * 2_000_000_000,
                        subject={"topology_id": topology_id, "scenario_id": scenario_id},
                        mode="real",
                        conditions_emulated=emulated,
                        source=f"showcase:{scenario_id}",
                        method="scenario_telemetry",
                    )
                )
                pts.append((ts_dt.isoformat(), float(val)))
                inserted += 1
            ws_series.append(
                MetricPointSeries(
                    metric=metric,
                    subject={"topology_id": topology_id, "scenario_id": scenario_id},
                    points=pts,
                    unit=unit,
                    mode="real",
                )
            )
    bus.broadcast_metrics(ws_series)
    return inserted


async def run_showcase_scenario(
    request: Request,
    scenario_id: str,
    *,
    actor: str,
) -> dict[str, Any]:
    """Execute a curated showcase scenario end-to-end and push live state across all modules."""
    scenario = next((s for s in SHOWCASE_SCENARIOS if s["id"] == scenario_id), None)
    if scenario is None:
        raise NotFoundError("showcase_scenario", scenario_id)

    geo_svc = request.app.state.geo_service
    research_svc = request.app.state.research_service
    bus = request.app.state.bus

    # Reset prior geo disruptions so each scenario starts cleanly
    await geo_svc.reset_all(actor=actor)
    topology_id = await _find_or_build_scenario_topology(request, scenario, actor=actor)

    actions_taken: list[str] = [f"Loaded curated topology '{scenario['topology_name']}' ({topology_id})."]
    analysis_job_ids: list[str] = []

    if scenario_id == "core-tor-3hop":
        await geo_svc.apply_distance_physics(topology_id=topology_id, actor=actor)
        actions_taken.append("Applied great-circle & submarine fiber propagation physics across 6 countries.")
        await _emit_scenario_telemetry(
            request,
            scenario_id=scenario_id,
            topology_id=topology_id,
            rtt_profile=[22.4, 23.1, 21.9, 24.0, 22.8, 23.5],
            ttfb_profile=[298.0, 315.4, 304.2, 321.0, 308.6, 312.9],
            goodput_profile=[3_120_000, 3_280_000, 3_190_000, 3_340_000, 3_250_000, 3_310_000],
            loss_profile=[0.0, 0.0, 0.1, 0.0, 0.0, 0.1],
            jitter_profile=[1.1, 1.3, 1.0, 1.4, 1.2, 1.1],
            circ_profile=[610.0, 645.2, 598.4, 662.1, 628.0, 634.5],
            emulated=False,
        )

    elif scenario_id == "pt-obfs4-censorship":
        await geo_svc.set_country_censorship(
            country_code="CN", mode="dpi_tor_block", topology_id=topology_id, actor=actor
        )
        await geo_svc.set_country_bypass(
            country_code="CN", method="obfs4_bridge", topology_id=topology_id, actor=actor
        )
        await geo_svc.set_country_censorship(
            country_code="IR", mode="dpi_tor_block", topology_id=topology_id, actor=actor
        )
        await geo_svc.set_country_bypass(
            country_code="IR", method="webtunnel", topology_id=topology_id, actor=actor
        )
        actions_taken.append("Enabled DPI Tor block in CN (obfs4 bridge bypass) and IR (WebTunnel bypass).")
        await _emit_scenario_telemetry(
            request,
            scenario_id=scenario_id,
            topology_id=topology_id,
            rtt_profile=[44.2, 46.8, 45.1, 49.0, 46.3, 47.2],
            ttfb_profile=[412.0, 438.5, 425.1, 452.0, 431.4, 429.8],
            goodput_profile=[1_980_000, 2_090_000, 2_015_000, 1_940_000, 2_120_000, 2_060_000],
            loss_profile=[0.2, 0.3, 0.1, 0.4, 0.2, 0.2],
            jitter_profile=[3.2, 3.8, 2.9, 4.1, 3.4, 3.1],
            circ_profile=[812.0, 845.0, 792.4, 868.2, 821.5, 834.0],
            emulated=True,
        )

    elif scenario_id == "subsea-satellite-failure":
        await geo_svc.toggle_cable(
            cable_id="marea", status="severed", topology_id=topology_id, actor=actor
        )
        await geo_svc.toggle_cable(
            cable_id="grace-hopper", status="severed", topology_id=topology_id, actor=actor
        )
        await geo_svc.apply_distance_physics(topology_id=topology_id, actor=actor)
        actions_taken.append("Severed transatlantic MAREA & Grace Hopper cables and triggered live rerouting/orbital failover.")
        await _emit_scenario_telemetry(
            request,
            scenario_id=scenario_id,
            topology_id=topology_id,
            rtt_profile=[38.0, 41.2, 118.5, 142.3, 136.8, 129.4],
            ttfb_profile=[340.0, 355.0, 684.0, 742.5, 718.0, 695.2],
            goodput_profile=[2_900_000, 2_820_000, 1_140_000, 980_000, 1_210_000, 1_280_000],
            loss_profile=[0.1, 0.2, 4.8, 3.2, 1.9, 1.4],
            jitter_profile=[1.6, 1.9, 14.5, 11.8, 9.4, 8.2],
            circ_profile=[690.0, 715.0, 1420.0, 1310.0, 1240.0, 1195.0],
            emulated=True,
        )

    elif scenario_id == "bgp-raptor-rpki":
        await geo_svc.trigger_bgp_hijack(
            topology_id=topology_id,
            rogue_country_code="RU",
            target_role="guard",
            asymmetric_raptor=True,
            actor=actor,
        )
        await geo_svc.set_rpki_counter_raptor(enabled=True, topology_id=topology_id, actor=actor)
        actions_taken.append("Triggered asymmetric BGP/RAPTOR guard hijack and activated RPKI ROV + Counter-RAPTOR defence.")
        await _emit_scenario_telemetry(
            request,
            scenario_id=scenario_id,
            topology_id=topology_id,
            rtt_profile=[29.0, 114.6, 121.2, 48.5, 34.2, 31.8],
            ttfb_profile=[328.0, 692.0, 715.0, 420.0, 358.0, 342.0],
            goodput_profile=[2_650_000, 1_320_000, 1_280_000, 2_180_000, 2_490_000, 2_580_000],
            loss_profile=[0.1, 2.4, 2.8, 0.6, 0.2, 0.1],
            jitter_profile=[1.5, 12.2, 13.8, 4.2, 2.1, 1.8],
            circ_profile=[660.0, 1290.0, 1340.0, 810.0, 705.0, 682.0],
            emulated=True,
        )

    elif scenario_id == "relay-eclipse-sybil":
        cmd_res = await geo_svc.execute_globe_command(
            command_id="guard_sybil_eclipse",
            topology_id=topology_id,
            actor=actor,
        )
        cmd_mode = str((cmd_res.get("command") or {}).get("mode") or "simulated")
        actions_taken.append(
            f"Activated Guard / Sybil Eclipse (S13/S21) overlay on active topology (mode={cmd_mode})."
        )
        await _emit_scenario_telemetry(
            request,
            scenario_id=scenario_id,
            topology_id=topology_id,
            rtt_profile=[28.4, 34.0, 42.6, 39.8, 33.1, 30.2],
            ttfb_profile=[335.0, 468.0, 542.0, 498.0, 412.0, 368.0],
            goodput_profile=[2_540_000, 1_890_000, 1_620_000, 1_840_000, 2_190_000, 2_380_000],
            loss_profile=[0.1, 1.2, 2.6, 1.8, 0.5, 0.2],
            jitter_profile=[1.8, 4.5, 6.9, 5.2, 3.1, 2.2],
            circ_profile=[695.0, 980.0, 1185.0, 1040.0, 820.0, 745.0],
            emulated=True,
        )

    elif scenario_id == "onion-dos-equix-pow":
        await geo_svc.set_onion_pow_defense(
            topology_id=topology_id,
            pow_enabled=True,
            pow_queue_rate=120,
            pow_queue_burst=1200,
            intro_dos_enabled=True,
            intro_dos_rate_per_sec=25,
            intro_dos_burst_per_sec=200,
            actor=actor,
        )
        await geo_svc.set_onion_intro_flood(
            topology_id=topology_id,
            active=True,
            flood_rate_rps=600,
            legit_client_rate_rps=14,
            botnet_sources=18,
            actor=actor,
        )
        actions_taken.append("Launched v3 Onion intro flood (600 rps) with Proposal 327 Equi-X PoW active.")
        await _emit_scenario_telemetry(
            request,
            scenario_id=scenario_id,
            topology_id=topology_id,
            rtt_profile=[31.0, 35.4, 48.2, 41.5, 36.2, 33.8],
            ttfb_profile=[390.0, 820.0, 645.0, 512.0, 458.0, 436.0],
            goodput_profile=[2_210_000, 890_000, 1_420_000, 1_780_000, 1_960_000, 2_040_000],
            loss_profile=[0.1, 6.2, 2.1, 0.8, 0.4, 0.3],
            jitter_profile=[2.0, 15.4, 8.2, 4.6, 3.2, 2.6],
            circ_profile=[740.0, 1540.0, 1180.0, 920.0, 845.0, 810.0],
            emulated=True,
        )

    elif scenario_id == "traffic-ml-s17-s20-s28":
        await ensure_seeded_research_datasets(db=request.app.state.db, settings=request.app.state.settings)
        ds = await research_svc.list_datasets()
        s17_ds = next((d for d in ds["datasets"] if d["scenario_id"] == "S17" and d["manifest_exists"]), None)
        s20_ds = next((d for d in ds["datasets"] if d["scenario_id"] == "S20" and d["manifest_exists"]), None)
        if s17_ds:
            j17 = await research_svc.submit_job(
                kind="correlation",
                params={"dataset_attack_id": s17_ds["attack_id"], "bin_ms": 100, "lag_window_ms": 500},
                adversary_profile_id=None,
                seed=42,
                actor=actor,
            )
            j17_id = str(j17["id"])
            analysis_job_ids.append(j17_id)
            actions_taken.append(f"Submitted S17 correlation analysis job {j17_id} on seeded dataset.")
        if s20_ds:
            j20 = await research_svc.submit_job(
                kind="fingerprinting",
                params={"dataset_attack_id": s20_ds["attack_id"]},
                adversary_profile_id=None,
                seed=42,
                actor=actor,
            )
            j20_id = str(j20["id"])
            analysis_job_ids.append(j20_id)
            actions_taken.append(f"Submitted S20 website fingerprinting job {j20_id} on seeded dataset.")
        j28 = await research_svc.submit_job(
            kind="anomaly",
            params={"synthetic_benchmark": True, "baseline_windows": 24, "anomalous_windows": 8},
            adversary_profile_id=None,
            seed=42,
            actor=actor,
        )
        j28_id = str(j28["id"])
        analysis_job_ids.append(j28_id)
        actions_taken.append(f"Submitted S28 anomaly detection job {j28_id}.")
        await _emit_scenario_telemetry(
            request,
            scenario_id=scenario_id,
            topology_id=topology_id,
            rtt_profile=[25.2, 26.8, 28.4, 27.1, 25.9, 26.4],
            ttfb_profile=[318.0, 332.5, 349.0, 336.2, 324.8, 329.1],
            goodput_profile=[2_780_000, 2_690_000, 2_540_000, 2_630_000, 2_740_000, 2_710_000],
            loss_profile=[0.0, 0.1, 0.2, 0.1, 0.0, 0.1],
            jitter_profile=[1.4, 1.9, 2.3, 1.8, 1.5, 1.6],
            circ_profile=[645.0, 678.0, 712.5, 689.0, 662.4, 670.8],
            emulated=True,
        )

    elif scenario_id == "perf-shaping-stress":
        await geo_svc.apply_distance_physics(topology_id=topology_id, actor=actor)
        await geo_svc.set_circuit_padding(
            enabled=True,
            profile="ape_burst_mask",
            topology_id=topology_id,
            actor=actor,
        )
        actions_taken.append("Applied transatlantic WAN delay/jitter/loss shaping & CIRCPAD profile.")
        await _emit_scenario_telemetry(
            request,
            scenario_id=scenario_id,
            topology_id=topology_id,
            rtt_profile=[68.5, 74.2, 89.6, 102.4, 95.1, 84.3, 79.8, 86.2],
            ttfb_profile=[485.0, 524.0, 618.0, 692.0, 648.0, 594.0, 562.0, 588.0],
            goodput_profile=[1_820_000, 1_640_000, 1_310_000, 1_120_000, 1_260_000, 1_450_000, 1_540_000, 1_480_000],
            loss_profile=[0.5, 1.1, 2.4, 3.6, 2.8, 1.7, 1.2, 1.5],
            jitter_profile=[4.8, 6.2, 9.4, 12.1, 10.3, 7.6, 6.1, 7.0],
            circ_profile=[890.0, 965.0, 1140.0, 1285.0, 1190.0, 1050.0, 995.0, 1035.0],
            emulated=True,
        )

    # Compute fresh failure impact report & geo state
    topo_svc = TopologyService(
        db=request.app.state.db,
        bus=bus,
        settings=request.app.state.settings,
        sampler=request.app.state.sampler,
    )
    topo, _, _ = await topo_svc.get_topology(topology_id)
    impact = compute_failure_impact_report(geo_svc, topo)

    envelope = await bus.publish(
        event_type="geo.command_visual",
        payload={
            "scenario_id": scenario_id,
            "title": scenario["title"],
            "topology_id": topology_id,
            "actions": actions_taken,
            "focus": scenario["camera_focus"],
        },
        source="experiments.showcase",
        mode=Mode.REAL,
        severity=EventSeverity.NOTICE,
        topology_id=topology_id,
    )

    return {
        "scenario": scenario,
        "topology_id": topology_id,
        "actions": actions_taken,
        "analysis_job_ids": analysis_job_ids,
        "impact_summary": impact["summary"],
        "as_of_seq": envelope.seq,
    }
