"""Phase 18 Intelligence Agency & Physical/Orbital Infrastructure Attack-Defence Simulator.

Models selectable surveillance coalitions and five concrete physical, orbital,
and cryptographic agency operations paired with their Tor protocol & routing defenses:
  a) Subsea Cable Passive Tapping ("Upstream" Collection) vs. Disjoint/Satellite Routing
  b) Satellite Uplink/Downlink Jamming, Signal Spoofing & Orbital Hijacking vs.
     Multi-Constellation / Subsea Failover
  c) Active Flow Watermarking (Timing/Cell Cadence Injection) vs. S26 Kernel Shaping & Circuit Padding
  d) Onion Service Introduction-Point Intersection & Guard Discovery vs. Layer-2/Layer-3 Vanguards
  e) Rogue Agency Exit SSL-Stripping/DNS Tampering vs. End-to-End .onion Hidden Service Isolation
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from app.geo.countries import resolve_country

AgencyProfileId = Literal[
    "five_eyes",
    "nine_eyes",
    "fourteen_eyes",
    "sovereign_dpi",
    "custom",
]

AgencyOperationId = Literal[
    "subsea_tap",
    "satellite_jam_spoof",
    "flow_watermark",
    "onion_guard_discovery",
    "rogue_exit_tamper",
]

AgencyOperationAction = Literal["attack", "mitigate", "clear"]
SatelliteAttackMode = Literal["jamming", "spoofing", "orbital_hijack"]


@dataclass(frozen=True)
class AgencyProfileSpec:
    id: AgencyProfileId
    name: str
    short_label: str
    description: str
    agencies: list[str]
    country_codes: list[str]
    color_hex: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "short_label": self.short_label,
            "description": self.description,
            "agencies": list(self.agencies),
            "country_codes": list(self.country_codes),
            "color_hex": self.color_hex,
        }


AGENCY_PROFILES: dict[AgencyProfileId, AgencyProfileSpec] = {
    "five_eyes": AgencyProfileSpec(
        id="five_eyes",
        name="Five Eyes (FVEY SIGINT Alliance)",
        short_label="Five Eyes",
        description=(
            "Upstream subsea cable collection, XKeyscore metadata fusion & Tier-1 IXP "
            "tapping across US/GB/CA/AU/NZ."
        ),
        agencies=["NSA", "GCHQ", "CSE", "ASD", "GCSB"],
        country_codes=["US", "GB", "CA", "AU", "NZ"],
        color_hex="#f43f5e",
    ),
    "nine_eyes": AgencyProfileSpec(
        id="nine_eyes",
        name="Nine Eyes Coalition",
        short_label="Nine Eyes",
        description=(
            "Five Eyes plus FR, NL, DK, NO European IXP & North Sea cable landing station "
            "cooperation."
        ),
        agencies=["NSA", "GCHQ", "DGSE", "AIVD", "FE", "NIS"],
        country_codes=["US", "GB", "CA", "AU", "NZ", "FR", "NL", "DK", "NO"],
        color_hex="#f97316",
    ),
    "fourteen_eyes": AgencyProfileSpec(
        id="fourteen_eyes",
        name="Fourteen Eyes (SIGINT Seniors Europe)",
        short_label="Fourteen Eyes",
        description=(
            "Broad transatlantic & pan-European transit surveillance including DE-CIX "
            "Frankfurt & Mediterranean landings."
        ),
        agencies=["NSA", "GCHQ", "BND", "FRA", "DGSE", "AIVD", "AISE", "CNI"],
        country_codes=["US", "GB", "CA", "AU", "NZ", "FR", "NL", "DK", "NO", "DE", "SE", "BE", "IT", "ES"],
        color_hex="#eab308",
    ),
    "sovereign_dpi": AgencyProfileSpec(
        id="sovereign_dpi",
        name="Sovereign National DPI & Censorship",
        short_label="Sovereign DPI",
        description=(
            "State-level border gateway DPI, active bridge probing, SNI/JA3 blocking & "
            "sovereign orbital control."
        ),
        agencies=["GFW-DPI", "TSPU-SORM", "National-IXP-DPI"],
        country_codes=["CN", "RU", "IR", "PK", "AE", "SA", "TR"],
        color_hex="#a855f7",
    ),
    "custom": AgencyProfileSpec(
        id="custom",
        name="Custom Agency Coalition",
        short_label="Custom Coalition",
        description=(
            "Operator-defined multi-nation intelligence coalition for bespoke correlation "
            "& chokepoint testing."
        ),
        agencies=["Custom-Coalition"],
        country_codes=["US", "DE", "SG", "AU"],
        color_hex="#38bdf8",
    ),
}


@dataclass
class AgencyOperationRecord:
    operation_id: AgencyOperationId
    title: str
    attack_label: str
    defense_label: str
    status: Literal["idle", "attack_active", "mitigated"] = "idle"
    attack_active: bool = False
    mitigated: bool = False
    target_cable_id: str | None = None
    target_cable_name: str | None = None
    target_satellite_id: str | None = None
    target_satellite_name: str | None = None
    spoof_mode: SatelliteAttackMode | None = None
    target_node_ids: list[str] = field(default_factory=list)
    guard_node_id: str | None = None
    middle_node_id: str | None = None
    exit_node_id: str | None = None
    onion_node_id: str | None = None
    vanguard_layer2_node_ids: list[str] = field(default_factory=list)
    vanguard_layer3_node_ids: list[str] = field(default_factory=list)
    focus_lat: float = 40.0
    focus_lon: float = -25.0
    correlation_confidence_pct: float = 0.0
    packet_loss_pct: float = 0.0
    added_rtt_ms: float = 0.0
    watermark_snr_db: float = -12.0
    guard_discovery_prob_pct: float = 0.0
    cleartext_leak_alerts: int = 0
    enforced_namespaces: list[str] = field(default_factory=list)
    summary: str = ""
    mitigation_summary: str = ""
    mode: Literal["real", "simulated"] = "simulated"
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "operation_id": self.operation_id,
            "title": self.title,
            "attack_label": self.attack_label,
            "defense_label": self.defense_label,
            "status": self.status,
            "attack_active": self.attack_active,
            "mitigated": self.mitigated,
            "target_cable_id": self.target_cable_id,
            "target_cable_name": self.target_cable_name,
            "target_satellite_id": self.target_satellite_id,
            "target_satellite_name": self.target_satellite_name,
            "spoof_mode": self.spoof_mode,
            "target_node_ids": list(self.target_node_ids),
            "guard_node_id": self.guard_node_id,
            "middle_node_id": self.middle_node_id,
            "exit_node_id": self.exit_node_id,
            "onion_node_id": self.onion_node_id,
            "vanguard_layer2_node_ids": list(self.vanguard_layer2_node_ids),
            "vanguard_layer3_node_ids": list(self.vanguard_layer3_node_ids),
            "focus": {"lat": round(self.focus_lat, 4), "lon": round(self.focus_lon, 4)},
            "correlation_confidence_pct": round(self.correlation_confidence_pct, 1),
            "packet_loss_pct": round(self.packet_loss_pct, 1),
            "added_rtt_ms": round(self.added_rtt_ms, 1),
            "watermark_snr_db": round(self.watermark_snr_db, 1),
            "guard_discovery_prob_pct": round(self.guard_discovery_prob_pct, 1),
            "cleartext_leak_alerts": self.cleartext_leak_alerts,
            "enforced_namespaces": list(self.enforced_namespaces),
            "summary": self.summary,
            "mitigation_summary": self.mitigation_summary,
            "mode": self.mode,
            "updated_at": self.updated_at,
        }


def build_default_operations() -> dict[AgencyOperationId, AgencyOperationRecord]:
    return {
        "subsea_tap": AgencyOperationRecord(
            operation_id="subsea_tap",
            title="Subsea Cable Passive Tapping (Upstream)",
            attack_label="Place Fiber Splitter Tap",
            defense_label="Disjoint / LEO Satellite Route",
            summary="Idle — no optical fiber splitters placed on landing stations.",
            mitigation_summary="Disjoint/LEO routing ready to break dual-end upstream correlation.",
        ),
        "satellite_jam_spoof": AgencyOperationRecord(
            operation_id="satellite_jam_spoof",
            title="Satellite Jamming, Spoofing & Orbital Hijack",
            attack_label="Jam / Spoof Orbital Link",
            defense_label="Multi-Constellation / Subsea Failover",
            summary="Idle — LEO/MEO/GEO telemetry nominal.",
            mitigation_summary="Authenticated multi-shell & subsea fiber failover ready.",
        ),
        "flow_watermark": AgencyOperationRecord(
            operation_id="flow_watermark",
            title="Active Flow Watermarking (Cadence Injection)",
            attack_label="Inject Ingress Watermark",
            defense_label="S26 Kernel Shaping + CIRCPAD",
            summary="Idle — no active timing watermark injected at entry guard.",
            mitigation_summary="S26 tbf/netem shaping + CIRCPAD ready to destroy timing cadence.",
        ),
        "onion_guard_discovery": AgencyOperationRecord(
            operation_id="onion_guard_discovery",
            title="Onion Intro-Point Intersection & Guard Discovery",
            attack_label="Launch Guard Intersection Hunt",
            defense_label="Pin Layer-2/Layer-3 Vanguards",
            summary="Idle — .onion entry guard pool unprobed.",
            mitigation_summary="Tor Vanguards (HSLayer2Nodes + HSLayer3Nodes) ready.",
        ),
        "rogue_exit_tamper": AgencyOperationRecord(
            operation_id="rogue_exit_tamper",
            title="Rogue Agency Exit SSL-Stripping & DNS Tampering",
            attack_label="Activate Rogue Exit Tampering",
            defense_label="End-to-End .onion Isolation",
            summary="Idle — exit relay integrity nominal.",
            mitigation_summary="Zero-exit-exposure .onion hidden service isolation ready.",
        ),
    }


@dataclass
class AgencyTradecraftState:
    active_profile: AgencyProfileId = "five_eyes"
    custom_countries: list[str] = field(default_factory=lambda: ["US", "DE", "SG", "AU"])
    operations: dict[AgencyOperationId, AgencyOperationRecord] = field(
        default_factory=build_default_operations
    )
    tapped_cable_ids: list[str] = field(default_factory=list)
    jammed_satellite_ids: list[str] = field(default_factory=list)
    watched_node_ids: list[str] = field(default_factory=list)
    dual_end_exposed_circuits: int = 0
    overall_correlation_risk_pct: float = 8.0
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def active_country_codes(self) -> list[str]:
        if self.active_profile == "custom":
            cleaned = [c.upper() for c in self.custom_countries if resolve_country(c) is not None]
            return cleaned or ["US", "DE", "SG", "AU"]
        return list(AGENCY_PROFILES[self.active_profile].country_codes)

    def to_dict(self) -> dict[str, Any]:
        spec = AGENCY_PROFILES[self.active_profile]
        active_codes = self.active_country_codes()
        active_attack_count = sum(
            1 for op in self.operations.values() if op.attack_active and not op.mitigated
        )
        mitigated_count = sum(1 for op in self.operations.values() if op.mitigated)
        return {
            "active_profile": self.active_profile,
            "profile_name": spec.name,
            "profile_short_label": spec.short_label,
            "profile_description": spec.description,
            "profile_color": spec.color_hex,
            "agencies": list(spec.agencies),
            "active_country_codes": active_codes,
            "custom_countries": list(self.custom_countries),
            "profiles": [p.to_dict() for p in AGENCY_PROFILES.values()],
            "operations": {k: v.to_dict() for k, v in self.operations.items()},
            "tapped_cable_ids": list(self.tapped_cable_ids),
            "jammed_satellite_ids": list(self.jammed_satellite_ids),
            "watched_node_ids": list(self.watched_node_ids),
            "dual_end_exposed_circuits": self.dual_end_exposed_circuits,
            "active_attack_count": active_attack_count,
            "mitigated_count": mitigated_count,
            "overall_correlation_risk_pct": round(self.overall_correlation_risk_pct, 1),
            "updated_at": self.updated_at,
        }
