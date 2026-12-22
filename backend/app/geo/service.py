"""Phase 14 Geo-Infrastructure, Subsea Cable, Satellite, Censorship, Conflux & Live Command service."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from app.attacks.service import AttackService
from app.core.config import Settings
from app.core.errors import NotFoundError, OnyxError
from app.core.event_types import EventSeverity, SubjectRef
from app.core.events import EventBus
from app.core.logging import get_logger
from app.core.provenance import REAL_INFRA_WRITER, SIMULATION_MODEL_WRITER, Mode
from app.database.engine import DatabaseManager
from app.database.repositories.measurements import MeasurementRepository
from app.database.repositories.system import AuditRepository
from app.database.repositories.topologies import TopologyRepository
from app.defenses.service import DefenceService
from app.geo.agency_tradecraft import (
    AGENCY_PROFILES,
    AgencyOperationAction,
    AgencyOperationId,
    AgencyProfileId,
    AgencyTradecraftState,
    SatelliteAttackMode,
)
from app.geo.bgp import (
    BgpHijackState,
    BgpTargetRole,
    RpkiCounterRaptorState,
    build_roa_table,
    compute_counter_raptor_guard_weights,
    compute_detour_added_rtt_ms,
    derive_lab_prefixes,
    evaluate_roa_validation,
    resolve_rogue_as_profile,
)
from app.geo.cables import CableStatus, SubmarineCable, build_default_cables
from app.geo.circuit_padding import (
    PROFILE_SPECS,
    CircuitPaddingConfig,
    CircuitPaddingState,
    PaddingMachineProfile,
    simulate_circuit_padding_machine,
)
from app.geo.countries import (
    COUNTRIES_CATALOGUE,
    CountryProfile,
    JurisdictionBloc,
    evaluate_path_jurisdiction_risk,
    nearest_country_for_coords,
    resolve_country,
)
from app.geo.live_world import (
    ONIONOO_CACHE_FILENAME,
    LiveWorldState,
    build_demo_country_weights,
    fetch_live_onionoo_snapshot,
)
from app.geo.onion_pow import (
    OnionPowConfig,
    OnionPowState,
    build_flood_sources,
    compute_onion_pow_telemetry,
    estimate_onion_baseline_latency_ms,
    rewrite_torrc_with_onion_pow,
    verify_onion_pow_directives_standalone,
    verify_torrc_with_tor,
)
from app.geo.onion_xray import build_circuit_xrays
from app.geo.physics import (
    TransportPreference,
    compute_link_physics,
)
from app.geo.research_bundle import package_research_bundle
from app.geo.satellites import (
    OrbitalShell,
    SatelliteNode,
    SatelliteStatus,
    build_default_satellites,
    pick_best_satellite,
)
from app.infrastructure.capabilities import detect_tor_pow_support, inspect_capabilities
from app.infrastructure.labd_client import LabdClient
from app.infrastructure.tor.manager import LiveDeploymentState, TorDeploymentManager
from app.monitoring.resources import ResourceSampler
from app.network.emulation import EmulationService
from app.network.links import LinkConditions
from app.network.nodes import GeoPosition, NodeLayout, NodeModel
from app.network.service import TopologyService
from app.network.topology import TopologyModel
from app.protocols.registry import Execution, NodeKind
from app.protocols.webtunnel import build_webtunnel_offline_plan
from app.visualization.globe import resolve_node_geo

logger = get_logger(__name__)

CensorshipMode = Literal[
    "off",
    "tls_directory_block",
    "active_probing_obfs4_block",
    "full_blackout",
]
BypassMethod = Literal["none", "webtunnel", "satellite_bridge"]
GlobeCommandId = Literal[
    "timing_correlation",
    "website_fingerprinting",
    "guard_sybil_eclipse",
    "relay_dos",
    "s24_node_isolation",
    "s25_cover_traffic",
    "s26_traffic_shaping",
    "tor_padding",
]


@dataclass
class CountryCensorshipState:
    country_code: str
    mode: CensorshipMode = "off"
    bypass_method: BypassMethod = "none"
    enforced_namespaces: list[str] = field(default_factory=list)
    webtunnel_bridge_url: str | None = None
    webtunnel_ca_fingerprint: str | None = None
    satellite_id: str | None = None
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    @property
    def standard_tor_blocked(self) -> bool:
        return self.mode != "off"

    @property
    def effective_blocked(self) -> bool:
        if self.mode == "off":
            return False
        if self.bypass_method == "satellite_bridge":
            return False
        if self.bypass_method == "webtunnel" and self.mode != "full_blackout":
            return False
        return True

    def to_dict(self) -> dict[str, Any]:
        profile = resolve_country(self.country_code)
        return {
            "country_code": self.country_code,
            "country_name": profile.name if profile else self.country_code,
            "mode": self.mode,
            "bypass_method": self.bypass_method,
            "standard_tor_blocked": self.standard_tor_blocked,
            "effective_blocked": self.effective_blocked,
            "enforced_namespaces": list(self.enforced_namespaces),
            "webtunnel_bridge_url": self.webtunnel_bridge_url,
            "webtunnel_ca_fingerprint": self.webtunnel_ca_fingerprint,
            "satellite_id": self.satellite_id,
            "updated_at": self.updated_at,
        }


@dataclass
class ConfluxSession:
    topology_id: str
    client_node_id: str
    exit_node_id: str
    leg_a_node_ids: list[str]
    leg_b_node_ids: list[str]
    leg_a_rtt_ms: float
    leg_b_rtt_ms: float
    leg_a_throughput_mbps: float
    leg_b_throughput_mbps: float
    combined_throughput_mbps: float
    gain_pct: float
    circuit_a_id: str | None = None
    circuit_b_id: str | None = None
    mode: Literal["real", "simulated"] = "simulated"
    enabled_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": True,
            "topology_id": self.topology_id,
            "client_node_id": self.client_node_id,
            "exit_node_id": self.exit_node_id,
            "leg_a_node_ids": list(self.leg_a_node_ids),
            "leg_b_node_ids": list(self.leg_b_node_ids),
            "leg_a_rtt_ms": round(self.leg_a_rtt_ms, 2),
            "leg_b_rtt_ms": round(self.leg_b_rtt_ms, 2),
            "leg_a_throughput_mbps": round(self.leg_a_throughput_mbps, 2),
            "leg_b_throughput_mbps": round(self.leg_b_throughput_mbps, 2),
            "combined_throughput_mbps": round(self.combined_throughput_mbps, 2),
            "gain_pct": round(self.gain_pct, 1),
            "circuit_a_id": self.circuit_a_id,
            "circuit_b_id": self.circuit_b_id,
            "mode": self.mode,
            "enabled_at": self.enabled_at,
        }


@dataclass
class ActiveGlobeCommand:
    command_id: GlobeCommandId
    category: Literal["attack", "defence"]
    label: str
    scenario_ref: str
    target_node_ids: list[str]
    focus_lat: float
    focus_lon: float
    mode: Literal["real", "simulated"]
    backend_record_id: str | None = None
    summary: str = ""
    started_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "command_id": self.command_id,
            "category": self.category,
            "label": self.label,
            "scenario_ref": self.scenario_ref,
            "target_node_ids": list(self.target_node_ids),
            "focus": {"lat": round(self.focus_lat, 4), "lon": round(self.focus_lon, 4)},
            "mode": self.mode,
            "backend_record_id": self.backend_record_id,
            "summary": self.summary,
            "started_at": self.started_at,
        }


COMMAND_METADATA: dict[GlobeCommandId, tuple[Literal["attack", "defence"], str, str]] = {
    "timing_correlation": ("attack", "End-to-End Timing Correlation", "S16/S17"),
    "website_fingerprinting": ("attack", "Website Fingerprinting", "S20"),
    "guard_sybil_eclipse": ("attack", "Guard / Sybil Eclipse", "S13/S21"),
    "relay_dos": ("attack", "Relay DoS / Selective Drop", "S22/S23"),
    "s24_node_isolation": ("defence", "S24 Node Isolation Shield", "S24"),
    "s25_cover_traffic": ("defence", "S25 ONYX Cover Traffic", "S25"),
    "s26_traffic_shaping": ("defence", "S26 Kernel Traffic Shaping", "S26"),
    "tor_padding": ("defence", "Tor Native Padding", "S25-PAD"),
}


class GeoInfrastructureService:
    """Authoritative coordinator for Phase 14 geo-infrastructure, physics, censorship & visualizers."""

    def __init__(
        self,
        *,
        settings: Settings,
        db: DatabaseManager,
        bus: EventBus,
        sampler: ResourceSampler,
        labd_client: LabdClient,
        tor_manager: TorDeploymentManager,
        emulation_service: EmulationService,
        attack_service: AttackService,
        defence_service: DefenceService,
    ) -> None:
        self.settings = settings
        self.db = db
        self.bus = bus
        self.sampler = sampler
        self.labd_client = labd_client
        self.tor_manager = tor_manager
        self.emulation_service = emulation_service
        self.attack_service = attack_service
        self.defence_service = defence_service

        self.cables: dict[str, SubmarineCable] = {c.id: c for c in build_default_cables()}
        self.satellites: dict[str, SatelliteNode] = {s.id: s for s in build_default_satellites()}
        self.node_transport: dict[str, TransportPreference] = {}
        self.censorship: dict[str, CountryCensorshipState] = {}
        self.conflux: ConfluxSession | None = None
        self.active_commands: dict[GlobeCommandId, ActiveGlobeCommand] = {}
        self.recent_failovers: list[dict[str, Any]] = []
        self.bgp_hijack: BgpHijackState = BgpHijackState()
        self.rpki_defense: RpkiCounterRaptorState = RpkiCounterRaptorState()
        pow_ok, pow_reason = detect_tor_pow_support(self.settings.tor_binary)
        self.onion_pow: OnionPowState = OnionPowState(
            pow_supported=pow_ok,
            pow_support_reason=pow_reason,
            torrc_directives=OnionPowConfig().torrc_lines(),
        )
        self.circuit_padding: CircuitPaddingState = CircuitPaddingState()
        self.research_bundles: dict[str, dict[str, Any]] = {}
        self.live_world: LiveWorldState = LiveWorldState(
            enabled=False,
            source="demo",
            cache_path=str(self.settings.resolved_runtime_dir / ONIONOO_CACHE_FILENAME),
            country_weights=build_demo_country_weights(),
            mode="simulated",
        )
        self.agency_tradecraft: AgencyTradecraftState = AgencyTradecraftState()
        self._refresh_circuit_padding_state(None, {}, None)

    def _topology_service(self) -> TopologyService:
        return TopologyService(
            db=self.db,
            bus=self.bus,
            settings=self.settings,
            sampler=self.sampler,
        )

    async def _load_topology(self, topology_id: str | None) -> TopologyModel | None:
        active_dep = self.tor_manager.get_active()
        resolved_id = topology_id or (active_dep.topology.id if active_dep is not None else None)
        if not resolved_id:
            async with self.db.read_session() as session:
                summaries = await TopologyRepository.list_summaries(session)
                if not summaries:
                    return None
                resolved_id = str(summaries[0]["id"])
        async with self.db.read_session() as session:
            return await TopologyRepository.get_full(session, resolved_id)

    def _resolve_node_country_meta(self, node: NodeModel) -> dict[str, Any]:
        geo, _is_fallback = resolve_node_geo(node)
        cfg_cc = node.config.get("country_code") if isinstance(node.config, dict) else None
        profile: CountryProfile | None = resolve_country(cfg_cc) if isinstance(cfg_cc, str) else None
        if profile is None:
            for tag in node.tags:
                if tag.lower().startswith("cc:"):
                    profile = resolve_country(tag.split(":", 1)[1])
                    if profile is not None:
                        break
        if profile is None:
            profile = nearest_country_for_coords(geo.lat, geo.lon)

        as_number = (
            str(node.config.get("as_number"))
            if isinstance(node.config, dict) and node.config.get("as_number")
            else profile.as_number
        )
        as_org = (
            str(node.config.get("as_org"))
            if isinstance(node.config, dict) and node.config.get("as_org")
            else profile.as_org
        )
        bloc_raw = node.config.get("jurisdiction_bloc") if isinstance(node.config, dict) else None
        bloc: JurisdictionBloc = (
            bloc_raw
            if bloc_raw in ("five_eyes", "nine_eyes", "fourteen_eyes", "non_aligned")
            else profile.jurisdiction_bloc
        )
        transport_raw = self.node_transport.get(node.id)
        if transport_raw is None and isinstance(node.config, dict):
            cfg_t = node.config.get("transport_preference")
            if cfg_t in ("auto", "subsea_fiber", "leo_satellite", "meo_satellite", "geo_satellite"):
                transport_raw = cfg_t
        transport: TransportPreference = transport_raw or "auto"

        return {
            "node_id": node.id,
            "name": node.name,
            "kind": node.kind.value,
            "lat": geo.lat,
            "lon": geo.lon,
            "basis": geo.basis,
            "country_code": profile.code,
            "country_name": profile.name,
            "region": profile.region,
            "hub_city": profile.hub_city,
            "as_number": as_number,
            "as_org": as_org,
            "jurisdiction_bloc": bloc,
            "transport_preference": transport,
        }

    def _compute_topology_link_physics(self, topo: TopologyModel) -> dict[str, dict[str, Any]]:
        meta_by_id = {n.id: self._resolve_node_country_meta(n) for n in topo.nodes}
        results: dict[str, dict[str, Any]] = {}
        for link in topo.links:
            if link.kind == "logical":
                continue
            ma = meta_by_id.get(link.a)
            mb = meta_by_id.get(link.b)
            if ma is None or mb is None:
                continue
            # Respect explicit link-level medium override if configured; otherwise derive from endpoints
            link_medium = getattr(link.conditions, "medium", "auto")
            if link_medium in ("subsea_fiber", "leo_satellite", "meo_satellite", "geo_satellite"):
                pref = link_medium
            else:
                pref = self._resolve_pair_transport_pref(ma, mb)
            if link_medium == "terrestrial_fiber":
                phys = compute_link_physics(
                    lat_a=float(ma["lat"]),
                    lon_a=float(ma["lon"]),
                    lat_b=float(mb["lat"]),
                    lon_b=float(mb["lon"]),
                    cables={},
                    satellites={},
                    transport_pref="auto",
                )
            else:
                phys = compute_link_physics(
                    lat_a=float(ma["lat"]),
                    lon_a=float(ma["lon"]),
                    lat_b=float(mb["lat"]),
                    lon_b=float(mb["lon"]),
                    cables=self.cables,
                    satellites=self.satellites,
                    transport_pref=pref,  # type: ignore[arg-type]
                )
            censor_a = self.censorship.get(str(ma["country_code"]))
            censor_b = self.censorship.get(str(mb["country_code"]))
            censorship_blocked = bool(
                (censor_a and censor_a.effective_blocked) or (censor_b and censor_b.effective_blocked)
            )
            webtunnel_pierced = bool(
                (
                    censor_a
                    and censor_a.standard_tor_blocked
                    and censor_a.bypass_method == "webtunnel"
                    and not censor_a.effective_blocked
                )
                or (
                    censor_b
                    and censor_b.standard_tor_blocked
                    and censor_b.bypass_method == "webtunnel"
                    and not censor_b.effective_blocked
                )
            )
            satellite_pierced = bool(
                (censor_a and censor_a.standard_tor_blocked and censor_a.bypass_method == "satellite_bridge")
                or (
                    censor_b
                    and censor_b.standard_tor_blocked
                    and censor_b.bypass_method == "satellite_bridge"
                )
            )
            results[link.id] = {
                "link_id": link.id,
                "a": link.a,
                "b": link.b,
                "node_a_name": ma["name"],
                "node_b_name": mb["name"],
                "country_a": ma["country_code"],
                "country_b": mb["country_code"],
                "censorship_blocked": censorship_blocked,
                "webtunnel_pierced": webtunnel_pierced,
                "satellite_pierced": satellite_pierced,
                **phys.to_dict(),
            }
        return results

    def _resolve_pair_transport_pref(
        self,
        ma: dict[str, Any],
        mb: dict[str, Any],
    ) -> TransportPreference:
        # Satellite bridge censorship bypass overrides terrestrial fiber automatically
        for m in (ma, mb):
            cs = self.censorship.get(str(m["country_code"]))
            if cs and cs.standard_tor_blocked and cs.bypass_method == "satellite_bridge":
                return "leo_satellite"
        for key in (ma["transport_preference"], mb["transport_preference"]):
            if key == "leo_satellite":
                return "leo_satellite"
            if key == "meo_satellite":
                return "meo_satellite"
            if key == "geo_satellite":
                return "geo_satellite"
        for key in (ma["transport_preference"], mb["transport_preference"]):
            if key == "subsea_fiber":
                return "subsea_fiber"
        return "auto"

    def _compute_jurisdiction_risks(
        self,
        topo: TopologyModel,
        node_meta: dict[str, dict[str, Any]],
        dep_state: LiveDeploymentState | None,
    ) -> list[dict[str, Any]]:
        risks: list[dict[str, Any]] = []
        # Evaluate live circuits first when deployment is active
        if dep_state is not None and dep_state.registry.circuits:
            for circ in dep_state.registry.circuits.values():
                if circ.status.upper() in ("CLOSED", "FAILED"):
                    continue
                hop_ids = [
                    str(h["node_id"])
                    for h in circ.path
                    if isinstance(h, dict) and isinstance(h.get("node_id"), str) and h.get("node_id")
                ]
                if len(hop_ids) < 2:
                    continue
                guard_meta = node_meta.get(hop_ids[0])
                exit_meta = node_meta.get(hop_ids[-1])
                if not guard_meta or not exit_meta:
                    continue
                ev = evaluate_path_jurisdiction_risk(
                    guard_country=str(guard_meta["country_code"]),
                    guard_as=str(guard_meta["as_number"]),
                    guard_bloc=guard_meta["jurisdiction_bloc"],
                    exit_country=str(exit_meta["country_code"]),
                    exit_as=str(exit_meta["as_number"]),
                    exit_bloc=exit_meta["jurisdiction_bloc"],
                )
                risks.append(
                    {
                        "id": f"risk_{circ.id}",
                        "source_kind": "live_circuit",
                        "circuit_id": circ.id,
                        "guard_node_id": hop_ids[0],
                        "guard_name": guard_meta["name"],
                        "exit_node_id": hop_ids[-1],
                        "exit_name": exit_meta["name"],
                        "mode": "inferred",
                        **ev,
                    }
                )
        # Also evaluate structural Guard -> Exit pairs across topology so risks show before deploy too
        guards = [n for n in topo.nodes if n.kind == NodeKind.GUARD]
        exits = [n for n in topo.nodes if n.kind == NodeKind.EXIT]
        for g in guards[:6]:
            gm = node_meta[g.id]
            for e in exits[:6]:
                em = node_meta[e.id]
                ev = evaluate_path_jurisdiction_risk(
                    guard_country=str(gm["country_code"]),
                    guard_as=str(gm["as_number"]),
                    guard_bloc=gm["jurisdiction_bloc"],
                    exit_country=str(em["country_code"]),
                    exit_as=str(em["as_number"]),
                    exit_bloc=em["jurisdiction_bloc"],
                )
                risks.append(
                    {
                        "id": f"pair_{g.id}_{e.id}",
                        "source_kind": "topology_pair",
                        "circuit_id": None,
                        "guard_node_id": g.id,
                        "guard_name": g.name,
                        "exit_node_id": e.id,
                        "exit_name": e.name,
                        "mode": "inferred",
                        **ev,
                    }
                )
        severity_order = {"critical": 0, "high": 1, "moderate": 2, "low": 3}
        if self.bgp_hijack.active and (
            self.bgp_hijack.topology_id is None or self.bgp_hijack.topology_id == topo.id
        ):
            alert = self.bgp_hijack.correlation_risk_alert or {}
            t_nid = self.bgp_hijack.target_node_id or (guards[0].id if guards else "")
            t_name = self.bgp_hijack.target_node_name or "target-relay"
            e_nid = exits[0].id if exits else t_nid
            e_name = exits[0].name if exits else t_name
            risks.insert(
                0,
                {
                    "id": f"bgp_hijack_{self.bgp_hijack.hijack_id}",
                    "source_kind": "bgp_hijack",
                    "circuit_id": None,
                    "guard_node_id": t_nid,
                    "guard_name": t_name,
                    "exit_node_id": e_nid,
                    "exit_name": e_name,
                    "mode": "inferred",
                    "risk_level": "critical",
                    "reasons": [
                        str(
                            alert.get("detail")
                            or (
                                f"Rogue {self.bgp_hijack.rogue_as} ({self.bgp_hijack.rogue_country}) "
                                f"hijacked {self.bgp_hijack.announced_prefix} via more-specific BGP prefix."
                            )
                        )
                    ],
                    "guard_country": self.bgp_hijack.rogue_country,
                    "guard_as": self.bgp_hijack.rogue_as,
                    "guard_bloc": "non_aligned",
                    "exit_country": self.bgp_hijack.target_country,
                    "exit_as": self.bgp_hijack.target_as,
                    "exit_bloc": "non_aligned",
                },
            )
        risks.sort(key=lambda r: severity_order.get(str(r["risk_level"]), 9))
        return risks[:16]

    def _refresh_rpki_tables(
        self,
        topo: TopologyModel,
        node_meta: dict[str, dict[str, Any]],
        dep_state: LiveDeploymentState | None,
    ) -> None:
        node_ips: dict[str, str] = {}
        if dep_state is not None and dep_state.ns_plan is not None:
            for nid, np in dep_state.ns_plan.nodes.items():
                node_ips[nid] = np.ipv4_address
        roa_list = build_roa_table(
            node_meta=node_meta,
            lab_cidr=topo.lab_cidr or self.settings.lab_cidr,
            rpki_enabled=self.rpki_defense.rpki_rov_enabled,
            node_ips=node_ips,
        )
        self.rpki_defense.roa_entries = [r.to_dict() for r in roa_list]
        self.rpki_defense.guard_weights = compute_counter_raptor_guard_weights(
            node_meta=node_meta,
            rogue_as=self.bgp_hijack.rogue_as,
            rogue_country=self.bgp_hijack.rogue_country,
            rogue_lat=self.bgp_hijack.rogue_lat,
            rogue_lon=self.bgp_hijack.rogue_lon,
            rpki_enabled=self.rpki_defense.enabled,
            compromised_guard_id=(
                self.bgp_hijack.target_node_id
                if self.bgp_hijack.active and self.bgp_hijack.target_role == "guard"
                else None
            ),
        )

    async def get_state(self, *, topology_id: str | None = None) -> dict[str, Any]:
        """Return full Phase 14 geo-infrastructure state snapshot."""
        topo = await self._load_topology(topology_id)
        dep_state = self.tor_manager.get_active()
        as_of_seq = await self.bus.latest_seq()

        node_meta: dict[str, dict[str, Any]] = {}
        link_physics: dict[str, dict[str, Any]] = {}
        jurisdiction_risks: list[dict[str, Any]] = []
        circuit_xrays: list[dict[str, Any]] = []
        if topo is not None:
            node_meta = {n.id: self._resolve_node_country_meta(n) for n in topo.nodes}
            link_physics = self._compute_topology_link_physics(topo)
            jurisdiction_risks = self._compute_jurisdiction_risks(topo, node_meta, dep_state)
            self._refresh_rpki_tables(topo, node_meta, dep_state)
            self._refresh_onion_pow_state(topo, node_meta, dep_state)
            self._refresh_circuit_padding_state(topo, node_meta, dep_state)
            self._refresh_agency_tradecraft_state(topo, node_meta)
            circuit_xrays = self._build_circuit_xrays(topo, node_meta, link_physics, dep_state)
        else:
            self._refresh_onion_pow_state(None, {}, dep_state)
            self._refresh_circuit_padding_state(None, {}, dep_state)
            self._refresh_agency_tradecraft_state(None, {})

        shells_summary: dict[str, dict[str, Any]] = {}
        for shell in ("LEO", "MEO", "GEO"):
            sats = [s for s in self.satellites.values() if s.shell == shell]
            op_count = sum(1 for s in sats if s.status == "operational")
            shells_summary[shell] = {
                "shell": shell,
                "total": len(sats),
                "operational": op_count,
                "status": "operational" if op_count > 0 else "offline",
            }

        conflux_payload: dict[str, Any]
        if self.conflux is not None and (topo is None or self.conflux.topology_id == topo.id):
            conflux_payload = self.conflux.to_dict()
        else:
            conflux_payload = {"enabled": False}

        return {
            "topology_id": topo.id if topo else None,
            "deployment_id": dep_state.deployment_id if dep_state else None,
            "namespaced_active": bool(
                dep_state is not None
                and dep_state.tor_backend == "namespaced"
                and dep_state.ns_plan is not None
            ),
            "countries": [c.to_dict() for c in COUNTRIES_CATALOGUE],
            "cables": [c.to_dict() for c in self.cables.values()],
            "satellites": [s.to_dict() for s in self.satellites.values()],
            "satellite_shells": shells_summary,
            "censorship": {cc: st.to_dict() for cc, st in self.censorship.items()},
            "nodes": node_meta,
            "link_physics": link_physics,
            "jurisdiction_risks": jurisdiction_risks,
            "conflux": conflux_payload,
            "active_commands": [cmd.to_dict() for cmd in self.active_commands.values()],
            "recent_failovers": list(self.recent_failovers[-12:]),
            "bgp_hijack": self.bgp_hijack.to_dict(),
            "rpki_defense": self.rpki_defense.to_dict(),
            "onion_pow": self.onion_pow.to_dict(),
            "circuit_padding": self.circuit_padding.to_dict(),
            "circuit_xrays": circuit_xrays,
            "live_world": self.live_world.to_dict(),
            "agency_tradecraft": self.agency_tradecraft.to_dict(),
            "as_of_seq": as_of_seq,
        }

    async def build_multi_country_topology(
        self,
        *,
        name: str,
        description: str = "",
        tor_backend: Literal["loopback", "namespaced"] = "namespaced",
        clients: int = 1,
        bridges: int = 1,
        guards: int = 2,
        middles: int = 2,
        exits: int = 2,
        onion_services: int = 1,
        authorities: int = 2,
        country_codes: list[str] | None = None,
        role_countries: dict[str, list[str]] | None = None,
        apply_physics: bool = True,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Dynamically create a multi-country Tor topology with AS/bloc tagging & fiber physics."""
        default_pool = [
            "PK",
            "DE",
            "CH",
            "US",
            "GB",
            "FR",
            "SG",
            "JP",
            "NL",
            "IS",
            "SE",
            "BR",
        ]
        pool_codes = [c.upper() for c in (country_codes or default_pool) if resolve_country(c) is not None]
        if not pool_codes:
            pool_codes = default_pool

        def _pick_country(role_key: str, idx: int) -> CountryProfile:
            if role_countries and role_key in role_countries and role_countries[role_key]:
                rc_list = [c.upper() for c in role_countries[role_key] if resolve_country(c) is not None]
                if rc_list:
                    prof = resolve_country(rc_list[idx % len(rc_list)])
                    if prof is not None:
                        return prof
            prof = resolve_country(pool_codes[(idx + _role_offset(role_key)) % len(pool_codes)])
            return prof or COUNTRIES_CATALOGUE[0]

        def _role_offset(role_key: str) -> int:
            return {
                "clients": 0,
                "bridges": 1,
                "guards": 2,
                "middles": 4,
                "exits": 6,
                "onion_services": 8,
                "authorities": 3,
                "servers": 7,
            }.get(role_key, 0)

        # Deterministic slight coordinate spread when multiple nodes share a country
        seen_per_country: dict[str, int] = {}

        def _make_node(
            node_name: str,
            kind: NodeKind,
            role_key: str,
            idx: int,
            arch_x: float,
            arch_y: float,
            extra_cfg: dict[str, Any] | None = None,
        ) -> dict[str, Any]:
            prof = _pick_country(role_key, idx)
            dup = seen_per_country.get(prof.code, 0)
            seen_per_country[prof.code] = dup + 1
            angle = dup * 1.4
            lat = max(-85.0, min(85.0, round(prof.lat + math.sin(angle) * dup * 0.65, 4)))
            lon = max(-179.0, min(179.0, round(prof.lon + math.cos(angle) * dup * 0.85, 4)))
            cfg: dict[str, Any] = {
                "country_code": prof.code,
                "as_number": prof.as_number,
                "as_org": prof.as_org,
                "jurisdiction_bloc": prof.jurisdiction_bloc,
                "transport_preference": "auto",
            }
            if extra_cfg:
                cfg.update(extra_cfg)
            return {
                "name": node_name,
                "kind": kind.value,
                "execution": Execution.LAB_HOST.value
                if kind in (NodeKind.ROUTER, NodeKind.SERVER)
                else Execution.TOR_PROCESS.value,
                "config": cfg,
                "layout": {
                    "architect": [arch_x, arch_y],
                    "globe": {"lat": lat, "lon": lon, "basis": "declared"},
                },
                "tags": [f"cc:{prof.code}", f"as:{prof.as_number}", f"bloc:{prof.jurisdiction_bloc}"],
            }

        nodes_spec: list[dict[str, Any]] = []
        links_spec: list[dict[str, Any]] = []

        # Core router + lab HTTP target server for exit & onion service traffic
        nodes_spec.append(_make_node("core-ixp-router", NodeKind.ROUTER, "authorities", 0, 520, 40))
        nodes_spec.append(
            _make_node(
                "lab-origin-server",
                NodeKind.SERVER,
                "exits",
                0,
                1040,
                220,
                {"service_type": "http", "listen_port": 8080},
            )
        )

        auth_names: list[str] = []
        for i in range(authorities):
            n = f"auth-{i + 1:02d}"
            auth_names.append(n)
            nodes_spec.append(
                _make_node(
                    n,
                    NodeKind.DIR_AUTH,
                    "authorities",
                    i,
                    180 + i * 180,
                    60,
                    {"nickname": f"Auth{i + 1:02d}", "or_port": 5000 + i, "dir_port": 7000 + i},
                )
            )

        client_names: list[str] = []
        for i in range(clients):
            n = f"client-{i + 1:02d}"
            client_names.append(n)
            nodes_spec.append(
                _make_node(
                    n,
                    NodeKind.TOR_CLIENT,
                    "clients",
                    i,
                    60,
                    180 + i * 110,
                    {
                        "socks_port": 9050 + i,
                        "use_bridges": bridges > 0,
                        "bridge_transport": "obfs4" if bridges > 0 else "none",
                    },
                )
            )

        bridge_names: list[str] = []
        for i in range(bridges):
            n = f"bridge-{i + 1:02d}"
            bridge_names.append(n)
            nodes_spec.append(
                _make_node(
                    n,
                    NodeKind.BRIDGE,
                    "bridges",
                    i,
                    240,
                    180 + i * 110,
                    {"nickname": f"Bridge{i + 1:02d}", "or_port": 9200 + i, "transport": "obfs4"},
                )
            )

        guard_names: list[str] = []
        for i in range(guards):
            n = f"guard-{i + 1:02d}"
            guard_names.append(n)
            nodes_spec.append(
                _make_node(
                    n,
                    NodeKind.GUARD,
                    "guards",
                    i,
                    430,
                    180 + i * 110,
                    {
                        "nickname": f"Guard{i + 1:02d}",
                        "requested_role": "guard",
                        "hsdir": True,
                        "or_port": 9010 + i,
                    },
                )
            )

        middle_names: list[str] = []
        for i in range(middles):
            n = f"middle-{i + 1:02d}"
            middle_names.append(n)
            nodes_spec.append(
                _make_node(
                    n,
                    NodeKind.MIDDLE,
                    "middles",
                    i,
                    640,
                    180 + i * 110,
                    {
                        "nickname": f"Middle{i + 1:02d}",
                        "requested_role": "middle",
                        "hsdir": True,
                        "or_port": 9030 + i,
                    },
                )
            )

        exit_names: list[str] = []
        for i in range(exits):
            n = f"exit-{i + 1:02d}"
            exit_names.append(n)
            nodes_spec.append(
                _make_node(
                    n,
                    NodeKind.EXIT,
                    "exits",
                    i,
                    840,
                    180 + i * 110,
                    {
                        "nickname": f"Exit{i + 1:02d}",
                        "requested_role": "exit",
                        "exit_policy": "lab_only",
                        "or_port": 9050 + i + 20,
                    },
                )
            )

        hs_names: list[str] = []
        for i in range(onion_services):
            n = f"onion-{i + 1:02d}"
            hs_names.append(n)
            nodes_spec.append(
                _make_node(
                    n,
                    NodeKind.ONION_SERVICE,
                    "onion_services",
                    i,
                    1040,
                    360 + i * 110,
                    {"target_server_node": "lab-origin-server", "target_port": 8080, "virtual_port": 80},
                )
            )

        node_by_name = {n["name"]: n for n in nodes_spec}
        seen_pairs: set[tuple[str, str]] = set()

        def _add_link(a_name: str, b_name: str, kind: Literal["wan", "lan", "logical"] = "wan") -> None:
            key = (min(a_name, b_name), max(a_name, b_name))
            if a_name == b_name or key in seen_pairs:
                return
            seen_pairs.add(key)
            na = node_by_name[a_name]["layout"]["globe"]
            nb = node_by_name[b_name]["layout"]["globe"]
            conditions: dict[str, Any] = {}
            if apply_physics and kind != "logical":
                phys = compute_link_physics(
                    lat_a=float(na["lat"]),
                    lon_a=float(na["lon"]),
                    lat_b=float(nb["lat"]),
                    lon_b=float(nb["lon"]),
                    cables=self.cables,
                    satellites=self.satellites,
                )
                conditions = {
                    "delay_ms": round(phys.rtt_ms, 2),
                    "jitter_ms": round(phys.jitter_ms, 2),
                    "loss_pct": round(phys.loss_pct, 2),
                    "direction": "both",
                }
            links_spec.append({"a": a_name, "b": b_name, "kind": kind, "conditions": conditions})

        # Wire realistic layered intercontinental Tor WAN mesh (with bounded fan-out for large 1..N scaling)
        def _connect_layers(layer_a: list[str], layer_b: list[str], max_fanout: int = 4) -> None:
            if not layer_a or not layer_b:
                return
            if len(layer_a) * len(layer_b) <= 48:
                for a_n in layer_a:
                    for b_n in layer_b:
                        _add_link(a_n, b_n, "wan")
                return
            fan = min(len(layer_b), max_fanout)
            for idx_a, a_n in enumerate(layer_a):
                for step in range(fan):
                    _add_link(a_n, layer_b[(idx_a + step) % len(layer_b)], "wan")

        for a_name in auth_names:
            _add_link("core-ixp-router", a_name, "wan")
        _connect_layers(client_names, bridge_names)
        _connect_layers(client_names, guard_names)
        _connect_layers(bridge_names, guard_names)
        for g_name in guard_names:
            _add_link("core-ixp-router", g_name, "wan")
        _connect_layers(guard_names, middle_names)
        _connect_layers(middle_names, exit_names)
        _connect_layers(middle_names, hs_names)
        for e_name in exit_names:
            _add_link(e_name, "lab-origin-server", "wan")
        for h_name in hs_names:
            _add_link(h_name, "lab-origin-server", "lan")

        svc = self._topology_service()
        topo, seq = await svc.create_topology(
            name=name,
            description=description or "Phase 14 Multi-Country Geo-Physics Tor Topology",
            tor_backend=tor_backend,
            lab_cidr=None,
            initial_nodes=nodes_spec,
            initial_links=links_spec,
            actor=actor,
        )
        geo_state = await self.get_state(topology_id=topo.id)
        return {
            "topology": topo.model_dump(mode="json"),
            "node_count": len(topo.nodes),
            "link_count": len(topo.links),
            "physics_applied": apply_physics,
            "geo_state": geo_state,
            "as_of_seq": seq,
        }

    async def pin_node_country(
        self,
        *,
        topology_id: str,
        node_id: str,
        country_code: str,
        apply_physics: bool = True,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Pin an existing node to a nominated country, updating coordinates, AS, bloc, and link delays."""
        prof = resolve_country(country_code)
        if prof is None:
            raise OnyxError(
                "UNKNOWN_COUNTRY_CODE",
                f"Country code '{country_code}' is not in ONYX's offline country catalogue.",
                http_status=422,
            )
        svc = self._topology_service()
        topo, _, _ = await svc.get_topology(topology_id)
        node = next((n for n in topo.nodes if n.id == node_id), None)
        if node is None:
            raise NotFoundError("node", node_id)

        new_cfg = dict(node.config)
        new_cfg["country_code"] = prof.code
        new_cfg["as_number"] = prof.as_number
        new_cfg["as_org"] = prof.as_org
        new_cfg["jurisdiction_bloc"] = prof.jurisdiction_bloc

        other_tags = [
            t for t in node.tags if not (t.startswith("cc:") or t.startswith("as:") or t.startswith("bloc:"))
        ]
        new_tags = [*other_tags, f"cc:{prof.code}", f"as:{prof.as_number}", f"bloc:{prof.jurisdiction_bloc}"]

        updated_node, new_version, seq = await svc.update_node(
            topology_id,
            node_id,
            expected_version=topo.version,
            name=None,
            kind=None,
            execution=None,
            config=new_cfg,
            layout=NodeLayout(
                architect=node.layout.architect,
                globe=GeoPosition(lat=prof.lat, lon=prof.lon, basis="declared"),
            ),
            tags=new_tags,
            adversary_profile_id=None,
            adversary_profile_provided=False,
            actor=actor,
        )

        physics_summary: dict[str, Any] | None = None
        if apply_physics:
            physics_summary = await self.apply_distance_physics(topology_id=topology_id, actor=actor)
            seq = int(physics_summary["as_of_seq"])

        return {
            "topology_id": topology_id,
            "version": new_version,
            "node": updated_node.model_dump(mode="json"),
            "country": prof.to_dict(),
            "physics": physics_summary,
            "as_of_seq": seq,
        }

    async def apply_distance_physics(
        self,
        *,
        topology_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Compute fiber/orbital RTT + jitter for all links and enforce via labd tc netem if deployed."""
        topo = await self._load_topology(topology_id)
        if topo is None:
            raise NotFoundError("topology", topology_id or "active")

        link_physics = self._compute_topology_link_physics(topo)
        dep_state = self.tor_manager.get_active()
        namespaced = bool(
            dep_state is not None
            and dep_state.topology.id == topo.id
            and dep_state.tor_backend == "namespaced"
            and dep_state.ns_plan is not None
        )

        enforced_links: list[str] = []
        failed_links: list[dict[str, str]] = []
        if namespaced and dep_state is not None:
            for link_id, phys in link_physics.items():
                cond = LinkConditions(
                    delay_ms=float(phys["rtt_ms"]) if float(phys["loss_pct"]) < 100.0 else 0.0,
                    jitter_ms=float(phys["jitter_ms"])
                    if float(phys["loss_pct"]) < 100.0 and float(phys["rtt_ms"]) > 0
                    else 0.0,
                    loss_pct=float(phys["loss_pct"]),
                    direction="both",
                )
                try:
                    await self.emulation_service.apply_link_conditions(
                        link_id,
                        cond,
                        deployment_id=dep_state.deployment_id,
                        scope="link",
                        actor=actor,
                    )
                    enforced_links.append(link_id)
                except OnyxError as exc:
                    failed_links.append({"link_id": link_id, "error": exc.detail})

        mode = Mode.REAL if (namespaced and enforced_links) else Mode.SIMULATED
        payload = {
            "topology_id": topo.id,
            "deployment_id": dep_state.deployment_id if dep_state else None,
            "namespaced_enforced": bool(namespaced and enforced_links),
            "enforced_link_count": len(enforced_links),
            "total_links_computed": len(link_physics),
            "failed_links": failed_links,
            "link_physics": link_physics,
            "mode": mode.value,
        }
        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="geo.apply_physics",
                target=topo.id,
                outcome="ok",
                details={"enforced_link_count": len(enforced_links), "mode": mode.value},
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.physics_applied",
                payload=payload,
                source="geo.physics",
                mode=mode,
                severity=EventSeverity.NOTICE,
                topology_id=topo.id,
                topology_version=topo.version,
                subject=SubjectRef(deployment_id=dep_state.deployment_id if dep_state else None),
            )
        self.bus.fanout(env)
        return {**payload, "as_of_seq": env.seq}

    async def toggle_cable(
        self,
        *,
        cable_id: str,
        status: CableStatus | None = None,
        topology_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Toggle a submarine cable ON (operational) or OFF (severed) mid-simulation with live failover."""
        cable = self.cables.get(cable_id)
        if cable is None:
            raise NotFoundError("submarine_cable", cable_id)

        topo = await self._load_topology(topology_id)
        before_physics = self._compute_topology_link_physics(topo) if topo is not None else {}

        previous_status = cable.status
        next_status: CableStatus = (
            status if status is not None else ("severed" if cable.status == "operational" else "operational")
        )
        cable.status = next_status

        after_physics = self._compute_topology_link_physics(topo) if topo is not None else {}
        dep_state = self.tor_manager.get_active()
        namespaced = bool(
            dep_state is not None
            and topo is not None
            and dep_state.topology.id == topo.id
            and dep_state.tor_backend == "namespaced"
            and dep_state.ns_plan is not None
        )

        affected_links: list[dict[str, Any]] = []
        failover_events: list[dict[str, Any]] = []
        loss_injected_links: list[str] = []

        for link_id, after in after_physics.items():
            before = before_physics.get(link_id, {})
            was_using_cable = before.get("cable_id") == cable_id
            now_using_cable = after.get("cable_id") == cable_id
            changed_medium = before.get("transport_medium") != after.get("transport_medium")
            changed_rtt = abs(float(before.get("rtt_ms", 0)) - float(after.get("rtt_ms", 0))) > 0.5
            if not (was_using_cable or now_using_cable or changed_medium or changed_rtt):
                continue

            entry = {
                "link_id": link_id,
                "node_a": after["a"],
                "node_b": after["b"],
                "previous_medium": before.get("transport_medium"),
                "new_medium": after["transport_medium"],
                "previous_cable_id": before.get("cable_id"),
                "new_cable_id": after.get("cable_id"),
                "satellite_id": after.get("satellite_id"),
                "previous_rtt_ms": before.get("rtt_ms"),
                "new_rtt_ms": after["rtt_ms"],
                "loss_pct": after["loss_pct"],
                "failover_reason": after.get("failover_reason"),
            }
            affected_links.append(entry)

            if namespaced and dep_state is not None:
                # Step 1: On cable sever, inject 100% packet loss transiently via labd tc netem
                if next_status == "severed" and was_using_cable:
                    try:
                        await self.emulation_service.apply_link_conditions(
                            link_id,
                            LinkConditions(delay_ms=0.0, jitter_ms=0.0, loss_pct=100.0, direction="both"),
                            deployment_id=dep_state.deployment_id,
                            scope="link",
                            actor=actor,
                        )
                        loss_injected_links.append(link_id)
                    except OnyxError:
                        pass
                # Step 2: Apply failover transport RTT (if alternate cable or satellite exists)
                if float(after["loss_pct"]) < 100.0:
                    try:
                        await self.emulation_service.apply_link_conditions(
                            link_id,
                            LinkConditions(
                                delay_ms=float(after["rtt_ms"]),
                                jitter_ms=float(after["jitter_ms"]) if float(after["rtt_ms"]) > 0 else 0.0,
                                loss_pct=0.0,
                                direction="both",
                            ),
                            deployment_id=dep_state.deployment_id,
                            scope="link",
                            actor=actor,
                        )
                    except OnyxError:
                        pass

            if after.get("failover_active") or (next_status == "operational" and now_using_cable):
                failover_events.append(entry)

        # Trigger Tor NEWNYM on active clients when a cable is severed to rebuild circuits cleanly
        rebuilt_clients: list[str] = []
        if dep_state is not None and topo is not None and next_status == "severed":
            for node in topo.nodes:
                if node.kind == NodeKind.TOR_CLIENT:
                    try:
                        await self.tor_manager.send_newnym(node.id, deployment_id=dep_state.deployment_id)
                        rebuilt_clients.append(node.id)
                    except Exception:  # noqa: S110
                        pass

        lat_mid, lon_mid = cable.midpoint
        mode = Mode.REAL if namespaced else Mode.SIMULATED
        toggle_payload = {
            "cable": cable.to_dict(),
            "previous_status": previous_status,
            "status": next_status,
            "focus": {"lat": lat_mid, "lon": lon_mid},
            "loss_injected_links": loss_injected_links,
            "affected_links": affected_links,
            "rebuilt_clients": rebuilt_clients,
            "namespaced_enforced": namespaced,
            "mode": mode.value,
        }

        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="geo.cable_toggle",
                target=cable_id,
                outcome="ok",
                details={"status": next_status, "affected_links": len(affected_links)},
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.cable_toggled",
                payload=toggle_payload,
                source="geo.cables",
                mode=mode,
                severity=EventSeverity.WARNING if next_status == "severed" else EventSeverity.NOTICE,
                topology_id=topo.id if topo else None,
                topology_version=topo.version if topo else None,
                subject=SubjectRef(deployment_id=dep_state.deployment_id if dep_state else None),
            )
            failover_env = None
            if failover_events:
                fo_rec = {
                    "trigger": f"cable:{cable_id}:{next_status}",
                    "focus": {"lat": lat_mid, "lon": lon_mid},
                    "failovers": failover_events,
                    "timestamp": datetime.now(UTC).isoformat(),
                    "mode": mode.value,
                }
                self.recent_failovers.append(fo_rec)
                self.recent_failovers = self.recent_failovers[-20:]
                failover_env = await self.bus.stage_in_tx(
                    session,
                    event_type="geo.circuit_failover",
                    payload=fo_rec,
                    source="geo.cables",
                    mode=mode,
                    severity=EventSeverity.NOTICE,
                    topology_id=topo.id if topo else None,
                    topology_version=topo.version if topo else None,
                    subject=SubjectRef(deployment_id=dep_state.deployment_id if dep_state else None),
                )
        self.bus.fanout(env)
        if failover_env is not None:
            self.bus.fanout(failover_env)
        return {**toggle_payload, "as_of_seq": failover_env.seq if failover_env else env.seq}

    async def toggle_satellite(
        self,
        *,
        satellite_id: str,
        status: SatelliteStatus | None = None,
        topology_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Toggle an individual LEO/MEO/GEO satellite ON or OFF mid-simulation with live failover."""
        sat = self.satellites.get(satellite_id)
        if sat is None:
            raise NotFoundError("satellite", satellite_id)
        next_status: SatelliteStatus = (
            status if status is not None else ("offline" if sat.status == "operational" else "operational")
        )
        return await self._apply_satellite_status_change(
            target_sats=[sat],
            label=f"satellite:{sat.id}",
            next_status=next_status,
            topology_id=topology_id,
            actor=actor,
        )

    async def toggle_satellite_shell(
        self,
        *,
        shell: OrbitalShell,
        status: SatelliteStatus | None = None,
        topology_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Toggle an entire orbital shell (LEO, MEO, or GEO) ON or OFF mid-simulation."""
        shell_sats = [s for s in self.satellites.values() if s.shell == shell]
        any_op = any(s.status == "operational" for s in shell_sats)
        next_status: SatelliteStatus = (
            status if status is not None else ("offline" if any_op else "operational")
        )
        return await self._apply_satellite_status_change(
            target_sats=shell_sats,
            label=f"shell:{shell}",
            next_status=next_status,
            topology_id=topology_id,
            actor=actor,
        )

    async def _apply_satellite_status_change(
        self,
        *,
        target_sats: list[SatelliteNode],
        label: str,
        next_status: SatelliteStatus,
        topology_id: str | None,
        actor: str,
    ) -> dict[str, Any]:
        topo = await self._load_topology(topology_id)
        before_physics = self._compute_topology_link_physics(topo) if topo is not None else {}

        for sat in target_sats:
            sat.status = next_status

        after_physics = self._compute_topology_link_physics(topo) if topo is not None else {}
        dep_state = self.tor_manager.get_active()
        namespaced = bool(
            dep_state is not None
            and topo is not None
            and dep_state.topology.id == topo.id
            and dep_state.tor_backend == "namespaced"
            and dep_state.ns_plan is not None
        )

        affected_links: list[dict[str, Any]] = []
        for link_id, after in after_physics.items():
            before = before_physics.get(link_id, {})
            if (
                before.get("satellite_id") != after.get("satellite_id")
                or before.get("transport_medium") != after.get("transport_medium")
                or abs(float(before.get("rtt_ms", 0)) - float(after.get("rtt_ms", 0))) > 0.5
            ):
                affected_links.append(
                    {
                        "link_id": link_id,
                        "previous_medium": before.get("transport_medium"),
                        "new_medium": after["transport_medium"],
                        "previous_satellite_id": before.get("satellite_id"),
                        "new_satellite_id": after.get("satellite_id"),
                        "new_rtt_ms": after["rtt_ms"],
                        "loss_pct": after["loss_pct"],
                        "failover_reason": after.get("failover_reason"),
                    }
                )
                if namespaced and dep_state is not None:
                    try:
                        await self.emulation_service.apply_link_conditions(
                            link_id,
                            LinkConditions(
                                delay_ms=float(after["rtt_ms"]) if float(after["loss_pct"]) < 100.0 else 0.0,
                                jitter_ms=float(after["jitter_ms"])
                                if float(after["loss_pct"]) < 100.0 and float(after["rtt_ms"]) > 0
                                else 0.0,
                                loss_pct=float(after["loss_pct"]),
                                direction="both",
                            ),
                            deployment_id=dep_state.deployment_id,
                            scope="link",
                            actor=actor,
                        )
                    except OnyxError:
                        pass

        focus_sat = target_sats[0]
        mode = Mode.REAL if namespaced else Mode.SIMULATED
        payload = {
            "target": label,
            "status": next_status,
            "satellites": [s.to_dict() for s in target_sats],
            "focus": {"lat": focus_sat.base_lat_deg, "lon": focus_sat.base_lon_deg},
            "affected_links": affected_links,
            "namespaced_enforced": namespaced,
            "mode": mode.value,
        }
        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="geo.satellite_toggle",
                target=label,
                outcome="ok",
                details={"status": next_status, "affected_links": len(affected_links)},
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.satellite_toggled",
                payload=payload,
                source="geo.satellites",
                mode=mode,
                severity=EventSeverity.WARNING if next_status == "offline" else EventSeverity.NOTICE,
                topology_id=topo.id if topo else None,
                topology_version=topo.version if topo else None,
                subject=SubjectRef(deployment_id=dep_state.deployment_id if dep_state else None),
            )
            fo_env = None
            if affected_links:
                fo_rec = {
                    "trigger": f"{label}:{next_status}",
                    "focus": {"lat": focus_sat.base_lat_deg, "lon": focus_sat.base_lon_deg},
                    "failovers": affected_links,
                    "timestamp": datetime.now(UTC).isoformat(),
                    "mode": mode.value,
                }
                self.recent_failovers.append(fo_rec)
                self.recent_failovers = self.recent_failovers[-20:]
                fo_env = await self.bus.stage_in_tx(
                    session,
                    event_type="geo.circuit_failover",
                    payload=fo_rec,
                    source="geo.satellites",
                    mode=mode,
                    severity=EventSeverity.NOTICE,
                    topology_id=topo.id if topo else None,
                    topology_version=topo.version if topo else None,
                    subject=SubjectRef(deployment_id=dep_state.deployment_id if dep_state else None),
                )
        self.bus.fanout(env)
        if fo_env is not None:
            self.bus.fanout(fo_env)
        return {**payload, "as_of_seq": fo_env.seq if fo_env else env.seq}

    async def set_node_transport(
        self,
        *,
        node_id: str,
        transport: TransportPreference,
        topology_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Switch a node between subsea fiber and LEO/MEO/GEO satellite transport via labd + tc netem."""
        topo = await self._load_topology(topology_id)
        if topo is None:
            raise NotFoundError("topology", topology_id or "active")
        node = next((n for n in topo.nodes if n.id == node_id), None)
        if node is None:
            raise NotFoundError("node", node_id)

        self.node_transport[node_id] = transport
        physics_res = await self.apply_distance_physics(topology_id=topo.id, actor=actor)
        incident = {
            lid: lp
            for lid, lp in physics_res["link_physics"].items()
            if lp["a"] == node_id or lp["b"] == node_id
        }
        return {
            "node_id": node_id,
            "node_name": node.name,
            "transport_preference": transport,
            "incident_links": incident,
            "namespaced_enforced": physics_res["namespaced_enforced"],
            "mode": physics_res["mode"],
            "as_of_seq": physics_res["as_of_seq"],
        }

    async def set_country_censorship(
        self,
        *,
        country_code: str,
        mode: CensorshipMode,
        topology_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Toggle countrywide National Firewall / DPI mode with nftables enforcement in labd."""
        prof = resolve_country(country_code)
        if prof is None:
            raise OnyxError(
                "UNKNOWN_COUNTRY_CODE",
                f"Country code '{country_code}' is not in ONYX's offline country catalogue.",
                http_status=422,
            )
        cc = prof.code
        state = self.censorship.get(cc) or CountryCensorshipState(country_code=cc)
        state.mode = mode
        if mode == "off":
            state.bypass_method = "none"
            state.webtunnel_bridge_url = None
            state.satellite_id = None
        state.updated_at = datetime.now(UTC).isoformat()
        self.censorship[cc] = state
        return await self._enforce_censorship_state(
            state=state, prof=prof, topology_id=topology_id, actor=actor
        )

    async def set_country_bypass(
        self,
        *,
        country_code: str,
        method: BypassMethod,
        topology_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Activate WebTunnel HTTPS fronting or Satellite Bridge bypass to pierce a censored country's DPI."""
        prof = resolve_country(country_code)
        if prof is None:
            raise OnyxError(
                "UNKNOWN_COUNTRY_CODE",
                f"Country code '{country_code}' is not in ONYX's offline country catalogue.",
                http_status=422,
            )
        cc = prof.code
        state = self.censorship.get(cc) or CountryCensorshipState(country_code=cc)
        if state.mode == "off" and method != "none":
            state.mode = "active_probing_obfs4_block"
        state.bypass_method = method
        state.updated_at = datetime.now(UTC).isoformat()

        if method == "webtunnel":
            # Generate real Phase 13 Lab-CA WebTunnel HTTPS fronting plan (offline, lab-CIDR validated)
            try:
                caps = inspect_capabilities(self.settings)
                plan = build_webtunnel_offline_plan(
                    runtime_dir=self.settings.resolved_runtime_dir,
                    capabilities=caps,
                    bridge_ip="127.0.0.1",
                    https_port=8443,
                    backend_port=15000,
                    lab_cidr=self.settings.lab_cidr,
                    provision_pki=True,
                )
                state.webtunnel_bridge_url = plan.bridge_url
                state.webtunnel_ca_fingerprint = plan.lab_ca.sha256_fingerprint if plan.lab_ca else None
            except Exception as exc:
                logger.warning("geo_webtunnel_plan_fallback", error=str(exc))
                state.webtunnel_bridge_url = "https://webtunnel.onyx.lab:8443/onyx-lab-tunnel"
        else:
            state.webtunnel_bridge_url = None
            state.webtunnel_ca_fingerprint = None

        if method == "satellite_bridge":
            sat = pick_best_satellite(self.satellites, prof.lat, prof.lon)
            state.satellite_id = sat.id if sat is not None else None
        else:
            state.satellite_id = None

        self.censorship[cc] = state
        return await self._enforce_censorship_state(
            state=state, prof=prof, topology_id=topology_id, actor=actor
        )

    async def _enforce_censorship_state(
        self,
        *,
        state: CountryCensorshipState,
        prof: CountryProfile,
        topology_id: str | None,
        actor: str,
    ) -> dict[str, Any]:
        topo = await self._load_topology(topology_id)
        dep_state = self.tor_manager.get_active()
        namespaced = bool(
            dep_state is not None
            and topo is not None
            and dep_state.topology.id == topo.id
            and dep_state.tor_backend == "namespaced"
            and dep_state.ns_plan is not None
        )

        enforced_ns: list[str] = []
        affected_node_ids: list[str] = []
        if topo is not None:
            for node in topo.nodes:
                meta = self._resolve_node_country_meta(node)
                if meta["country_code"] != state.country_code:
                    continue
                affected_node_ids.append(node.id)
                if namespaced and dep_state is not None and dep_state.ns_plan is not None:
                    np = dep_state.ns_plan.nodes.get(node.id)
                    if np is not None:
                        try:
                            if state.mode == "off":
                                await self.labd_client.fw_clear_country_dpi(np.ns_name, state.country_code)
                            else:
                                await self.labd_client.fw_apply_country_dpi(
                                    deployment_id=dep_state.deployment_id,
                                    ns=np.ns_name,
                                    country_code=state.country_code,
                                    mode=state.mode,
                                    bypass_method=state.bypass_method,
                                    webtunnel_port=8443,
                                )
                            enforced_ns.append(np.ns_name)
                        except OnyxError as exc:
                            logger.warning("geo_dpi_labd_error", ns=np.ns_name, error=exc.detail)

        state.enforced_namespaces = enforced_ns
        prov_mode = Mode.REAL if (namespaced and enforced_ns) else Mode.SIMULATED
        payload = {
            "censorship": state.to_dict(),
            "affected_node_ids": affected_node_ids,
            "focus": {"lat": prof.lat, "lon": prof.lon},
            "namespaced_enforced": bool(namespaced and enforced_ns),
            "mode": prov_mode.value,
        }
        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="geo.censorship_updated",
                target=state.country_code,
                outcome="ok",
                details={"mode": state.mode, "bypass": state.bypass_method, "enforced_ns": len(enforced_ns)},
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.censorship_updated",
                payload=payload,
                source="geo.censorship",
                mode=prov_mode,
                severity=EventSeverity.WARNING if state.effective_blocked else EventSeverity.NOTICE,
                topology_id=topo.id if topo else None,
                topology_version=topo.version if topo else None,
                subject=SubjectRef(deployment_id=dep_state.deployment_id if dep_state else None),
            )
        self.bus.fanout(env)
        return {**payload, "as_of_seq": env.seq}

    async def enable_conflux(
        self,
        *,
        topology_id: str | None = None,
        client_node_id: str | None = None,
        exit_node_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Enable Proposal 329 Conflux dual-leg multipath (two disjoint legs sharing one Exit)."""
        topo = await self._load_topology(topology_id)
        if topo is None:
            raise NotFoundError("topology", topology_id or "active")

        clients = [n for n in topo.nodes if n.kind == NodeKind.TOR_CLIENT]
        guards = [n for n in topo.nodes if n.kind == NodeKind.GUARD]
        middles = [n for n in topo.nodes if n.kind == NodeKind.MIDDLE]
        exits = [n for n in topo.nodes if n.kind == NodeKind.EXIT]

        client = next((n for n in clients if n.id == client_node_id), clients[0] if clients else None)
        exit_node = next((n for n in exits if n.id == exit_node_id), exits[0] if exits else None)
        if client is None or exit_node is None:
            raise OnyxError(
                "CONFLUX_TOPOLOGY_INCOMPLETE",
                "Conflux multipath requires at least 1 Tor client and 1 Exit relay in the topology.",
                http_status=422,
            )

        # Pick two disjoint Guard -> Middle legs (fallback cleanly to available relays if small topology)
        relay_pool = [*guards, *middles]
        if len(guards) >= 2 and len(middles) >= 2:
            leg_a = [client.id, guards[0].id, middles[0].id, exit_node.id]
            leg_b = [client.id, guards[1].id, middles[1].id, exit_node.id]
        elif len(relay_pool) >= 2:
            leg_a = [client.id, relay_pool[0].id, exit_node.id]
            leg_b = [client.id, relay_pool[1].id, exit_node.id]
        else:
            raise OnyxError(
                "CONFLUX_NEEDS_DISJOINT_RELAYS",
                "Conflux dual-leg multipath requires at least 2 distinct intermediate relays.",
                http_status=422,
            )

        node_meta = {n.id: self._resolve_node_country_meta(n) for n in topo.nodes}

        def _path_rtt(hops: list[str]) -> float:
            total = 0.0
            for i in range(len(hops) - 1):
                ma = node_meta[hops[i]]
                mb = node_meta[hops[i + 1]]
                phys = compute_link_physics(
                    lat_a=float(ma["lat"]),
                    lon_a=float(ma["lon"]),
                    lat_b=float(mb["lat"]),
                    lon_b=float(mb["lon"]),
                    cables=self.cables,
                    satellites=self.satellites,
                    transport_pref=self._resolve_pair_transport_pref(ma, mb),
                )
                total += phys.rtt_ms
            return max(10.0, total)

        leg_a_rtt = _path_rtt(leg_a)
        leg_b_rtt = _path_rtt(leg_b)

        # Estimate realistic TCP/Tor BDP-constrained throughput per leg + Conflux scheduling gain
        # When live Tor deployment is active, create two real controller-directed circuits!
        dep_state = self.tor_manager.get_active()
        circuit_a_id: str | None = None
        circuit_b_id: str | None = None
        conflux_mode: Literal["real", "simulated"] = "simulated"

        if dep_state is not None and dep_state.topology.id == topo.id:
            try:
                ca = await self.tor_manager.create_directed_circuit(
                    deployment_id=dep_state.deployment_id,
                    controller_node_id=client.id,
                    hop_node_ids=leg_a[1:],
                    actor=actor,
                )
                cb = await self.tor_manager.create_directed_circuit(
                    deployment_id=dep_state.deployment_id,
                    controller_node_id=client.id,
                    hop_node_ids=leg_b[1:],
                    actor=actor,
                )
                circuit_a_id = str(ca.get("id") or ca.get("circuit_id") or "")
                circuit_b_id = str(cb.get("id") or cb.get("circuit_id") or "")
                conflux_mode = "real"
            except Exception as exc:
                logger.info("conflux_directed_circuit_fallback", error=str(exc))

        # Physics-derived throughput model (Proposal 329 low-RTT scheduler: fast leg + secondary share)
        leg_a_mbps = round(min(45.0, max(2.4, 960.0 / leg_a_rtt)), 2)
        leg_b_mbps = round(min(45.0, max(2.4, 960.0 / leg_b_rtt)), 2)
        fast_leg = max(leg_a_mbps, leg_b_mbps)
        slow_leg = min(leg_a_mbps, leg_b_mbps)
        spread_efficiency = max(
            0.55,
            1.0 - abs(leg_a_rtt - leg_b_rtt) / max(leg_a_rtt + leg_b_rtt, 1.0) * 0.4,
        )
        combined_mbps = round(fast_leg + slow_leg * spread_efficiency, 2)
        baseline_mbps = fast_leg
        gain_pct = (
            round(((combined_mbps - baseline_mbps) / baseline_mbps) * 100.0, 1) if baseline_mbps > 0 else 0.0
        )

        self.conflux = ConfluxSession(
            topology_id=topo.id,
            client_node_id=client.id,
            exit_node_id=exit_node.id,
            leg_a_node_ids=leg_a,
            leg_b_node_ids=leg_b,
            leg_a_rtt_ms=leg_a_rtt,
            leg_b_rtt_ms=leg_b_rtt,
            leg_a_throughput_mbps=leg_a_mbps,
            leg_b_throughput_mbps=leg_b_mbps,
            combined_throughput_mbps=combined_mbps,
            gain_pct=gain_pct,
            circuit_a_id=circuit_a_id,
            circuit_b_id=circuit_b_id,
            mode=conflux_mode,
        )

        # Record Conflux throughput measurements for Performance Laboratory visualization
        now = datetime.now(UTC)
        mono_ns = time.monotonic_ns()
        meas_mode = Mode.REAL if conflux_mode == "real" else Mode.SIMULATED
        meas_writer = REAL_INFRA_WRITER if conflux_mode == "real" else SIMULATION_MODEL_WRITER
        async with self.db.write_session() as session:
            for metric_name, val in (
                ("conflux_leg_a_mbps", leg_a_mbps),
                ("conflux_leg_b_mbps", leg_b_mbps),
                ("conflux_combined_mbps", combined_mbps),
                ("conflux_gain_pct", gain_pct),
            ):
                await MeasurementRepository.record(
                    session,
                    writer=meas_writer,
                    run_id=None,
                    deployment_id=dep_state.deployment_id if dep_state else None,
                    phase="conflux",
                    metric=metric_name,
                    value=val,
                    unit="pct" if metric_name.endswith("_pct") else "Mbps",
                    ts=now,
                    mono_ns=mono_ns,
                    subject={
                        "node_id": client.id,
                        "deployment_id": dep_state.deployment_id if dep_state else None,
                    },
                    mode=meas_mode,
                    conditions_emulated=True,
                    source="geo.conflux",
                    method="proposal_329_dual_leg_bdp",
                )
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.conflux_updated",
                payload=self.conflux.to_dict(),
                source="geo.conflux",
                mode=meas_mode,
                severity=EventSeverity.NOTICE,
                topology_id=topo.id,
                topology_version=topo.version,
                subject=SubjectRef(
                    node_id=client.id, deployment_id=dep_state.deployment_id if dep_state else None
                ),
            )
        self.bus.fanout(env)
        return {**self.conflux.to_dict(), "as_of_seq": env.seq}

    async def disable_conflux(self, *, actor: str = "operator") -> dict[str, Any]:
        prev = self.conflux
        self.conflux = None
        async with self.db.write_session() as session:
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.conflux_updated",
                payload={"enabled": False, "previous_topology_id": prev.topology_id if prev else None},
                source="geo.conflux",
                mode=Mode.SIMULATED,
                severity=EventSeverity.INFO,
                topology_id=prev.topology_id if prev else None,
            )
        self.bus.fanout(env)
        return {"enabled": False, "as_of_seq": env.seq}

    async def execute_globe_command(
        self,
        *,
        command_id: GlobeCommandId,
        topology_id: str | None = None,
        target_node_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Trigger a unified Phase 9 Attack or Phase 10 Defence from Globe Mode / Network Architect."""
        topo = await self._load_topology(topology_id)
        if topo is None:
            raise NotFoundError("topology", topology_id or "active")

        if command_id not in COMMAND_METADATA:
            raise OnyxError(
                "UNKNOWN_GLOBE_COMMAND",
                f"Unknown globe command '{command_id}'. Supported: {', '.join(sorted(COMMAND_METADATA))}.",
                http_status=422,
            )
        category, label, scenario_ref = COMMAND_METADATA[command_id]
        dep_state = self.tor_manager.get_active()
        has_live_dep = bool(dep_state is not None and dep_state.topology.id == topo.id)

        # Resolve target nodes sensibly based on command semantics
        clients = [n for n in topo.nodes if n.kind == NodeKind.TOR_CLIENT]
        guards = [n for n in topo.nodes if n.kind == NodeKind.GUARD]
        middles = [n for n in topo.nodes if n.kind == NodeKind.MIDDLE]
        exits = [n for n in topo.nodes if n.kind == NodeKind.EXIT]
        explicit_node = next((n for n in topo.nodes if n.id == target_node_id), None)

        targets: list[NodeModel] = []
        if command_id == "timing_correlation":
            g = (
                explicit_node
                if (explicit_node and explicit_node.kind == NodeKind.GUARD)
                else (guards[0] if guards else None)
            )
            e = exits[0] if exits else None
            targets = [n for n in (g, e) if n is not None]
        elif command_id in (
            "website_fingerprinting",
            "s25_cover_traffic",
            "s26_traffic_shaping",
            "tor_padding",
        ):
            c = (
                explicit_node
                if (explicit_node and explicit_node.kind == NodeKind.TOR_CLIENT)
                else (clients[0] if clients else None)
            )
            g = guards[0] if guards else None
            targets = [n for n in (c, g) if n is not None]
        elif command_id == "guard_sybil_eclipse":
            g = explicit_node or (guards[0] if guards else None)
            targets = [g] if g else []
        else:
            # relay_dos, s24_node_isolation
            r = explicit_node or (
                middles[0] if middles else (guards[0] if guards else (exits[0] if exits else None))
            )
            targets = [r] if r else []

        if not targets and topo.nodes:
            targets = [topo.nodes[0]]

        primary = targets[0]
        primary_meta = self._resolve_node_country_meta(primary)
        focus_lat = float(primary_meta["lat"])
        focus_lon = float(primary_meta["lon"])

        backend_record_id: str | None = None
        exec_mode: Literal["real", "simulated"] = "simulated"
        summary = f"{label} ({scenario_ref}) visual overlay active on {', '.join(n.name for n in targets)}."

        # Attempt real Phase 9 / Phase 10 backend execution whenever a live deployment is running
        if has_live_dep and dep_state is not None:
            try:
                if command_id == "timing_correlation" and len(targets) >= 2:
                    res = await self.attack_service.start_attack(
                        scenario_id="S16",
                        deployment_id=dep_state.deployment_id,
                        target_node_ids=[n.id for n in targets],
                        config={"role": "guard_exit", "start_captures": False},
                        actor=actor,
                    )
                    backend_record_id = str(res.get("id") or "")
                    exec_mode = "real"
                    names_str = ", ".join(n.name for n in targets)
                    summary = f"Live S16 Guard+Exit correlation vantage activated on {names_str}."
                elif command_id == "guard_sybil_eclipse" and targets:
                    res = await self.attack_service.start_attack(
                        scenario_id="S13",
                        deployment_id=dep_state.deployment_id,
                        target_node_ids=[targets[0].id],
                        config={"role": "guard", "start_captures": False},
                        actor=actor,
                    )
                    backend_record_id = str(res.get("id") or "")
                    exec_mode = "real"
                    summary = f"Live S13 Malicious Guard / Sybil vantage activated on {targets[0].name}."
                elif command_id == "relay_dos" and targets and dep_state.tor_backend == "namespaced":
                    res = await self.attack_service.start_attack(
                        scenario_id="S22",
                        deployment_id=dep_state.deployment_id,
                        target_node_ids=[targets[0].id],
                        config={"drop_probability": 0.35, "direction": "both", "run_evaluation": False},
                        actor=actor,
                    )
                    backend_record_id = str(res.get("id") or "")
                    exec_mode = "real"
                    summary = f"Live S22 kernel selective packet dropping (35%) active on {targets[0].name}."
                elif command_id == "s24_node_isolation" and targets:
                    iso_method = "network" if dep_state.tor_backend == "namespaced" else "process"
                    res = await self.defence_service.activate_defence(
                        kind="node_isolation",
                        deployment_id=dep_state.deployment_id,
                        target_node_ids=[targets[0].id],
                        config={"method": iso_method},
                        actor=actor,
                    )
                    backend_record_id = str(res.get("id") or "")
                    exec_mode = "real"
                    summary = f"Live S24 {iso_method} isolation shield active on {targets[0].name}."
                elif command_id == "tor_padding" and targets:
                    res = await self.defence_service.activate_defence(
                        kind="tor_padding",
                        deployment_id=dep_state.deployment_id,
                        target_node_ids=[targets[0].id],
                        config={
                            "connection_padding": "1",
                            "reduced_connection_padding": 0,
                            "circuit_padding": 1,
                        },
                        actor=actor,
                    )
                    backend_record_id = str(res.get("id") or "")
                    exec_mode = "real"
                    summary = (
                        f"Live Tor native ConnectionPadding & CircuitPadding active on {targets[0].name}."
                    )
                elif (
                    command_id == "s26_traffic_shaping" and targets and dep_state.tor_backend == "namespaced"
                ):
                    res = await self.defence_service.activate_defence(
                        kind="traffic_shaping",
                        deployment_id=dep_state.deployment_id,
                        target_node_ids=[targets[0].id],
                        config={"rate_kbit": 2048, "delay_ms": 20.0, "jitter_ms": 6.0},
                        actor=actor,
                    )
                    backend_record_id = str(res.get("id") or "")
                    exec_mode = "real"
                    summary = (
                        f"Live S26 kernel shaping (2048 kbit/s, 20ms±6ms) active on {targets[0].name}."
                    )
            except Exception as exc:
                logger.info("geo_command_live_fallback", command_id=command_id, error=str(exc))

        cmd = ActiveGlobeCommand(
            command_id=command_id,
            category=category,
            label=label,
            scenario_ref=scenario_ref,
            target_node_ids=[n.id for n in targets],
            focus_lat=focus_lat,
            focus_lon=focus_lon,
            mode=exec_mode,
            backend_record_id=backend_record_id,
            summary=summary,
        )
        self.active_commands[command_id] = cmd

        event_mode = Mode.REAL if exec_mode == "real" else Mode.SIMULATED
        async with self.db.write_session() as session:
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.command_visual",
                payload={"action": "activated", "command": cmd.to_dict()},
                source=f"geo.command:{command_id}",
                mode=event_mode,
                severity=EventSeverity.WARNING if category == "attack" else EventSeverity.NOTICE,
                topology_id=topo.id,
                topology_version=topo.version,
                subject=SubjectRef(
                    node_id=primary.id,
                    deployment_id=dep_state.deployment_id if dep_state else None,
                ),
            )
        self.bus.fanout(env)
        return {
            "command": cmd.to_dict(),
            "active_commands": [c.to_dict() for c in self.active_commands.values()],
            "as_of_seq": env.seq,
        }

    async def clear_globe_command(
        self,
        *,
        command_id: GlobeCommandId | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Deactivate one or all active Globe Command Dock attack/defence overlays (and live records)."""
        to_clear = [command_id] if command_id is not None else list(self.active_commands.keys())
        cleared: list[str] = []
        for cid in to_clear:
            cmd = self.active_commands.pop(cid, None)
            if cmd is None:
                continue
            cleared.append(cid)
            if cmd.backend_record_id:
                try:
                    if cmd.category == "attack":
                        await self.attack_service.stop_attack(cmd.backend_record_id, actor=actor)
                    else:
                        await self.defence_service.deactivate_defence(cmd.backend_record_id, actor=actor)
                except Exception:  # noqa: S110
                    pass

        async with self.db.write_session() as session:
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.command_visual",
                payload={"action": "cleared", "cleared_commands": cleared},
                source="geo.command",
                mode=Mode.SIMULATED,
                severity=EventSeverity.INFO,
            )
        self.bus.fanout(env)
        return {
            "cleared": cleared,
            "active_commands": [c.to_dict() for c in self.active_commands.values()],
            "as_of_seq": env.seq,
        }

    async def trigger_bgp_hijack(
        self,
        *,
        rogue_country_code: str | None = None,
        rogue_as: str | None = None,
        target_role: BgpTargetRole = "guard",
        target_node_id: str | None = None,
        asymmetric_raptor: bool | None = None,
        topology_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Trigger a BGP more-specific prefix hijack (and optional asymmetric RAPTOR path) via labd."""
        topo = await self._load_topology(topology_id)
        if topo is None:
            raise NotFoundError("topology", topology_id or "active")

        dep_state = self.tor_manager.get_active()
        namespaced = bool(
            dep_state is not None
            and dep_state.topology.id == topo.id
            and dep_state.tor_backend == "namespaced"
            and dep_state.ns_plan is not None
        )
        node_meta = {n.id: self._resolve_node_country_meta(n) for n in topo.nodes}
        rogue_prof = resolve_rogue_as_profile(
            rogue_country_code=rogue_country_code,
            rogue_as=rogue_as,
        )

        # Pick target relay (Guard or Exit)
        target_kind = NodeKind.GUARD if target_role == "guard" else NodeKind.EXIT
        role_nodes = [n for n in topo.nodes if n.kind == target_kind]
        target_node = next((n for n in topo.nodes if n.id == target_node_id), None)
        if target_node is None:
            target_node = role_nodes[0] if role_nodes else (topo.nodes[0] if topo.nodes else None)
        if target_node is None:
            raise OnyxError(
                "BGP_TARGET_MISSING",
                "Topology has no target Guard or Exit relay for BGP prefix hijacking.",
                http_status=422,
            )

        clients = [n for n in topo.nodes if n.kind == NodeKind.TOR_CLIENT]
        middles = [n for n in topo.nodes if n.kind == NodeKind.MIDDLE]
        exits = [n for n in topo.nodes if n.kind == NodeKind.EXIT]
        guards = [n for n in topo.nodes if n.kind == NodeKind.GUARD]

        target_meta = node_meta[target_node.id]
        source_node = (
            clients[0]
            if (target_role == "guard" and clients)
            else (middles[0] if middles else (guards[0] if guards else target_node))
        )
        source_meta = node_meta[source_node.id]

        target_ip: str | None = None
        if namespaced and dep_state is not None and dep_state.ns_plan is not None:
            np_t = dep_state.ns_plan.nodes.get(target_node.id)
            if np_t is not None:
                target_ip = np_t.ipv4_address

        lab_cidr = topo.lab_cidr or self.settings.lab_cidr
        legit_prefix, announced_prefix = derive_lab_prefixes(lab_cidr=lab_cidr, target_ip=target_ip)
        effective_raptor = (
            self.bgp_hijack.asymmetric_raptor if asymmetric_raptor is None else bool(asymmetric_raptor)
        )

        self._refresh_rpki_tables(topo, node_meta, dep_state)

        # Check RPKI / Route Origin Validation (ROV) BEFORE applying hijack!
        roa_list = build_roa_table(
            node_meta=node_meta,
            lab_cidr=lab_cidr,
            rpki_enabled=self.rpki_defense.rpki_rov_enabled,
            node_ips={target_node.id: target_ip} if target_ip else None,
        )
        target_roa = next((r for r in roa_list if r.node_id == target_node.id), None)
        if self.rpki_defense.enabled and self.rpki_defense.rpki_rov_enabled and target_roa is not None:
            verdict, rov_reason = evaluate_roa_validation(
                announced_prefix=announced_prefix,
                rogue_as=rogue_prof.as_number,
                roa=target_roa,
            )
            if verdict != "valid":
                now_iso = datetime.now(UTC).isoformat()
                deflection_rec = {
                    "timestamp": now_iso,
                    "rogue_as": rogue_prof.as_number,
                    "rogue_country": rogue_prof.code,
                    "rogue_org": rogue_prof.as_org,
                    "announced_prefix": announced_prefix,
                    "target_node_id": target_node.id,
                    "target_node_name": target_node.name,
                    "expected_origin_as": target_roa.origin_as,
                    "max_length": target_roa.max_length,
                    "verdict": verdict,
                    "reason": rov_reason,
                }
                self.rpki_defense.deflected_announcements.append(deflection_rec)
                self.rpki_defense.updated_at = now_iso
                self.bgp_hijack = BgpHijackState(
                    active=False,
                    status="deflected",
                    hijack_id=self.bgp_hijack.hijack_id,
                    topology_id=topo.id,
                    rogue_as=rogue_prof.as_number,
                    rogue_org=rogue_prof.as_org,
                    rogue_country=rogue_prof.code,
                    rogue_country_name=rogue_prof.name,
                    rogue_lat=rogue_prof.lat,
                    rogue_lon=rogue_prof.lon,
                    target_role=target_role,
                    target_node_id=target_node.id,
                    target_node_name=target_node.name,
                    target_as=str(target_meta["as_number"]),
                    target_country=str(target_meta["country_code"]),
                    legitimate_prefix=legit_prefix,
                    announced_prefix=announced_prefix,
                    asymmetric_raptor=effective_raptor,
                    detour_added_rtt_ms=0.0,
                    affected_link_ids=[],
                    diverted_path_node_ids=[],
                    asymmetric_return_node_ids=[],
                    correlation_risk_alert=None,
                    enforced_namespaces=[],
                    mode="real" if namespaced else "simulated",
                    rov_verdict=verdict,
                    rov_reason=rov_reason,
                    updated_at=now_iso,
                )
                self._refresh_rpki_tables(topo, node_meta, dep_state)
                payload = {
                    "bgp_hijack": self.bgp_hijack.to_dict(),
                    "rpki_defense": self.rpki_defense.to_dict(),
                    "deflected": True,
                    "focus": {"lat": float(target_meta["lat"]), "lon": float(target_meta["lon"])},
                }
                async with self.db.write_session() as session:
                    await AuditRepository.record(
                        session,
                        actor=actor,
                        action="geo.bgp_hijack_deflected",
                        target=target_node.id,
                        outcome="deflected",
                        details=deflection_rec,
                    )
                    env = await self.bus.stage_in_tx(
                        session,
                        event_type="geo.bgp_hijack_deflected",
                        payload=payload,
                        source="geo.rpki_rov",
                        mode=Mode.REAL if namespaced else Mode.SIMULATED,
                        severity=EventSeverity.NOTICE,
                        topology_id=topo.id,
                        topology_version=topo.version,
                        subject=SubjectRef(
                            node_id=target_node.id,
                            deployment_id=dep_state.deployment_id if dep_state else None,
                        ),
                    )
                self.bus.fanout(env)
                return {**payload, "as_of_seq": env.seq}

        # Apply real kernel labd routing rules when namespaced deployment is active
        enforced_ns: list[str] = []
        detour_rtt = compute_detour_added_rtt_ms(
            src_lat=float(source_meta["lat"]),
            src_lon=float(source_meta["lon"]),
            dst_lat=float(target_meta["lat"]),
            dst_lon=float(target_meta["lon"]),
            rogue_lat=rogue_prof.lat,
            rogue_lon=rogue_prof.lon,
        )
        hijack_id = f"bgp-{rogue_prof.code.lower()}-{target_role}"

        if namespaced and dep_state is not None and dep_state.ns_plan is not None:
            candidate_ids = [source_node.id, target_node.id]
            for cid in dict.fromkeys(candidate_ids):
                np = dep_state.ns_plan.nodes.get(cid)
                if np is None:
                    continue
                try:
                    await self.labd_client.route_apply_bgp_hijack(
                        deployment_id=dep_state.deployment_id,
                        ns=np.ns_name,
                        hijack_id=hijack_id,
                        announced_prefix=announced_prefix,
                        rogue_as=rogue_prof.as_number,
                        asymmetric_raptor=effective_raptor,
                        detour_delay_ms=detour_rtt,
                    )
                    enforced_ns.append(np.ns_name)
                except OnyxError as exc:
                    logger.warning("geo_bgp_labd_error", ns=np.ns_name, error=exc.detail)

        # Identify affected topology links & active circuit hop sequence
        affected_links = [
            lk.id
            for lk in topo.links
            if lk.kind != "logical" and (lk.a == target_node.id or lk.b == target_node.id)
        ]
        diverted_path: list[str] = []
        if clients:
            diverted_path.append(clients[0].id)
        if target_role == "guard":
            diverted_path.append(target_node.id)
            if middles:
                diverted_path.append(middles[0].id)
            if exits:
                diverted_path.append(exits[0].id)
        else:
            if guards:
                diverted_path.append(guards[0].id)
            if middles:
                diverted_path.append(middles[0].id)
            diverted_path.append(target_node.id)
        diverted_path = list(dict.fromkeys(diverted_path))

        asymmetric_return = list(reversed(diverted_path)) if effective_raptor else []
        alert = {
            "severity": "critical",
            "title": (
                "RAPTOR Asymmetric BGP End-to-End Correlation Risk"
                if effective_raptor
                else "BGP Prefix Hijack — End-to-End Correlation Risk"
            ),
            "detail": (
                f"Rogue {rogue_prof.as_number} ({rogue_prof.as_org}, {rogue_prof.name}) announced "
                f"more-specific {announced_prefix} diverting {target_node.name} ({target_role.upper()}) "
                + (
                    "and asymmetric TCP ACK return paths through its jurisdiction."
                    if effective_raptor
                    else "traffic through its AS jurisdiction."
                )
            ),
            "rogue_as": rogue_prof.as_number,
            "rogue_country": rogue_prof.code,
            "target_node_id": target_node.id,
            "target_node_name": target_node.name,
            "asymmetric_raptor": effective_raptor,
            "observed_directions": ["forward", "reverse_tcp_ack"] if effective_raptor else ["forward"],
            "detour_added_rtt_ms": detour_rtt,
        }

        prov_mode: Literal["real", "simulated"] = "real" if (namespaced and enforced_ns) else "simulated"
        now_iso = datetime.now(UTC).isoformat()
        self.bgp_hijack = BgpHijackState(
            active=True,
            status="hijacked",
            hijack_id=hijack_id,
            topology_id=topo.id,
            rogue_as=rogue_prof.as_number,
            rogue_org=rogue_prof.as_org,
            rogue_country=rogue_prof.code,
            rogue_country_name=rogue_prof.name,
            rogue_lat=rogue_prof.lat,
            rogue_lon=rogue_prof.lon,
            target_role=target_role,
            target_node_id=target_node.id,
            target_node_name=target_node.name,
            target_as=str(target_meta["as_number"]),
            target_country=str(target_meta["country_code"]),
            legitimate_prefix=legit_prefix,
            announced_prefix=announced_prefix,
            asymmetric_raptor=effective_raptor,
            detour_added_rtt_ms=detour_rtt,
            affected_link_ids=affected_links,
            diverted_path_node_ids=diverted_path,
            asymmetric_return_node_ids=asymmetric_return,
            correlation_risk_alert=alert,
            enforced_namespaces=enforced_ns,
            mode=prov_mode,
            rov_verdict=None,
            rov_reason=None,
            updated_at=now_iso,
        )
        self.rpki_defense.evacuated_circuit = None
        self._refresh_rpki_tables(topo, node_meta, dep_state)

        payload = {
            "bgp_hijack": self.bgp_hijack.to_dict(),
            "rpki_defense": self.rpki_defense.to_dict(),
            "correlation_risk_alert": alert,
            "deflected": False,
            "namespaced_enforced": bool(namespaced and enforced_ns),
            "focus": {"lat": rogue_prof.lat, "lon": rogue_prof.lon},
            "mode": prov_mode,
        }
        ev_mode = Mode.REAL if prov_mode == "real" else Mode.SIMULATED
        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="geo.bgp_hijack_triggered",
                target=target_node.id,
                outcome="ok",
                details={
                    "rogue_as": rogue_prof.as_number,
                    "rogue_country": rogue_prof.code,
                    "announced_prefix": announced_prefix,
                    "asymmetric_raptor": effective_raptor,
                    "enforced_ns": len(enforced_ns),
                },
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.bgp_hijack_updated",
                payload=payload,
                source="geo.bgp_hijack",
                mode=ev_mode,
                severity=EventSeverity.WARNING,
                topology_id=topo.id,
                topology_version=topo.version,
                subject=SubjectRef(
                    node_id=target_node.id,
                    deployment_id=dep_state.deployment_id if dep_state else None,
                ),
            )
            env_alert = await self.bus.stage_in_tx(
                session,
                event_type="geo.correlation_risk_alert",
                payload=alert,
                source="geo.bgp_raptor",
                mode=Mode.INFERRED,
                severity=EventSeverity.CRITICAL,
                topology_id=topo.id,
                topology_version=topo.version,
                subject=SubjectRef(
                    node_id=target_node.id,
                    deployment_id=dep_state.deployment_id if dep_state else None,
                ),
            )
        self.bus.fanout(env)
        self.bus.fanout(env_alert)
        return {**payload, "as_of_seq": env_alert.seq}

    async def set_asymmetric_raptor(
        self,
        *,
        enabled: bool,
        topology_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Toggle Asymmetric AS Path (RAPTOR) TCP ACK return-path interception."""
        self.bgp_hijack.asymmetric_raptor = bool(enabled)
        self.bgp_hijack.updated_at = datetime.now(UTC).isoformat()
        if self.bgp_hijack.active:
            return await self.trigger_bgp_hijack(
                rogue_country_code=self.bgp_hijack.rogue_country,
                rogue_as=self.bgp_hijack.rogue_as,
                target_role=self.bgp_hijack.target_role,
                target_node_id=self.bgp_hijack.target_node_id,
                asymmetric_raptor=bool(enabled),
                topology_id=topology_id or self.bgp_hijack.topology_id,
                actor=actor,
            )
        topo = await self._load_topology(topology_id)
        async with self.db.write_session() as session:
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.bgp_hijack_updated",
                payload={"bgp_hijack": self.bgp_hijack.to_dict()},
                source="geo.bgp_raptor",
                mode=Mode.SIMULATED,
                severity=EventSeverity.INFO,
                topology_id=topo.id if topo else None,
                topology_version=topo.version if topo else None,
            )
        self.bus.fanout(env)
        return {"bgp_hijack": self.bgp_hijack.to_dict(), "as_of_seq": env.seq}

    async def clear_bgp_hijack(
        self,
        *,
        topology_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Withdraw active BGP prefix hijack and remove labd routing rules."""
        dep_state = self.tor_manager.get_active()
        for ns in list(self.bgp_hijack.enforced_namespaces):
            try:
                await self.labd_client.route_clear_bgp_hijack(ns, self.bgp_hijack.hijack_id)
            except OnyxError as exc:
                logger.warning("geo_bgp_clear_labd_error", ns=ns, error=exc.detail)

        prev_raptor = self.bgp_hijack.asymmetric_raptor
        prev_rogue_cc = self.bgp_hijack.rogue_country
        prev_rogue_as = self.bgp_hijack.rogue_as
        prev_rogue_org = self.bgp_hijack.rogue_org
        prev_rogue_name = self.bgp_hijack.rogue_country_name
        prev_lat = self.bgp_hijack.rogue_lat
        prev_lon = self.bgp_hijack.rogue_lon

        self.bgp_hijack = BgpHijackState(
            active=False,
            status="idle",
            rogue_as=prev_rogue_as,
            rogue_org=prev_rogue_org,
            rogue_country=prev_rogue_cc,
            rogue_country_name=prev_rogue_name,
            rogue_lat=prev_lat,
            rogue_lon=prev_lon,
            asymmetric_raptor=prev_raptor,
        )
        topo = await self._load_topology(topology_id)
        if topo is not None:
            node_meta = {n.id: self._resolve_node_country_meta(n) for n in topo.nodes}
            self._refresh_rpki_tables(topo, node_meta, dep_state)

        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="geo.bgp_hijack_cleared",
                target=self.bgp_hijack.hijack_id,
                outcome="ok",
                details={"rogue_as": prev_rogue_as},
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.bgp_hijack_updated",
                payload={"bgp_hijack": self.bgp_hijack.to_dict()},
                source="geo.bgp_hijack",
                mode=Mode.SIMULATED,
                severity=EventSeverity.INFO,
                topology_id=topo.id if topo else None,
                topology_version=topo.version if topo else None,
            )
        self.bus.fanout(env)
        return {
            "bgp_hijack": self.bgp_hijack.to_dict(),
            "rpki_defense": self.rpki_defense.to_dict(),
            "as_of_seq": env.seq,
        }

    async def set_rpki_counter_raptor(
        self,
        *,
        enabled: bool,
        topology_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Toggle RPKI / ROV + Counter-RAPTOR guard defense and execute automated circuit evacuation."""
        topo = await self._load_topology(topology_id)
        dep_state = self.tor_manager.get_active()
        now_iso = datetime.now(UTC).isoformat()

        self.rpki_defense.enabled = bool(enabled)
        self.rpki_defense.rpki_rov_enabled = bool(enabled)
        self.rpki_defense.counter_raptor_enabled = bool(enabled)
        self.rpki_defense.updated_at = now_iso

        evacuated_info: dict[str, Any] | None = None
        focus: dict[str, float] | None = None

        if topo is not None:
            node_meta = {n.id: self._resolve_node_country_meta(n) for n in topo.nodes}
            was_hijacked = self.bgp_hijack.active
            targeted_guard_id = (
                self.bgp_hijack.target_node_id
                if was_hijacked and self.bgp_hijack.target_role == "guard"
                else None
            )

            # Compute Counter-RAPTOR Guard weights first so evacuation selects an alternate Guard
            self._refresh_rpki_tables(topo, node_meta, dep_state)
            guard_weights = list(self.rpki_defense.guard_weights)

            if enabled and was_hijacked:
                t0 = time.monotonic()
                # 1. Clear kernel labd hijack rules immediately
                for ns in list(self.bgp_hijack.enforced_namespaces):
                    try:
                        await self.labd_client.route_clear_bgp_hijack(ns, self.bgp_hijack.hijack_id)
                    except OnyxError as exc:
                        logger.warning("geo_rpki_clear_labd_error", ns=ns, error=exc.detail)

                # 2. Record ROA rejection of the hijacking announcement
                rov_reason = (
                    f"RPKI ROV REJECTED active hijack {self.bgp_hijack.announced_prefix} from "
                    f"{self.bgp_hijack.rogue_as}; Counter-RAPTOR evacuated ONYX circuits."
                )
                self.rpki_defense.deflected_announcements.append(
                    {
                        "timestamp": now_iso,
                        "rogue_as": self.bgp_hijack.rogue_as,
                        "rogue_country": self.bgp_hijack.rogue_country,
                        "rogue_org": self.bgp_hijack.rogue_org,
                        "announced_prefix": self.bgp_hijack.announced_prefix,
                        "target_node_id": self.bgp_hijack.target_node_id,
                        "target_node_name": self.bgp_hijack.target_node_name,
                        "expected_origin_as": self.bgp_hijack.target_as or "AS64512",
                        "max_length": 24,
                        "verdict": "invalid_origin_and_length",
                        "reason": rov_reason,
                    }
                )

                # 3. Select highest Counter-RAPTOR resilience Guard relay for automated circuit evacuation
                clients = [n for n in topo.nodes if n.kind == NodeKind.TOR_CLIENT]
                middles = [n for n in topo.nodes if n.kind == NodeKind.MIDDLE]
                exits = [n for n in topo.nodes if n.kind == NodeKind.EXIT]

                best_guard_row = (
                    next((g for g in guard_weights if g["node_id"] != targeted_guard_id), guard_weights[0])
                    if guard_weights
                    else None
                )
                evac_path: list[str] = []
                if clients:
                    evac_path.append(clients[0].id)
                if best_guard_row is not None:
                    evac_path.append(str(best_guard_row["node_id"]))
                if middles:
                    evac_path.append(middles[0].id)
                if exits:
                    evac_path.append(exits[0].id)
                evac_path = list(dict.fromkeys(evac_path))

                evac_circuit_id: str | None = None
                evac_mode: Literal["real", "simulated"] = "simulated"
                if (
                    dep_state is not None
                    and dep_state.topology.id == topo.id
                    and clients
                    and len(evac_path) >= 2
                ):
                    try:
                        created_circ = await self.tor_manager.create_directed_circuit(
                            deployment_id=dep_state.deployment_id,
                            controller_node_id=clients[0].id,
                            hop_node_ids=evac_path[1:],
                            actor=actor,
                        )
                        evac_circuit_id = str(created_circ.get("id") or created_circ.get("circuit_id") or "")
                        evac_mode = "real"
                    except Exception as exc:
                        logger.info("rpki_evacuation_circuit_fallback", error=str(exc))

                elapsed_ms = round((time.monotonic() - t0) * 1000.0, 2)
                if best_guard_row is not None:
                    g_meta = node_meta.get(str(best_guard_row["node_id"]))
                    if g_meta:
                        focus = {"lat": float(g_meta["lat"]), "lon": float(g_meta["lon"])}
                    evacuated_info = {
                        "previous_guard_id": targeted_guard_id,
                        "previous_guard_name": self.bgp_hijack.target_node_name,
                        "new_guard_id": best_guard_row["node_id"],
                        "new_guard_name": best_guard_row["node_name"],
                        "new_guard_as": best_guard_row["as_number"],
                        "new_guard_country": best_guard_row["country_code"],
                        "new_guard_resilience_score": best_guard_row["resilience_score"],
                        "evacuated_path_node_ids": evac_path,
                        "circuit_id": evac_circuit_id,
                        "evacuation_time_ms": elapsed_ms,
                        "mode": evac_mode,
                        "evacuated_at": now_iso,
                    }

                self.rpki_defense.evacuated_circuit = evacuated_info
                self.bgp_hijack.active = False
                self.bgp_hijack.status = "evacuated"
                self.bgp_hijack.enforced_namespaces = []
                self.bgp_hijack.correlation_risk_alert = None
                self.bgp_hijack.rov_verdict = "invalid_origin_and_length"
                self.bgp_hijack.rov_reason = rov_reason
                self.bgp_hijack.updated_at = now_iso
            elif not enabled:
                self.rpki_defense.evacuated_circuit = None
                if self.bgp_hijack.status in ("deflected", "evacuated"):
                    self.bgp_hijack.status = "idle"
                    self.bgp_hijack.rov_verdict = None
                    self.bgp_hijack.rov_reason = None

            self._refresh_rpki_tables(topo, node_meta, dep_state)

        payload: dict[str, Any] = {
            "rpki_defense": self.rpki_defense.to_dict(),
            "bgp_hijack": self.bgp_hijack.to_dict(),
            "evacuated": evacuated_info is not None,
        }
        if focus is not None:
            payload["focus"] = focus

        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="geo.rpki_defense_updated",
                target="rpki_counter_raptor",
                outcome="ok",
                details={"enabled": bool(enabled), "evacuated": evacuated_info is not None},
            )
            evac_is_real = bool(evacuated_info and evacuated_info.get("mode") == "real")
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.rpki_defense_updated",
                payload=payload,
                source="geo.rpki_counter_raptor",
                mode=Mode.REAL if evac_is_real else Mode.SIMULATED,
                severity=EventSeverity.NOTICE,
                topology_id=topo.id if topo else None,
                topology_version=topo.version if topo else None,
                subject=SubjectRef(deployment_id=dep_state.deployment_id if dep_state else None),
            )
            last_seq = env.seq
            evac_env = None
            if evacuated_info is not None:
                evac_env = await self.bus.stage_in_tx(
                    session,
                    event_type="geo.circuit_evacuated",
                    payload=evacuated_info,
                    source="geo.counter_raptor",
                    mode=Mode.REAL if evacuated_info.get("mode") == "real" else Mode.SIMULATED,
                    severity=EventSeverity.NOTICE,
                    topology_id=topo.id if topo else None,
                    topology_version=topo.version if topo else None,
                    subject=SubjectRef(
                        node_id=str(evacuated_info["new_guard_id"]),
                        deployment_id=dep_state.deployment_id if dep_state else None,
                    ),
                )
                last_seq = evac_env.seq
        self.bus.fanout(env)
        if evac_env is not None:
            self.bus.fanout(evac_env)
        return {**payload, "as_of_seq": last_seq}

    async def reset_all(self, *, actor: str = "operator") -> dict[str, Any]:
        """Reset cables, satellites, transports, censorship, Conflux, BGP/RPKI, and command visuals."""
        await self.clear_globe_command(command_id=None, actor=actor)
        for c in self.cables.values():
            c.status = "operational"
        for s in self.satellites.values():
            s.status = "operational"
        self.node_transport.clear()

        # Clear any enforced country DPI & BGP hijack rules cleanly
        dep_state = self.tor_manager.get_active()
        for cc, st in list(self.censorship.items()):
            if dep_state is not None and dep_state.ns_plan is not None:
                for ns in st.enforced_namespaces:
                    try:
                        await self.labd_client.fw_clear_country_dpi(ns, cc)
                    except OnyxError:
                        pass
        for ns in list(self.bgp_hijack.enforced_namespaces):
            try:
                await self.labd_client.route_clear_bgp_hijack(ns, self.bgp_hijack.hijack_id)
            except OnyxError:
                pass
        self.censorship.clear()
        self.conflux = None
        self.recent_failovers.clear()
        self.bgp_hijack = BgpHijackState()
        self.rpki_defense = RpkiCounterRaptorState()
        # Reset any modified live onion service torrc back to defaults cleanly
        if dep_state is not None and self.onion_pow.tor_reload_sent and self.onion_pow.target_onion_node_id:
            plan = dep_state.plans.get(self.onion_pow.target_onion_node_id)
            ctrl = dep_state.controllers.get(self.onion_pow.target_onion_node_id)
            if plan is not None and plan.torrc_path.exists():
                default_cfg = OnionPowConfig()
                orig_text = plan.torrc_path.read_text(encoding="utf-8")
                reset_text = rewrite_torrc_with_onion_pow(orig_text, default_cfg)
                plan.torrc_path.write_text(reset_text, encoding="utf-8")
                if ctrl is not None and ctrl.connected:
                    try:
                        await ctrl.signal("RELOAD")
                    except Exception as exc:
                        logger.warning("onion_pow_reset_reload_failed", error=str(exc))
        pow_ok, pow_reason = detect_tor_pow_support(self.settings.tor_binary)
        self.onion_pow = OnionPowState(
            pow_supported=pow_ok,
            pow_support_reason=pow_reason,
            torrc_directives=OnionPowConfig().torrc_lines(),
        )
        self.circuit_padding = CircuitPaddingState()
        self._refresh_circuit_padding_state(None, {}, None)
        self.agency_tradecraft = AgencyTradecraftState()
        self.live_world = LiveWorldState(
            enabled=False,
            source="demo",
            cache_path=str(self.settings.resolved_runtime_dir / ONIONOO_CACHE_FILENAME),
            country_weights=build_demo_country_weights(),
            mode="simulated",
        )
        return await self.get_state()

    def _refresh_onion_pow_state(
        self,
        topo: TopologyModel | None,
        node_meta: dict[str, dict[str, Any]],
        dep_state: LiveDeploymentState | None,
    ) -> None:
        """Bind Onion Pow state to the active topology's .onion node, intro points, clients & telemetry."""
        st = self.onion_pow
        if topo is not None:
            st.topology_id = topo.id
            onion_nodes = [n for n in topo.nodes if n.kind == NodeKind.ONION_SERVICE]
            target_node = None
            if st.target_onion_node_id:
                target_node = next((n for n in onion_nodes if n.id == st.target_onion_node_id), None)
            if target_node is None and onion_nodes:
                target_node = onion_nodes[0]

            if target_node is not None:
                meta = node_meta.get(target_node.id, {})
                st.target_onion_node_id = target_node.id
                st.target_onion_node_name = target_node.name
                st.onion_country = str(meta.get("country_code", "CH"))
                st.onion_lat = float(meta.get("lat", 47.3769))
                st.onion_lon = float(meta.get("lon", 8.5417))
                if dep_state is not None:
                    st.onion_address = dep_state.node_onion_address.get(target_node.id)
                else:
                    st.onion_address = None
            else:
                st.target_onion_node_id = None
                st.target_onion_node_name = None
                st.onion_country = None
                st.onion_lat = None
                st.onion_lon = None
                st.onion_address = None

            # Select up to 3 Introduction Point relays (prefer middle relays, then guards/exits)
            intro_candidates = [
                n.id
                for n in topo.nodes
                if n.kind in (NodeKind.MIDDLE, NodeKind.GUARD, NodeKind.EXIT)
                and n.id != st.target_onion_node_id
            ]
            st.intro_point_node_ids = intro_candidates[:3]
            st.legit_client_node_ids = [n.id for n in topo.nodes if n.kind == NodeKind.TOR_CLIENT][:4]
            client_coords = [
                (float(node_meta[cid]["lat"]), float(node_meta[cid]["lon"]))
                for cid in st.legit_client_node_ids
                if cid in node_meta
            ]
            st.baseline_latency_ms = estimate_onion_baseline_latency_ms(
                onion_lat=st.onion_lat,
                onion_lon=st.onion_lon,
                client_coords=client_coords,
            )
            st.flood_sources = build_flood_sources(
                count=st.botnet_sources,
                exclude_country=st.onion_country,
            )
        else:
            st.topology_id = None
            st.intro_point_node_ids = []
            st.legit_client_node_ids = []
            st.flood_sources = build_flood_sources(count=st.botnet_sources)
            st.baseline_latency_ms = 310.0

        cfg = st.config.normalized()
        st.config = cfg
        st.torrc_directives = cfg.torrc_lines()
        series, status = compute_onion_pow_telemetry(
            flood_active=st.flood_active,
            config=cfg,
            flood_rate_rps=st.flood_rate_rps,
            legit_client_rate_rps=st.legit_client_rate_rps,
            baseline_latency_ms=st.baseline_latency_ms,
            num_intro_points=max(1, len(st.intro_point_node_ids) or 3),
        )
        st.status = status
        st.telemetry_series = [pt.to_dict() for pt in series]
        if series:
            last = series[-1]
            st.suggested_effort = last.suggested_effort
            st.equix_solve_ms = last.equix_solve_ms
            st.pqueue_depth = last.pqueue_depth
            st.pqueue_utilization_pct = last.pqueue_utilization_pct
            total_throttled = last.flood_intro_dropped_rps + last.flood_pqueue_throttled_rps
            st.flood_throttled_pct = (
                min(100.0, (total_throttled / max(1e-6, last.flood_offered_rps)) * 100.0)
                if last.flood_offered_rps > 0
                else 0.0
            )
            st.legit_survival_pct = last.legit_survival_pct
            st.legit_survival_latency_ms = last.legit_latency_ms

    async def set_onion_intro_flood(
        self,
        *,
        active: bool,
        flood_rate_rps: int | None = None,
        legit_client_rate_rps: int | None = None,
        botnet_sources: int | None = None,
        target_onion_node_id: str | None = None,
        topology_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Launch or stop a Tor v3 Onion Service Introduction-Point Flood (Phase 16)."""
        topo = await self._load_topology(topology_id)
        dep_state = self.tor_manager.get_active()
        node_meta = {n.id: self._resolve_node_country_meta(n) for n in topo.nodes} if topo else {}

        st = self.onion_pow
        st.flood_active = bool(active)
        if flood_rate_rps is not None:
            st.flood_rate_rps = max(50, min(10_000, int(flood_rate_rps)))
        if legit_client_rate_rps is not None:
            st.legit_client_rate_rps = max(1, min(500, int(legit_client_rate_rps)))
        if botnet_sources is not None:
            st.botnet_sources = max(1, min(10, int(botnet_sources)))
        if target_onion_node_id is not None:
            st.target_onion_node_id = target_onion_node_id
        st.updated_at = datetime.now(UTC).isoformat()

        self._refresh_onion_pow_state(topo, node_meta, dep_state)

        focus = (
            {"lat": st.onion_lat, "lon": st.onion_lon}
            if st.onion_lat is not None and st.onion_lon is not None
            else None
        )
        payload = {
            "onion_pow": st.to_dict(),
            "focus": focus,
            "summary": (
                f"Onion Intro-Point Flood ACTIVE ({st.flood_rate_rps} cells/s, "
                f"{st.botnet_sources} origins -> {st.target_onion_node_name or '.onion'})"
                if st.flood_active
                else f"Onion Intro-Point Flood STOPPED on {st.target_onion_node_name or '.onion'}"
            ),
        }

        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="geo.onion_flood_updated",
                target=st.target_onion_node_id or "onion_service",
                outcome="ok",
                details={
                    "flood_active": st.flood_active,
                    "flood_rate_rps": st.flood_rate_rps,
                    "status": st.status,
                },
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.onion_flood_updated",
                payload=payload,
                source="geo.onion_pow",
                mode=Mode.REAL if st.mode == "real" else Mode.SIMULATED,
                severity=EventSeverity.WARNING if st.flood_active else EventSeverity.NOTICE,
                topology_id=topo.id if topo else None,
                topology_version=topo.version if topo else None,
                subject=SubjectRef(
                    node_id=st.target_onion_node_id,
                    deployment_id=dep_state.deployment_id if dep_state else None,
                ),
            )
        self.bus.fanout(env)
        return {**payload, "as_of_seq": env.seq}

    async def set_onion_pow_defense(
        self,
        *,
        pow_enabled: bool | None = None,
        pow_queue_rate: int | None = None,
        pow_queue_burst: int | None = None,
        intro_dos_enabled: bool | None = None,
        intro_dos_rate_per_sec: int | None = None,
        intro_dos_burst_per_sec: int | None = None,
        target_onion_node_id: str | None = None,
        topology_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Toggle & configure Tor v3 Equi-X PoW and Intro-Point DoS defense controls (Phase 16)."""
        topo = await self._load_topology(topology_id)
        dep_state = self.tor_manager.get_active()
        node_meta = {n.id: self._resolve_node_country_meta(n) for n in topo.nodes} if topo else {}

        st = self.onion_pow
        pow_ok, pow_reason = detect_tor_pow_support(self.settings.tor_binary)
        st.pow_supported = pow_ok
        st.pow_support_reason = pow_reason

        cur = st.config
        next_cfg = OnionPowConfig(
            pow_enabled=cur.pow_enabled if pow_enabled is None else bool(pow_enabled),
            pow_queue_rate=cur.pow_queue_rate if pow_queue_rate is None else int(pow_queue_rate),
            pow_queue_burst=cur.pow_queue_burst if pow_queue_burst is None else int(pow_queue_burst),
            intro_dos_enabled=cur.intro_dos_enabled if intro_dos_enabled is None else bool(intro_dos_enabled),
            intro_dos_rate_per_sec=(
                cur.intro_dos_rate_per_sec if intro_dos_rate_per_sec is None else int(intro_dos_rate_per_sec)
            ),
            intro_dos_burst_per_sec=(
                cur.intro_dos_burst_per_sec
                if intro_dos_burst_per_sec is None
                else int(intro_dos_burst_per_sec)
            ),
        ).normalized()

        st.config = next_cfg
        if target_onion_node_id is not None:
            st.target_onion_node_id = target_onion_node_id

        # Refresh target binding first so we know target_onion_node_id
        self._refresh_onion_pow_state(topo, node_meta, dep_state)

        # Apply to live Tor onion service daemon if deployed, else verify directives via `tor --verify-config`
        applied_real = False
        reload_sent = False
        verify_ok: bool | None = None
        verify_msg: str | None = None

        if dep_state is not None and st.target_onion_node_id:
            plan = dep_state.plans.get(st.target_onion_node_id)
            ctrl = dep_state.controllers.get(st.target_onion_node_id)
            if plan is not None and plan.node.kind == NodeKind.ONION_SERVICE and plan.torrc_path.exists():
                orig_text = plan.torrc_path.read_text(encoding="utf-8")
                updated_text = rewrite_torrc_with_onion_pow(orig_text, next_cfg)
                plan.torrc_path.write_text(updated_text, encoding="utf-8")
                verify_ok, verify_msg = verify_torrc_with_tor(
                    self.settings.tor_binary,
                    plan.torrc_path,
                )
                if not verify_ok:
                    plan.torrc_path.write_text(orig_text, encoding="utf-8")
                    raise OnyxError(
                        "TOR_POW_CONFIG_INVALID",
                        f"Tor rejected HiddenService PoW/IntroDoS torrc configuration: {verify_msg}",
                        http_status=422,
                    )
                if ctrl is not None and ctrl.connected:
                    await ctrl.signal("RELOAD")
                    reload_sent = True
                    applied_real = True
        if verify_ok is None:
            verify_ok, verify_msg = verify_onion_pow_directives_standalone(
                self.settings.tor_binary,
                next_cfg,
            )

        st.tor_verify_config_ok = verify_ok
        st.tor_verify_message = verify_msg
        st.tor_reload_sent = reload_sent
        st.mode = "real" if applied_real else "simulated"
        st.updated_at = datetime.now(UTC).isoformat()

        # Recompute final telemetry & status after config change
        self._refresh_onion_pow_state(topo, node_meta, dep_state)

        focus = (
            {"lat": st.onion_lat, "lon": st.onion_lon}
            if st.onion_lat is not None and st.onion_lon is not None
            else None
        )
        payload = {
            "onion_pow": st.to_dict(),
            "focus": focus,
            "summary": (
                f"Equi-X PoW {'ON' if next_cfg.pow_enabled else 'OFF'} "
                f"(Rate={next_cfg.pow_queue_rate}/s, Burst={next_cfg.pow_queue_burst}) · "
                f"IntroDoS {'ON' if next_cfg.intro_dos_enabled else 'OFF'} "
                f"(Rate={next_cfg.intro_dos_rate_per_sec}/s, Burst={next_cfg.intro_dos_burst_per_sec})"
            ),
        }

        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="geo.onion_pow_updated",
                target=st.target_onion_node_id or "onion_service",
                outcome="ok",
                details={
                    **next_cfg.to_dict(),
                    "tor_verify_config_ok": verify_ok,
                    "tor_reload_sent": reload_sent,
                    "mode": st.mode,
                },
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.onion_pow_updated",
                payload=payload,
                source="geo.onion_pow",
                mode=Mode.REAL if applied_real else Mode.SIMULATED,
                severity=EventSeverity.NOTICE,
                topology_id=topo.id if topo else None,
                topology_version=topo.version if topo else None,
                subject=SubjectRef(
                    node_id=st.target_onion_node_id,
                    deployment_id=dep_state.deployment_id if dep_state else None,
                ),
            )
        self.bus.fanout(env)
        return {**payload, "as_of_seq": env.seq}

    # --- Phase 17: Adaptive Circuit Padding State Machine, Onion-Peel X-Ray & Research Bundle ---

    def _refresh_circuit_padding_state(
        self,
        topo: TopologyModel | None,
        node_meta: dict[str, dict[str, Any]],
        dep_state: LiveDeploymentState | None,
    ) -> None:
        st = self.circuit_padding
        cfg = CircuitPaddingConfig(
            enabled=st.enabled,
            profile=st.profile,
            gap_threshold_ms=st.gap_threshold_ms,
            max_padding_overhead_pct=st.max_padding_overhead_pct,
            target_hs_obfuscation=st.target_hs_obfuscation,
        ).normalized()
        spec = PROFILE_SPECS[cfg.profile]
        st.machine_id = str(spec["machine_id"])
        st.machine_label = str(spec["label"])
        st.profile = cfg.profile
        st.gap_threshold_ms = cfg.gap_threshold_ms
        st.max_padding_overhead_pct = cfg.max_padding_overhead_pct
        st.topology_id = topo.id if topo is not None else st.topology_id
        st.tor_directives = [
            f"CircuitPadding {1 if cfg.enabled else 0}",
            f"ReducedCircuitPadding {0 if cfg.enabled else 1}",
            f"ConnectionPadding {'1' if cfg.enabled else 'auto'}",
        ]

        hops: list[str] = []
        if topo is not None:
            for kind in ("tor_client", "guard_relay", "middle_relay", "onion_service", "exit_relay"):
                found = next((n.id for n in topo.nodes if n.kind.value == kind), None)
                if found and found not in hops:
                    hops.append(found)
                if len(hops) >= 4:
                    break
        st.target_circuit_hops = hops

        (
            transitions,
            final_state,
            counts,
            total_real,
            total_pad,
            overhead_pct,
            hs_masked_pct,
            comparison,
            baseline_gaps,
            defended_gaps,
        ) = simulate_circuit_padding_machine(config=cfg)

        st.status = "active" if cfg.enabled else "idle"
        st.current_state = final_state if cfg.enabled else "IDLE"
        st.negotiated_command = "PADDING_NEGOTIATED" if cfg.enabled else "NONE"
        st.real_cells_sent = total_real
        st.padding_cells_sent = total_pad
        st.padding_overhead_pct = overhead_pct
        st.hs_intro_rend_masked_pct = hs_masked_pct
        st.state_counts = counts
        st.transitions = [t.to_dict() for t in transitions]
        st.classifier_comparison = comparison
        st.baseline_gaps_ms = baseline_gaps
        st.defended_gaps_ms = defended_gaps
        if dep_state is None:
            st.mode = "simulated"
        st.updated_at = datetime.now(UTC).isoformat()

    def _build_circuit_xrays(
        self,
        topo: TopologyModel,
        node_meta: dict[str, dict[str, Any]],
        link_physics: dict[str, dict[str, Any]],
        dep_state: LiveDeploymentState | None,
    ) -> list[dict[str, Any]]:
        topo_nodes_dicts = [{"id": n.id, "name": n.name, "kind": n.kind.value} for n in topo.nodes]
        live_circs: list[dict[str, Any]] = []
        if dep_state is not None and dep_state.topology.id == topo.id:
            for c in dep_state.registry.circuits.values():
                hop_ids = [str(h["node_id"]) for h in c.path if isinstance(h, dict) and h.get("node_id")]
                live_circs.append(
                    {
                        "circuit_id": c.id,
                        "tor_circ_id": c.tor_circ_id,
                        "controller_node_id": c.controller_node_id,
                        "purpose": c.purpose or "GENERAL",
                        "status": c.status,
                        "hop_node_ids": hop_ids,
                    }
                )
        return build_circuit_xrays(
            topology_nodes=topo_nodes_dicts,
            node_meta=node_meta,
            link_physics=link_physics,
            live_circuits=live_circs,
            padding_enabled=self.circuit_padding.enabled,
            bgp_hijack_active=self.bgp_hijack.active,
            bgp_target_node_id=self.bgp_hijack.target_node_id,
        )

    async def set_circuit_padding(
        self,
        *,
        enabled: bool,
        profile: PaddingMachineProfile | None = None,
        gap_threshold_ms: float | None = None,
        max_padding_overhead_pct: float | None = None,
        target_hs_obfuscation: bool | None = None,
        topology_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Toggle/configure Tor Adaptive Circuit Padding State Machine (padding-spec.txt / Interspace)."""
        topo = await self._load_topology(topology_id)
        dep_state = self.tor_manager.get_active()
        node_meta = {n.id: self._resolve_node_country_meta(n) for n in topo.nodes} if topo else {}

        st = self.circuit_padding
        st.enabled = bool(enabled)
        if profile is not None:
            st.profile = profile
        if gap_threshold_ms is not None:
            st.gap_threshold_ms = float(gap_threshold_ms)
        if max_padding_overhead_pct is not None:
            st.max_padding_overhead_pct = float(max_padding_overhead_pct)
        if target_hs_obfuscation is not None:
            st.target_hs_obfuscation = bool(target_hs_obfuscation)

        applied_real = False
        if dep_state is not None:
            for ctrl in dep_state.controllers.values():
                if ctrl.connected:
                    try:
                        await ctrl.set_conf(
                            {
                                "CircuitPadding": "1" if st.enabled else "0",
                                "ReducedCircuitPadding": "0" if st.enabled else "1",
                            }
                        )
                        applied_real = True
                    except Exception as exc:
                        logger.warning("circuit_padding_setconf_failed", error=str(exc))
        st.tor_conf_applied = applied_real
        st.mode = "real" if applied_real else "simulated"

        self._refresh_circuit_padding_state(topo, node_meta, dep_state)

        focus: dict[str, float] | None = None
        if st.target_circuit_hops:
            first_meta = node_meta.get(st.target_circuit_hops[0])
            if first_meta:
                focus = {"lat": float(first_meta["lat"]), "lon": float(first_meta["lon"])}

        payload = {
            "circuit_padding": st.to_dict(),
            "focus": focus,
            "summary": (
                f"Circuit Padding Machine {'ENABLED' if st.enabled else 'DISABLED'} "
                f"({st.machine_id}, state={st.current_state}, overhead={st.padding_overhead_pct:.1f}%)"
            ),
        }

        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="geo.circuit_padding_updated",
                target=st.machine_id,
                outcome="ok",
                details={
                    "enabled": st.enabled,
                    "profile": st.profile,
                    "current_state": st.current_state,
                    "padding_overhead_pct": st.padding_overhead_pct,
                    "mode": st.mode,
                },
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.circuit_padding_updated",
                payload=payload,
                source="geo.circuit_padding",
                mode=Mode.REAL if applied_real else Mode.SIMULATED,
                severity=EventSeverity.NOTICE,
                topology_id=topo.id if topo else None,
                topology_version=topo.version if topo else None,
                subject=SubjectRef(
                    deployment_id=dep_state.deployment_id if dep_state else None,
                ),
            )
        self.bus.fanout(env)
        return {**payload, "as_of_seq": env.seq}

    async def get_circuit_xrays(self, *, topology_id: str | None = None) -> dict[str, Any]:
        """Return live 3-Layer Cryptographic Onion-Peel X-Rays for active circuits."""
        topo = await self._load_topology(topology_id)
        dep_state = self.tor_manager.get_active()
        as_of_seq = await self.bus.latest_seq()
        if topo is None:
            return {"topology_id": None, "circuits": [], "as_of_seq": as_of_seq}
        node_meta = {n.id: self._resolve_node_country_meta(n) for n in topo.nodes}
        link_physics = self._compute_topology_link_physics(topo)
        xrays = self._build_circuit_xrays(topo, node_meta, link_physics, dep_state)
        return {"topology_id": topo.id, "circuits": xrays, "as_of_seq": as_of_seq}

    async def export_research_bundle(
        self,
        *,
        topology_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Package a one-click Wireshark (.pcapng) + Reproducible Jupyter Research Bundle .zip."""
        geo_state = await self.get_state(topology_id=topology_id)
        existing_caps: list[dict[str, Any]] = []
        try:
            from app.database.repositories.captures import CaptureRepository

            async with self.db.read_session() as session:
                records = await CaptureRepository.list_captures(session, limit=50)
                for rec in records:
                    paths = [rec.path] if rec.path else []
                    existing_caps.append(
                        {
                            "capture_id": rec.id,
                            "node_name": rec.node_name or "",
                            "file_paths": paths,
                        }
                    )
        except Exception as exc:
            logger.warning("research_bundle_capture_lookup_skipped", error=str(exc))

        bundle_dir = self.settings.resolved_runtime_dir / "research_bundles"
        bundle = package_research_bundle(
            output_dir=bundle_dir,
            geo_state=geo_state,
            existing_captures=existing_caps,
        )
        self.research_bundles[bundle["bundle_id"]] = bundle

        payload = {
            "bundle": {k: v for k, v in bundle.items() if k != "zip_path"},
            "summary": (
                f"Exported Research Bundle {bundle['filename']} "
                f"({len(bundle['pcapng_files'])} .pcapng namespaces + Wireshark profile + Jupyter notebook)"
            ),
        }

        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="geo.research_bundle_exported",
                target=bundle["bundle_id"],
                outcome="ok",
                details={
                    "filename": bundle["filename"],
                    "sha256": bundle["sha256"],
                    "size_bytes": bundle["size_bytes"],
                    "provenance": bundle["provenance"],
                },
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.research_bundle_exported",
                payload=payload,
                source="geo.research_bundle",
                mode=Mode.REAL if bundle["provenance"] == "real" else Mode.SIMULATED,
                severity=EventSeverity.NOTICE,
                topology_id=geo_state.get("topology_id"),
                subject=SubjectRef(
                    deployment_id=geo_state.get("deployment_id"),
                ),
            )
        self.bus.fanout(env)
        return {**payload, "as_of_seq": env.seq}

    def get_research_bundle_path(self, bundle_id: str) -> tuple[Path, str]:
        """Resolve a previously exported research bundle zip file safely."""
        entry = self.research_bundles.get(bundle_id)
        if entry is not None:
            path = Path(str(entry["zip_path"]))
            if path.is_file():
                return path, str(entry["filename"])
        # Fallback lookup on disk (strict basename match, no path traversal)
        safe_id = "".join(ch for ch in bundle_id if ch.isalnum() or ch in ("-", "_"))
        bundle_dir = self.settings.resolved_runtime_dir / "research_bundles"
        candidate = bundle_dir / f"onyx_research_{safe_id}.zip"
        if safe_id == bundle_id and candidate.is_file():
            return candidate, candidate.name
        raise OnyxError(
            "RESEARCH_BUNDLE_NOT_FOUND",
            f"Research bundle '{bundle_id}' was not found.",
            http_status=404,
        )

    # ------------------------------------------------------------------
    # Phase 18: Explicit Live World Mode (Tor Onionoo Opt-In)
    # ------------------------------------------------------------------

    def get_live_world(self) -> dict[str, Any]:
        """Return current Live World (Tor Onionoo) snapshot state without triggering network I/O."""
        return self.live_world.to_dict()

    async def set_live_world(
        self,
        *,
        enabled: bool,
        force_refresh: bool = False,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Explicitly switch Live World Mode ON (Tor Onionoo) or OFF (Default Demo Topology)."""
        cache_path = self.settings.resolved_runtime_dir / ONIONOO_CACHE_FILENAME
        now_iso = datetime.now(UTC).isoformat()

        if not enabled:
            self.live_world = LiveWorldState(
                enabled=False,
                source="demo",
                fetched_at=None,
                cache_path=str(cache_path),
                total_relays=0,
                total_bridges=0,
                sampled_details_count=0,
                country_weights=build_demo_country_weights(),
                asn_shares=[],
                last_error=None,
                mode="simulated",
                updated_at=now_iso,
            )
        else:
            snapshot, source, err_msg = await fetch_live_onionoo_snapshot(
                cache_path,
                force_refresh=force_refresh,
            )
            if snapshot is not None:
                self.live_world = LiveWorldState(
                    enabled=True,
                    source=source,
                    fetched_at=str(snapshot.get("fetched_at") or now_iso),
                    cache_path=str(cache_path),
                    total_relays=int(snapshot.get("total_relays") or 0),
                    total_bridges=int(snapshot.get("total_bridges") or 0),
                    sampled_details_count=int(snapshot.get("sampled_details_count") or 0),
                    country_weights=dict(snapshot.get("country_weights") or {}),
                    asn_shares=list(snapshot.get("asn_shares") or []),
                    last_error=err_msg,
                    mode="real" if source in ("onionoo_live", "onionoo_cached") else "simulated",
                    updated_at=now_iso,
                )
            else:
                self.live_world = LiveWorldState(
                    enabled=True,
                    source="onionoo_unavailable",
                    fetched_at=None,
                    cache_path=str(cache_path),
                    total_relays=0,
                    total_bridges=0,
                    sampled_details_count=0,
                    country_weights=build_demo_country_weights(),
                    asn_shares=[],
                    last_error=err_msg,
                    mode="simulated",
                    updated_at=now_iso,
                )

        payload = {
            "live_world": self.live_world.to_dict(),
            "summary": (
                f"Live World Mode ON ({self.live_world.source}): "
                f"{self.live_world.total_relays} Tor relays across "
                f"{len(self.live_world.country_weights)} countries."
                if self.live_world.enabled
                else "Live World Mode OFF — restored deterministic default demo topology."
            ),
        }
        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="geo.live_world_updated",
                target="live_world",
                outcome="ok",
                details={
                    "enabled": self.live_world.enabled,
                    "source": self.live_world.source,
                    "total_relays": self.live_world.total_relays,
                },
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.live_world_updated",
                payload=payload,
                source="geo.live_world",
                mode=Mode.REAL if self.live_world.mode == "real" else Mode.SIMULATED,
                severity=EventSeverity.NOTICE,
            )
        self.bus.fanout(env)
        return {**payload, "as_of_seq": env.seq}

    # ------------------------------------------------------------------
    # Phase 18: Intelligence Agency & Physical/Orbital Infrastructure Simulator
    # ------------------------------------------------------------------

    def _refresh_agency_tradecraft_state(
        self,
        topo: TopologyModel | None,
        node_meta: dict[str, dict[str, Any]],
    ) -> None:
        st = self.agency_tradecraft
        watched_codes = set(st.active_country_codes())
        watched_nodes: list[str] = []
        guard_nodes: list[str] = []
        exit_nodes: list[str] = []

        if topo is not None:
            for node in topo.nodes:
                meta = node_meta.get(node.id)
                if not meta:
                    continue
                if str(meta.get("country_code", "")).upper() in watched_codes:
                    watched_nodes.append(node.id)
                if node.kind == NodeKind.GUARD:
                    guard_nodes.append(node.id)
                elif node.kind == NodeKind.EXIT:
                    exit_nodes.append(node.id)

        st.watched_node_ids = watched_nodes
        watched_guards = sum(1 for nid in guard_nodes if nid in watched_nodes)
        watched_exits = sum(1 for nid in exit_nodes if nid in watched_nodes)
        dual_exposed = watched_guards * watched_exits
        subsea_tap = st.operations["subsea_tap"]
        if subsea_tap.attack_active and not subsea_tap.mitigated:
            dual_exposed = max(dual_exposed, 1)
        st.dual_end_exposed_circuits = dual_exposed

        # Aggregate live correlation risk across profile + active operations
        base_risk = 8.0 + min(34.0, dual_exposed * 14.0)
        for op in st.operations.values():
            if op.attack_active and not op.mitigated:
                base_risk = max(base_risk, op.correlation_confidence_pct)
        if st.operations["flow_watermark"].mitigated and st.operations["subsea_tap"].mitigated:
            base_risk = min(base_risk, 14.0)
        st.overall_correlation_risk_pct = min(99.0, max(4.0, base_risk))
        st.tapped_cable_ids = (
            [subsea_tap.target_cable_id]
            if subsea_tap.attack_active and not subsea_tap.mitigated and subsea_tap.target_cable_id
            else []
        )
        sat_op = st.operations["satellite_jam_spoof"]
        st.jammed_satellite_ids = (
            [sat_op.target_satellite_id]
            if sat_op.attack_active and not sat_op.mitigated and sat_op.target_satellite_id
            else []
        )
        st.updated_at = datetime.now(UTC).isoformat()

    async def set_agency_profile(
        self,
        *,
        profile_id: AgencyProfileId,
        custom_countries: list[str] | None = None,
        topology_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Select active intelligence/surveillance coalition profile."""
        if profile_id not in AGENCY_PROFILES:
            raise OnyxError(
                "INVALID_AGENCY_PROFILE",
                f"Unknown agency profile '{profile_id}'.",
                http_status=400,
            )
        self.agency_tradecraft.active_profile = profile_id
        if custom_countries is not None:
            cleaned = [c.strip().upper() for c in custom_countries if resolve_country(c) is not None]
            if cleaned:
                self.agency_tradecraft.custom_countries = cleaned

        topo = await self._load_topology(topology_id)
        node_meta = {n.id: self._resolve_node_country_meta(n) for n in topo.nodes} if topo else {}
        self._refresh_agency_tradecraft_state(topo, node_meta)

        spec = AGENCY_PROFILES[profile_id]
        payload = {
            "agency_tradecraft": self.agency_tradecraft.to_dict(),
            "summary": (
                f"Selected surveillance profile: {spec.name} "
                f"({len(self.agency_tradecraft.active_country_codes())} countries, "
                f"{len(self.agency_tradecraft.watched_node_ids)} watched lab nodes)."
            ),
        }
        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="geo.agency_profile_updated",
                target=profile_id,
                outcome="ok",
                details={"countries": self.agency_tradecraft.active_country_codes()},
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.agency_profile_updated",
                payload=payload,
                source="geo.agency_tradecraft",
                mode=Mode.SIMULATED,
                severity=EventSeverity.NOTICE,
                topology_id=topo.id if topo else None,
            )
        self.bus.fanout(env)
        return {**payload, "as_of_seq": env.seq}

    async def trigger_agency_operation(
        self,
        *,
        operation_id: AgencyOperationId,
        action: AgencyOperationAction,
        cable_id: str | None = None,
        satellite_id: str | None = None,
        spoof_mode: SatelliteAttackMode | None = None,
        topology_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Execute, mitigate, or clear one of the 5 Phase 18 intelligence agency attack-defense operations."""
        if operation_id not in self.agency_tradecraft.operations:
            raise OnyxError(
                "INVALID_AGENCY_OPERATION",
                f"Unknown operation '{operation_id}'.",
                http_status=400,
            )

        topo = await self._load_topology(topology_id)
        dep_state = self.tor_manager.get_active()
        node_meta = {n.id: self._resolve_node_country_meta(n) for n in topo.nodes} if topo else {}
        op = self.agency_tradecraft.operations[operation_id]
        now_iso = datetime.now(UTC).isoformat()

        def _first_by_kind(kind: NodeKind) -> NodeModel | None:
            if topo is None:
                return None
            return next((n for n in topo.nodes if n.kind == kind), None)

        def _all_by_kind(kind: NodeKind) -> list[NodeModel]:
            if topo is None:
                return []
            return [n for n in topo.nodes if n.kind == kind]

        client_node = _first_by_kind(NodeKind.TOR_CLIENT)
        guard_node = _first_by_kind(NodeKind.GUARD)
        middle_nodes = _all_by_kind(NodeKind.MIDDLE)
        middle_node = middle_nodes[0] if middle_nodes else None
        exit_node = _first_by_kind(NodeKind.EXIT)
        onion_node = _first_by_kind(NodeKind.ONION_SERVICE)

        op.guard_node_id = guard_node.id if guard_node else None
        op.middle_node_id = middle_node.id if middle_node else None
        op.exit_node_id = exit_node.id if exit_node else None
        op.onion_node_id = onion_node.id if onion_node else None

        enforced_ns: list[str] = []
        op_mode: Literal["real", "simulated"] = "simulated"

        if action == "clear":
            op.status = "idle"
            op.attack_active = False
            op.mitigated = False
            op.correlation_confidence_pct = 0.0
            op.packet_loss_pct = 0.0
            op.added_rtt_ms = 0.0
            op.watermark_snr_db = -12.0
            op.guard_discovery_prob_pct = 0.0
            op.cleartext_leak_alerts = 0
            op.enforced_namespaces = []
            op.vanguard_layer2_node_ids = []
            op.vanguard_layer3_node_ids = []
            op.summary = f"Cleared {op.title}."
            op.updated_at = now_iso
            self._refresh_agency_tradecraft_state(topo, node_meta)
            payload = {
                "operation": op.to_dict(),
                "agency_tradecraft": self.agency_tradecraft.to_dict(),
                "focus": {"lat": op.focus_lat, "lon": op.focus_lon},
                "summary": op.summary,
            }
            async with self.db.write_session() as session:
                env = await self.bus.stage_in_tx(
                    session,
                    event_type="geo.agency_operation_updated",
                    payload=payload,
                    source="geo.agency_tradecraft",
                    mode=Mode.SIMULATED,
                    severity=EventSeverity.INFO,
                    topology_id=topo.id if topo else None,
                )
            self.bus.fanout(env)
            return {**payload, "as_of_seq": env.seq}

        # Handle each of the 5 attack/mitigate operations
        if operation_id == "subsea_tap":
            target_cable = self.cables.get(cable_id or "marea") or next(iter(self.cables.values()))
            op.target_cable_id = target_cable.id
            op.target_cable_name = target_cable.name
            lat_m, lon_m = target_cable.midpoint
            op.focus_lat, op.focus_lon = lat_m, lon_m
            op.target_node_ids = [nid for nid in (op.guard_node_id, op.exit_node_id) if nid]

            if action == "attack":
                op.status = "attack_active"
                op.attack_active = True
                op.mitigated = False
                op.correlation_confidence_pct = 94.2
                op.packet_loss_pct = 0.0
                op.added_rtt_ms = 0.4
                op.summary = (
                    f"Agency optical fiber splitter placed on {target_cable.name} landing stations — "
                    "dual-end ingress+egress timing correlation detected even with honest Tor relays (94.2%)."
                )
            else:
                op.status = "mitigated"
                op.attack_active = True
                op.mitigated = True
                op.correlation_confidence_pct = 11.4
                op.added_rtt_ms = 26.5
                if client_node is not None:
                    self.node_transport[client_node.id] = "leo_satellite"
                op.mitigation_summary = (
                    f"Rerouted ingress leg off {target_cable.name} onto disjoint LEO satellite / "
                    "non-tapped corridor — dual-end correlation collapsed (94.2% → 11.4%)."
                )
                op.summary = op.mitigation_summary

        elif operation_id == "satellite_jam_spoof":
            target_sat = (
                self.satellites.get(satellite_id or "leo-atlantic-1")
                or next(iter(self.satellites.values()))
            )
            op.target_satellite_id = target_sat.id
            op.target_satellite_name = target_sat.name
            op.spoof_mode = spoof_mode or op.spoof_mode or "jamming"
            op.focus_lat = target_sat.base_lat_deg
            op.focus_lon = target_sat.base_lon_deg
            op.target_node_ids = [
                nid for nid in (client_node.id if client_node else None, op.guard_node_id) if nid
            ]

            if action == "attack":
                op.status = "attack_active"
                op.attack_active = True
                op.mitigated = False
                op.packet_loss_pct = 74.5 if op.spoof_mode == "jamming" else 42.0
                op.added_rtt_ms = 245.0 if op.spoof_mode == "orbital_hijack" else 168.0
                op.correlation_confidence_pct = 82.0 if op.spoof_mode != "jamming" else 34.0
                # Apply real tc netem packet loss/jitter on active namespaced client link if deployed
                ns_ready = (
                    topo is not None
                    and dep_state is not None
                    and dep_state.ns_plan is not None
                    and client_node is not None
                )
                if ns_ready and topo is not None and dep_state is not None and client_node is not None:
                    client_link = next(
                        (lk for lk in topo.links if lk.a == client_node.id or lk.b == client_node.id),
                        None,
                    )
                    if client_link is not None:
                        try:
                            await self.emulation_service.apply_link_conditions(
                                client_link.id,
                                LinkConditions(
                                    delay_ms=round(target_sat.rtt_ms + op.added_rtt_ms, 1),
                                    jitter_ms=55.0,
                                    loss_pct=op.packet_loss_pct,
                                ),
                                deployment_id=dep_state.deployment_id,
                                scope="link",
                                actor=actor,
                            )
                            if dep_state.ns_plan is not None:
                                ns_info = dep_state.ns_plan.nodes.get(client_node.id)
                                if ns_info:
                                    enforced_ns.append(ns_info.ns_name)
                            op_mode = "real"
                        except Exception as exc:
                            logger.warning("sat_jam_tc_apply_failed", error=str(exc))
                mode_label = op.spoof_mode.replace("_", " ")
                op.summary = (
                    f"Adversary {mode_label} active on {target_sat.name} ({target_sat.shell}): "
                    f"+{op.added_rtt_ms:.0f} ms latency & {op.packet_loss_pct:.1f}% loss injected."
                )
            else:
                op.status = "mitigated"
                op.attack_active = True
                op.mitigated = True
                op.packet_loss_pct = 0.2
                op.added_rtt_ms = 14.0
                op.correlation_confidence_pct = 9.5
                if client_node is not None:
                    self.node_transport[client_node.id] = "subsea_fiber"
                ns_ready = (
                    topo is not None
                    and dep_state is not None
                    and dep_state.ns_plan is not None
                    and client_node is not None
                )
                if ns_ready and topo is not None and dep_state is not None and client_node is not None:
                    client_link = next(
                        (lk for lk in topo.links if lk.a == client_node.id or lk.b == client_node.id),
                        None,
                    )
                    if client_link is not None:
                        try:
                            await self.emulation_service.apply_link_conditions(
                                client_link.id,
                                LinkConditions(delay_ms=42.0, jitter_ms=2.2, loss_pct=0.0),
                                deployment_id=dep_state.deployment_id,
                                scope="link",
                                actor=actor,
                            )
                            if dep_state.ns_plan is not None:
                                ns_info = dep_state.ns_plan.nodes.get(client_node.id)
                                if ns_info:
                                    enforced_ns.append(ns_info.ns_name)
                            op_mode = "real"
                        except Exception as exc:
                            logger.warning("sat_failover_tc_apply_failed", error=str(exc))
                op.mitigation_summary = (
                    f"Authenticated failover off {target_sat.name} to alternate shell / subsea fiber — "
                    "packet loss restored to 0.2%."
                )
                op.summary = op.mitigation_summary

        elif operation_id == "flow_watermark":
            if guard_node and guard_node.id in node_meta:
                op.focus_lat = float(node_meta[guard_node.id]["lat"])
                op.focus_lon = float(node_meta[guard_node.id]["lon"])
            op.target_node_ids = [
                nid for nid in (op.guard_node_id, op.middle_node_id, op.exit_node_id) if nid
            ]

            if action == "attack":
                op.status = "attack_active"
                op.attack_active = True
                op.mitigated = False
                op.watermark_snr_db = 14.6
                op.correlation_confidence_pct = 96.4
                op.added_rtt_ms = 18.5
                op.summary = (
                    "Active ingress timing/cell-cadence watermark injected at Guard (SNR +14.6 dB) — "
                    "rapid exit-stream deanonymization lock achieved (96.4% confidence)."
                )
            else:
                op.status = "mitigated"
                op.attack_active = True
                op.mitigated = True
                op.watermark_snr_db = -7.2
                op.correlation_confidence_pct = 10.8
                op.added_rtt_ms = 11.0
                # Also engage S26 shaping command + CIRCPAD state machine
                await self.execute_globe_command(
                    command_id="s26_traffic_shaping",
                    topology_id=topo.id if topo else topology_id,
                    target_node_id=op.middle_node_id,
                    actor=actor,
                )
                await self.set_circuit_padding(
                    enabled=True,
                    profile="interspace_wf_hs",
                    topology_id=topo.id if topo else topology_id,
                    actor=actor,
                )
                op.mitigation_summary = (
                    "S26 Kernel Traffic Shaping + Adaptive CIRCPAD destroyed cadence pulse at Middle hop "
                    "(SNR +14.6 → -7.2 dB; correlation 96.4% → 10.8%)."
                )
                op.summary = op.mitigation_summary

        elif operation_id == "onion_guard_discovery":
            anchor = onion_node or guard_node
            if anchor and anchor.id in node_meta:
                op.focus_lat = float(node_meta[anchor.id]["lat"])
                op.focus_lon = float(node_meta[anchor.id]["lon"])
            op.target_node_ids = [
                nid for nid in (op.onion_node_id, op.guard_node_id, *(m.id for m in middle_nodes[:2])) if nid
            ]

            if action == "attack":
                op.status = "attack_active"
                op.attack_active = True
                op.mitigated = False
                op.guard_discovery_prob_pct = 88.7
                op.correlation_confidence_pct = 88.7
                op.vanguard_layer2_node_ids = []
                op.vanguard_layer3_node_ids = []
                op.summary = (
                    "Repeated .onion Introduction-Point intersection probing narrowed Entry Guard candidates "
                    "to 1 relay (Guard discovery probability: 88.7%)."
                )
            else:
                op.status = "mitigated"
                op.attack_active = True
                op.mitigated = True
                op.guard_discovery_prob_pct = 3.8
                op.correlation_confidence_pct = 6.2
                op.vanguard_layer2_node_ids = [m.id for m in middle_nodes[:2]]
                op.vanguard_layer3_node_ids = (
                    [m.id for m in middle_nodes[1:3]] or [m.id for m in middle_nodes[:1]]
                )
                l2_cnt = len(op.vanguard_layer2_node_ids)
                l3_cnt = len(op.vanguard_layer3_node_ids)
                op.mitigation_summary = (
                    f"Pinned Layer-2 ({l2_cnt}) & Layer-3 ({l3_cnt}) "
                    "Tor Vanguards — blocked Guard Discovery (88.7% → 3.8%)."
                )
                op.summary = op.mitigation_summary

        elif operation_id == "rogue_exit_tamper":
            anchor = exit_node or onion_node
            if anchor and anchor.id in node_meta:
                op.focus_lat = float(node_meta[anchor.id]["lat"])
                op.focus_lon = float(node_meta[anchor.id]["lon"])
            op.target_node_ids = [nid for nid in (op.exit_node_id, op.onion_node_id) if nid]

            if action == "attack":
                op.status = "attack_active"
                op.attack_active = True
                op.mitigated = False
                op.cleartext_leak_alerts = 7
                op.correlation_confidence_pct = 79.5
                op.summary = (
                    "Rogue agency Exit relay performing SSL-stripping & forged DNS responses — "
                    "7 cleartext metadata/DNS leak alerts raised at exit boundary."
                )
            else:
                op.status = "mitigated"
                op.attack_active = True
                op.mitigated = True
                op.cleartext_leak_alerts = 0
                op.correlation_confidence_pct = 4.5
                op.mitigation_summary = (
                    "Switched traffic to end-to-end encrypted .onion Hidden Service Rendezvous — "
                    "zero Exit relay exposure & 0 cleartext DNS/HTTP leaks."
                )
                op.summary = op.mitigation_summary

        op.enforced_namespaces = enforced_ns
        op.mode = op_mode
        op.updated_at = now_iso
        self._refresh_agency_tradecraft_state(topo, node_meta)

        payload = {
            "operation": op.to_dict(),
            "agency_tradecraft": self.agency_tradecraft.to_dict(),
            "focus": {"lat": op.focus_lat, "lon": op.focus_lon},
            "summary": op.summary,
        }
        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="geo.agency_operation_updated",
                target=f"{operation_id}:{action}",
                outcome="ok",
                details={
                    "operation_id": operation_id,
                    "action": action,
                    "status": op.status,
                    "correlation_confidence_pct": op.correlation_confidence_pct,
                },
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="geo.agency_operation_updated",
                payload=payload,
                source="geo.agency_tradecraft",
                mode=Mode.REAL if op_mode == "real" else Mode.SIMULATED,
                severity=EventSeverity.WARNING if action == "attack" else EventSeverity.NOTICE,
                topology_id=topo.id if topo else None,
            )
        self.bus.fanout(env)
        return {**payload, "as_of_seq": env.seq}
