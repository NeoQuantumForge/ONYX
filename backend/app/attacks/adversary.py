"""Adversary Model Engine: profile schema, built-in profiles, and strict VisibilityContext enforcement.

Implements ATTACK_LABORATORY.md §2:
  - Declarative profile validation (`metadata_available` checked against `data_sources`)
  - 8 built-in adversary profiles matching §2.2
  - Code-enforced `VisibilityContext` raising `ADVERSARY_VISIBILITY_VIOLATION` (HTTP 403) whenever
    an adversary-scoped analysis or query attempts to consume captures, events, or ground-truth
    data outside the profile's declared `observation_points`.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.errors import AdversaryVisibilityViolationError

VantageKind = Literal[
    "client_uplink",
    "relay_interfaces",
    "server_uplink",
    "exit_egress",
    "bridge_port",
    "link",
    "loopback",
]
DataSourceKind = Literal[
    "pcap_metadata",
    "own_control_events",
    "own_logs",
    "interface_counters",
]
NetworkKnowledgeKind = Literal["none", "consensus", "full_topology"]
ComputeResourceKind = Literal["commodity", "cluster", "unbounded"]
AdversaryCapabilityKind = Literal[
    "observe",
    "drop_selective",
    "delay",
    "shutdown",
    "load_exhaustion",
    "partition",
    "sybil_inject",
]

# Declarative mapping of each metadata field to the data_source(s) that can genuinely produce it.
METADATA_SOURCE_REQUIREMENTS: dict[str, frozenset[str]] = {
    "packet_timestamps": frozenset({"pcap_metadata"}),
    "packet_sizes_ip": frozenset({"pcap_metadata"}),
    "tcp_segment_lengths": frozenset({"pcap_metadata"}),
    "tls_record_lengths": frozenset({"pcap_metadata"}),
    "tls_handshake_metadata": frozenset({"pcap_metadata"}),
    "connection_endpoints": frozenset({"pcap_metadata", "own_control_events", "own_logs"}),
    "destination_host_port": frozenset({"pcap_metadata", "own_control_events"}),
    "plaintext_http_payload": frozenset({"pcap_metadata"}),
    "circuit_hop_neighbors": frozenset({"own_control_events", "own_logs"}),
    "orconn_events": frozenset({"own_control_events"}),
    "hs_intro_rend_events": frozenset({"own_control_events", "own_logs"}),
    "interface_byte_counters": frozenset({"interface_counters", "pcap_metadata"}),
    "relay_bandwidth_events": frozenset({"own_control_events"}),
    "availability_metrics": frozenset(
        {"interface_counters", "own_control_events", "own_logs", "pcap_metadata"}
    ),
}


class ObservationPoint(BaseModel):
    """Single declared vantage point where an adversary profile is permitted to observe data."""

    model_config = ConfigDict(extra="forbid")

    node: str = Field(min_length=1, max_length=128)
    vantage: VantageKind
    data_sources: list[DataSourceKind] = Field(min_length=1)


class AdversaryProfileModel(BaseModel):
    """Canonical Adversary Model Engine profile (ATTACK_LABORATORY.md §2.1)."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9_-]{2,64}$")
    name: str = Field(min_length=2, max_length=128)
    description: str = Field(default="", max_length=1000)
    builtin: bool = False
    controlled_nodes: list[str] = Field(default_factory=list)
    observation_points: list[ObservationPoint] = Field(default_factory=list)
    metadata_available: list[str] = Field(default_factory=list)
    network_knowledge: NetworkKnowledgeKind = "consensus"
    computational_resources: ComputeResourceKind = "commodity"
    observation_duration_s: int = Field(default=1800, ge=10, le=86_400)
    capabilities: list[AdversaryCapabilityKind] = Field(
        default_factory=lambda: ["observe"]  # type: ignore[arg-type]
    )
    assumptions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    expected_observations: list[str] = Field(default_factory=list)
    can_see: list[str] = Field(default_factory=list)
    cannot_see: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_metadata_against_sources(self) -> AdversaryProfileModel:
        declared_sources: set[str] = set()
        for pt in self.observation_points:
            declared_sources.update(pt.data_sources)

        if self.metadata_available:
            for meta in self.metadata_available:
                required = METADATA_SOURCE_REQUIREMENTS.get(meta)
                if required is None:
                    allowed = ", ".join(sorted(METADATA_SOURCE_REQUIREMENTS.keys()))
                    raise ValueError(f"Unknown metadata_available entry '{meta}'. Valid: {allowed}")
                if declared_sources and not (declared_sources & required):
                    req_str = ", ".join(sorted(required))
                    raise ValueError(
                        f"metadata_available '{meta}' requires one of data_sources {{{req_str}}}, "
                        f"but profile observation_points only declare {sorted(declared_sources)}."
                    )
        return self


def builtin_adversary_profiles() -> list[AdversaryProfileModel]:
    """Return the 8 specification-mandated built-in adversary profiles (ATTACK_LABORATORY.md §2.2)."""
    return [
        AdversaryProfileModel(
            id="adv_passive_observer",
            name="Passive network observer",
            description=(
                "Observes traffic metadata on a client uplink link without controlling any Tor "
                "relay."
            ),
            builtin=True,
            controlled_nodes=[],
            observation_points=[
                ObservationPoint(
                    node="client-01",
                    vantage="client_uplink",
                    data_sources=["pcap_metadata", "interface_counters"],
                )
            ],
            metadata_available=[
                "packet_timestamps",
                "packet_sizes_ip",
                "tcp_segment_lengths",
                "tls_record_lengths",
                "tls_handshake_metadata",
                "connection_endpoints",
                "interface_byte_counters",
            ],
            network_knowledge="none",
            computational_resources="commodity",
            observation_duration_s=1800,
            capabilities=["observe"],
            assumptions=[
                "Observer sits on the client-to-guard/bridge access link (e.g. local ISP/LAN vantage).",
                "All Tor traffic is encrypted inside TLS 1.3 records; only metadata is observable.",
            ],
            limitations=[
                (
                    "Cannot inspect circuit path beyond the first hop, destination address, "
                    "application payload, or Tor cell commands."
                ),
                "Cannot modify, delay, or drop packets.",
            ],
            expected_observations=[
                (
                    "Client <-> Guard/Bridge TLS endpoints, packet timing, IP/TCP/TLS record size "
                    "distributions, and burst structure."
                ),
            ],
            can_see=[
                "Endpoints of TLS connections (client <-> guard/bridge)",
                "Packet timestamps, IP packet sizes, TCP segment lengths, TLS record lengths",
            ],
            cannot_see=[
                "Circuit path beyond first hop",
                "Final destination host/port or application content",
                "Tor cell commands or circuit IDs",
            ],
        ),
        AdversaryProfileModel(
            id="adv_malicious_guard",
            name="Malicious guard relay",
            description="Laboratory relay designated as adversary-controlled in the Guard position (S13).",
            builtin=True,
            controlled_nodes=["guard-01"],
            observation_points=[
                ObservationPoint(
                    node="guard-01",
                    vantage="relay_interfaces",
                    data_sources=["pcap_metadata", "own_control_events", "own_logs", "interface_counters"],
                )
            ],
            metadata_available=[
                "packet_timestamps",
                "packet_sizes_ip",
                "tls_record_lengths",
                "connection_endpoints",
                "circuit_hop_neighbors",
                "orconn_events",
            ],
            network_knowledge="consensus",
            computational_resources="commodity",
            observation_duration_s=1800,
            capabilities=["observe", "drop_selective", "delay", "shutdown"],
            assumptions=[
                (
                    "Client selects this relay as guard (natural consensus selection or "
                    "controller-directed path — stated per run)."
                ),
            ],
            limitations=[
                (
                    "Sees client IP and next-hop middle relay identity, not final destination or "
                    "plaintext content."
                ),
                "Laboratory designation only: no Tor binary was modified and no real relay was compromised.",
            ],
            expected_observations=[
                (
                    "Timing and volume of client <-> guard TLS channels and fraction of client "
                    "circuits traversing this guard."
                ),
            ],
            can_see=[
                "Client IP address and next-hop middle relay identity",
                "Timing and volume of all circuits traversing this guard",
            ],
            cannot_see=[
                "Final destination host/port or stream content",
                "Exit relay identity or hops beyond the middle relay",
            ],
        ),
        AdversaryProfileModel(
            id="adv_malicious_middle",
            name="Malicious middle relay",
            description="Laboratory relay designated as adversary-controlled in the Middle position (S14).",
            builtin=True,
            controlled_nodes=["middle-01"],
            observation_points=[
                ObservationPoint(
                    node="middle-01",
                    vantage="relay_interfaces",
                    data_sources=["pcap_metadata", "own_control_events", "own_logs", "interface_counters"],
                )
            ],
            metadata_available=[
                "packet_timestamps",
                "packet_sizes_ip",
                "tls_record_lengths",
                "connection_endpoints",
                "circuit_hop_neighbors",
            ],
            network_knowledge="consensus",
            computational_resources="commodity",
            observation_duration_s=1800,
            capabilities=["observe", "drop_selective", "delay", "shutdown"],
            assumptions=[
                "Circuits route through this relay as an intermediate hop.",
            ],
            limitations=[
                (
                    "Sees adjacent guard and exit relay identities only; never observes client IP "
                    "or final destination."
                ),
            ],
            expected_observations=[
                "Adjacent relay channels (guard <-> middle <-> exit), timing, and encrypted TLS volume.",
            ],
            can_see=[
                "Adjacent guard and exit relay identities",
                "Encrypted channel timing and volume",
            ],
            cannot_see=[
                "Client IP address",
                "Final destination or application content",
            ],
        ),
        AdversaryProfileModel(
            id="adv_malicious_exit",
            name="Malicious exit relay",
            description="Laboratory relay designated as adversary-controlled in the Exit position (S15).",
            builtin=True,
            controlled_nodes=["exit-01"],
            observation_points=[
                ObservationPoint(
                    node="exit-01",
                    vantage="exit_egress",
                    data_sources=["pcap_metadata", "own_control_events", "own_logs", "interface_counters"],
                ),
                ObservationPoint(
                    node="exit-01",
                    vantage="relay_interfaces",
                    data_sources=["pcap_metadata", "own_control_events", "own_logs", "interface_counters"],
                ),
            ],
            metadata_available=[
                "packet_timestamps",
                "packet_sizes_ip",
                "tls_record_lengths",
                "connection_endpoints",
                "destination_host_port",
                "plaintext_http_payload",
                "circuit_hop_neighbors",
            ],
            network_knowledge="consensus",
            computational_resources="commodity",
            observation_duration_s=1800,
            capabilities=["observe", "drop_selective", "delay", "shutdown"],
            assumptions=[
                "Exit traffic targets isolated lab servers only (strict lab ExitPolicy).",
            ],
            limitations=[
                (
                    "Sees destination host/port and plaintext HTTP only; HTTPS payloads remain "
                    "encrypted (TLS metadata only)."
                ),
                "Cannot see client IP or guard relay identity.",
            ],
            expected_observations=[
                "Exit-to-server destinations and plaintext vs TLS stream share.",
            ],
            can_see=[
                "Destination lab host/port and previous middle relay",
                "Unencrypted HTTP application data; TLS metadata (SNI/sizes/timing) for HTTPS",
            ],
            cannot_see=[
                "Client IP address",
                "Guard relay identity or HTTPS plaintext content",
            ],
        ),
        AdversaryProfileModel(
            id="adv_multi_relay_guard_exit",
            name="Multiple-relay adversary (Guard + Exit)",
            description=(
                "Controls both an entry guard and an exit relay, enabling end-to-end "
                "correlation when both ends sit on the same circuit (S16/S17)."
            ),
            builtin=True,
            controlled_nodes=["guard-01", "exit-01"],
            observation_points=[
                ObservationPoint(
                    node="guard-01",
                    vantage="relay_interfaces",
                    data_sources=["pcap_metadata", "own_control_events", "own_logs", "interface_counters"],
                ),
                ObservationPoint(
                    node="exit-01",
                    vantage="exit_egress",
                    data_sources=["pcap_metadata", "own_control_events", "own_logs", "interface_counters"],
                ),
            ],
            metadata_available=[
                "packet_timestamps",
                "packet_sizes_ip",
                "tls_record_lengths",
                "connection_endpoints",
                "destination_host_port",
                "circuit_hop_neighbors",
            ],
            network_knowledge="consensus",
            computational_resources="cluster",
            observation_duration_s=1800,
            capabilities=["observe", "drop_selective", "delay", "shutdown"],
            assumptions=[
                "Adversary aggregates observations across its designated guard and exit nodes.",
                "Lab namespaces share the host clock (documented lab advantage over real-world adversaries).",
            ],
            limitations=[
                "Cannot observe circuits that do not traverse its controlled relays.",
                (
                    "End-to-end correlation provides statistical evidence under lab conditions, not "
                    "proof of real-world deanonymization."
                ),
            ],
            expected_observations=[
                (
                    "End-to-end circuit compromise rate (guard AND exit simultaneously controlled) "
                    "and paired entry/exit volume series."
                ),
            ],
            can_see=[
                "Union of controlled guard and exit observations",
                "End-to-end timing/volume when both guard and exit are selected on the same circuit",
            ],
            cannot_see=[
                "Circuits traversing uncontrolled relays",
                "Middle relay internals or ground-truth client-request labels during inference",
            ],
        ),
        AdversaryProfileModel(
            id="adv_sybil",
            name="Simulated Sybil adversary",
            description=(
                "Operates k deployed adversary relays in the lab and/or fraction (f_g, f_e) in "
                "the Monte Carlo path-selection model (S21)."
            ),
            builtin=True,
            controlled_nodes=["guard-01", "exit-01"],
            observation_points=[
                ObservationPoint(
                    node="guard-01",
                    vantage="relay_interfaces",
                    data_sources=["own_control_events", "own_logs", "pcap_metadata"],
                ),
                ObservationPoint(
                    node="exit-01",
                    vantage="relay_interfaces",
                    data_sources=["own_control_events", "own_logs", "pcap_metadata"],
                ),
            ],
            metadata_available=[
                "connection_endpoints",
                "circuit_hop_neighbors",
                "packet_timestamps",
            ],
            network_knowledge="consensus",
            computational_resources="cluster",
            observation_duration_s=3600,
            capabilities=["observe", "sybil_inject"],
            assumptions=[
                (
                    "Deployed mode measures real circuit exposure across k designated lab relays; "
                    "model mode samples synthetic bandwidth-weighted path selection."
                ),
                (
                    "EnforceDistinctSubnets 0 is active in the private lab (explicitly noted; "
                    "toggleable in the Monte Carlo model)."
                ),
            ],
            limitations=[
                (
                    "Deployed real k is tiny compared to the public Tor network; Monte Carlo "
                    "results are strictly mode=simulated."
                ),
            ],
            expected_observations=[
                (
                    "Measured per-circuit Sybil hop/guard/E2E compromise fractions (real) and "
                    "modelled P(compromise) over time with 95% CIs (simulated)."
                ),
            ],
            can_see=[
                (
                    "Per-circuit compromise events on designated Sybil relays (real) or sampled "
                    "populations (simulated)"
                ),
            ],
            cannot_see=[
                "Circuits avoiding all Sybil relays",
            ],
        ),
        AdversaryProfileModel(
            id="adv_compromised_onion_host",
            name="Compromised onion-service host",
            description=(
                "Controls the laboratory v3 onion-service host, observing its own service "
                "traffic and intro/rend circuit events."
            ),
            builtin=True,
            controlled_nodes=["onion-01"],
            observation_points=[
                ObservationPoint(
                    node="onion-01",
                    vantage="server_uplink",
                    data_sources=["pcap_metadata", "own_control_events", "own_logs"],
                )
            ],
            metadata_available=[
                "packet_timestamps",
                "packet_sizes_ip",
                "connection_endpoints",
                "hs_intro_rend_events",
            ],
            network_knowledge="consensus",
            computational_resources="commodity",
            observation_duration_s=1800,
            capabilities=["observe", "shutdown"],
            assumptions=[
                (
                    "Adversary has full visibility of the onion-service daemon's own control events "
                    "and local server traffic."
                ),
            ],
            limitations=[
                (
                    "Cannot directly see client IP addresses because clients connect behind their "
                    "own 3-hop Tor circuits."
                ),
            ],
            expected_observations=[
                (
                    "Introduction and rendezvous circuit events from the service's own Tor "
                    "controller and incoming application payloads."
                ),
            ],
            can_see=[
                "Its own application traffic and intro/rend circuit events from its own Tor controller",
            ],
            cannot_see=[
                "Client IP address or client-side guard/middle hops",
            ],
        ),
        AdversaryProfileModel(
            id="adv_availability",
            name="Network availability adversary",
            description=(
                "Authorized lab adversary degrading availability of target lab nodes via "
                "bounded load, selective packet drop, or partitions (S22/S23)."
            ),
            builtin=True,
            controlled_nodes=[],
            observation_points=[
                ObservationPoint(
                    node="client-01",
                    vantage="client_uplink",
                    data_sources=["interface_counters", "own_control_events"],
                )
            ],
            metadata_available=[
                "interface_byte_counters",
                "availability_metrics",
                "orconn_events",
            ],
            network_knowledge="consensus",
            computational_resources="commodity",
            observation_duration_s=300,
            capabilities=["observe", "drop_selective", "delay", "load_exhaustion", "partition"],
            assumptions=[
                "Strictly bounded by active resource profile hard limits and live host CPU/RAM watchdog.",
                "Targets only active deployment nodes inside ONYX_LAB_CIDR.",
            ],
            limitations=[
                "Hard-limited laboratory intensity is not representative of public-network DoS scale.",
                "No privacy/content observations outside declared availability counters.",
            ],
            expected_observations=[
                (
                    "Circuit/stream failure rate shifts, retransmissions, target RSS/FD deltas, and "
                    "watchdog trip behaviour."
                ),
            ],
            can_see=[
                "Availability impact metrics (failure rates, latencies, target resource telemetry)",
            ],
            cannot_see=[
                "Private relay payloads or cross-network privacy metadata",
            ],
        ),
    ]


@dataclass
class VisibilityContext:
    """Code-enforced adversary visibility boundary (ATTACK_LABORATORY.md §2.3).

    Every adversary-scoped capture or event read MUST pass through `VisibilityContext`.
    Ground-truth labels are strictly blocked during `step="inference"` and allowed only
    during `step="evaluation"`.
    """

    profile: AdversaryProfileModel
    node_aliases: dict[str, set[str]] = field(default_factory=dict)
    _allowed_rules: list[tuple[set[str], str, frozenset[str]]] = field(init=False, default_factory=list)

    def __post_init__(self) -> None:
        self._allowed_rules = []
        for pt in self.profile.observation_points:
            aliases = self._expand_aliases(pt.node)
            self._allowed_rules.append((aliases, pt.vantage, frozenset(pt.data_sources)))

    def _expand_aliases(self, identifier: str) -> set[str]:
        aliases = {identifier}
        for canonical, names in self.node_aliases.items():
            if identifier == canonical or identifier in names:
                aliases.add(canonical)
                aliases.update(names)
        return aliases

    def _node_matches(self, rule_aliases: set[str], node_id: str | None, node_name: str | None) -> bool:
        if "*" in rule_aliases:
            return True
        if node_id and node_id in rule_aliases:
            return True
        if node_name and node_name in rule_aliases:
            return True
        return False

    def is_capture_allowed(
        self,
        *,
        node_id: str | None,
        node_name: str | None,
        vantage: str,
    ) -> bool:
        for rule_aliases, rule_vantage, sources in self._allowed_rules:
            if "pcap_metadata" not in sources:
                continue
            if rule_vantage != vantage:
                continue
            if self._node_matches(rule_aliases, node_id, node_name):
                return True
        return False

    def assert_capture_allowed(
        self,
        *,
        capture_id: str,
        node_id: str | None,
        node_name: str | None,
        vantage: str,
    ) -> None:
        if not self.is_capture_allowed(node_id=node_id, node_name=node_name, vantage=vantage):
            raise AdversaryVisibilityViolationError(
                (
                    f"Adversary profile '{self.profile.id}' is not permitted to consume capture "
                    f"'{capture_id}' (node={node_name or node_id}, vantage={vantage}). "
                    f"Permitted observation points: "
                    f"{[(p.node, p.vantage, p.data_sources) for p in self.profile.observation_points]}."
                ),
                profile_id=self.profile.id,
                requested_source="pcap_metadata",
                requested_node=node_name or node_id,
                requested_vantage=vantage,
            )

    def is_event_source_allowed(
        self,
        *,
        node_id: str | None,
        node_name: str | None,
        data_source: str,
    ) -> bool:
        for rule_aliases, _rule_vantage, sources in self._allowed_rules:
            if data_source not in sources:
                continue
            if self._node_matches(rule_aliases, node_id, node_name):
                return True
        return False

    def assert_event_source_allowed(
        self,
        *,
        node_id: str | None,
        node_name: str | None,
        data_source: str,
    ) -> None:
        if not self.is_event_source_allowed(
            node_id=node_id,
            node_name=node_name,
            data_source=data_source,
        ):
            raise AdversaryVisibilityViolationError(
                (
                    f"Adversary profile '{self.profile.id}' is not permitted to access "
                    f"data_source='{data_source}' on node='{node_name or node_id}'."
                ),
                profile_id=self.profile.id,
                requested_source=data_source,
                requested_node=node_name or node_id,
                requested_vantage=None,
            )

    def assert_ground_truth_access(self, *, step: Literal["inference", "evaluation"]) -> None:
        if step != "evaluation":
            raise AdversaryVisibilityViolationError(
                (
                    f"Adversary profile '{self.profile.id}' attempted to read lab-omniscient "
                    f"ground truth during '{step}'. Ground truth is permitted only during 'evaluation'."
                ),
                profile_id=self.profile.id,
                requested_source="ground_truth",
                requested_node=None,
                requested_vantage=None,
            )

    def filter_captures(self, captures: Iterable[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
        allowed: list[dict[str, Any]] = []
        excluded = 0
        for cap in captures:
            if self.is_capture_allowed(
                node_id=cap.get("node_id"),
                node_name=cap.get("node_name"),
                vantage=str(cap.get("vantage") or ""),
            ):
                allowed.append(cap)
            else:
                excluded += 1
        return allowed, excluded

    def filter_events(
        self,
        events: Iterable[dict[str, Any]],
        *,
        data_source: str = "own_control_events",
    ) -> tuple[list[dict[str, Any]], int]:
        allowed: list[dict[str, Any]] = []
        excluded = 0
        for evt in events:
            raw_subj = evt.get("subject")
            subj: dict[str, Any] = raw_subj if isinstance(raw_subj, dict) else {}
            raw_payload = evt.get("payload")
            payload: dict[str, Any] = raw_payload if isinstance(raw_payload, dict) else {}
            node_id = subj.get("node_id") or payload.get("controller_node_id") or payload.get("node_id")
            node_name = payload.get("node_name")
            if self.is_event_source_allowed(
                node_id=str(node_id) if node_id else None,
                node_name=str(node_name) if node_name else None,
                data_source=data_source,
            ):
                allowed.append(evt)
            else:
                excluded += 1
        return allowed, excluded
