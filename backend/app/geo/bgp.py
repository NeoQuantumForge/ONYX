"""Phase 15 BGP Prefix Hijacking, Asymmetric RAPTOR & RPKI/Counter-RAPTOR Guard Defense engine."""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from app.geo.countries import (
    COUNTRIES_CATALOGUE,
    CountryProfile,
    resolve_country,
)
from app.geo.physics import haversine_km

BgpHijackStatus = Literal["idle", "hijacked", "deflected", "evacuated"]
BgpTargetRole = Literal["guard", "exit"]
RovVerdict = Literal["valid", "invalid_origin", "invalid_length", "invalid_origin_and_length"]

DEFAULT_ROGUE_COUNTRY = "RU"


@dataclass(frozen=True)
class RoaEntry:
    node_id: str
    node_name: str
    node_kind: str
    origin_as: str
    country_code: str
    prefix: str
    max_length: int
    roa_protected: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "node_name": self.node_name,
            "node_kind": self.node_kind,
            "origin_as": self.origin_as,
            "country_code": self.country_code,
            "prefix": self.prefix,
            "max_length": self.max_length,
            "roa_protected": self.roa_protected,
        }


@dataclass
class BgpHijackState:
    active: bool = False
    status: BgpHijackStatus = "idle"
    hijack_id: str = "bgp-hijack-1"
    topology_id: str | None = None
    rogue_as: str = "AS12389"
    rogue_org: str = "Rostelecom"
    rogue_country: str = "RU"
    rogue_country_name: str = "Russia"
    rogue_lat: float = 55.7558
    rogue_lon: float = 37.6173
    target_role: BgpTargetRole = "guard"
    target_node_id: str | None = None
    target_node_name: str | None = None
    target_as: str | None = None
    target_country: str | None = None
    legitimate_prefix: str = "10.66.0.0/24"
    announced_prefix: str = "10.66.0.0/25"
    asymmetric_raptor: bool = False
    detour_added_rtt_ms: float = 0.0
    affected_link_ids: list[str] = field(default_factory=list)
    diverted_path_node_ids: list[str] = field(default_factory=list)
    asymmetric_return_node_ids: list[str] = field(default_factory=list)
    correlation_risk_alert: dict[str, Any] | None = None
    enforced_namespaces: list[str] = field(default_factory=list)
    mode: Literal["real", "simulated"] = "simulated"
    rov_verdict: RovVerdict | None = None
    rov_reason: str | None = None
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "active": self.active,
            "status": self.status,
            "hijack_id": self.hijack_id,
            "topology_id": self.topology_id,
            "rogue_as": self.rogue_as,
            "rogue_org": self.rogue_org,
            "rogue_country": self.rogue_country,
            "rogue_country_name": self.rogue_country_name,
            "rogue_lat": round(self.rogue_lat, 4),
            "rogue_lon": round(self.rogue_lon, 4),
            "target_role": self.target_role,
            "target_node_id": self.target_node_id,
            "target_node_name": self.target_node_name,
            "target_as": self.target_as,
            "target_country": self.target_country,
            "legitimate_prefix": self.legitimate_prefix,
            "announced_prefix": self.announced_prefix,
            "asymmetric_raptor": self.asymmetric_raptor,
            "detour_added_rtt_ms": round(self.detour_added_rtt_ms, 2),
            "affected_link_ids": list(self.affected_link_ids),
            "diverted_path_node_ids": list(self.diverted_path_node_ids),
            "asymmetric_return_node_ids": list(self.asymmetric_return_node_ids),
            "correlation_risk_alert": self.correlation_risk_alert,
            "enforced_namespaces": list(self.enforced_namespaces),
            "mode": self.mode,
            "rov_verdict": self.rov_verdict,
            "rov_reason": self.rov_reason,
            "updated_at": self.updated_at,
        }


@dataclass
class RpkiCounterRaptorState:
    enabled: bool = False
    rpki_rov_enabled: bool = False
    counter_raptor_enabled: bool = False
    roa_entries: list[dict[str, Any]] = field(default_factory=list)
    guard_weights: list[dict[str, Any]] = field(default_factory=list)
    deflected_announcements: list[dict[str, Any]] = field(default_factory=list)
    evacuated_circuit: dict[str, Any] | None = None
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "rpki_rov_enabled": self.rpki_rov_enabled,
            "counter_raptor_enabled": self.counter_raptor_enabled,
            "roa_entries": list(self.roa_entries),
            "guard_weights": list(self.guard_weights),
            "deflected_announcements": list(self.deflected_announcements[-8:]),
            "evacuated_circuit": self.evacuated_circuit,
            "updated_at": self.updated_at,
        }


def resolve_rogue_as_profile(
    *,
    rogue_country_code: str | None = None,
    rogue_as: str | None = None,
) -> CountryProfile:
    """Resolve a curated Country/AS profile for the BGP hijacking rogue AS."""
    if rogue_country_code:
        prof = resolve_country(rogue_country_code)
        if prof is not None:
            return prof
    if rogue_as:
        norm = rogue_as.strip().upper()
        for c in COUNTRIES_CATALOGUE:
            if c.as_number.upper() == norm:
                return c
    return resolve_country(DEFAULT_ROGUE_COUNTRY) or COUNTRIES_CATALOGUE[0]


def derive_lab_prefixes(
    *,
    lab_cidr: str,
    target_ip: str | None = None,
) -> tuple[str, str]:
    """Derive a legitimate /24 lab prefix and an unauthorized more-specific /25 (or /32) hijack prefix."""
    net = ipaddress.IPv4Network(lab_cidr, strict=False)
    if target_ip:
        ip_obj = ipaddress.IPv4Address(target_ip)
        if ip_obj in net:
            legit_len = min(24, max(net.prefixlen, 24))
            legit = ipaddress.IPv4Network(f"{ip_obj}/{legit_len}", strict=False)
            if not legit.subnet_of(net):
                legit = net
            hijack_len = min(32, legit.prefixlen + 1)
            hijack = ipaddress.IPv4Network(f"{ip_obj}/{hijack_len}", strict=False)
            return str(legit), str(hijack)
    # Fallback strictly inside lab_cidr
    legit_len = min(24, max(net.prefixlen, 24))
    legit = next(net.subnets(new_prefix=legit_len), net)
    hijack_len = min(32, legit.prefixlen + 1)
    hijack = next(legit.subnets(new_prefix=hijack_len), legit)
    return str(legit), str(hijack)


def evaluate_roa_validation(
    *,
    announced_prefix: str,
    rogue_as: str,
    roa: RoaEntry,
) -> tuple[RovVerdict, str]:
    """Perform RFC 6811 Route Origin Validation (ROV) against a relay's ROA record."""
    ann = ipaddress.IPv4Network(announced_prefix, strict=False)
    origin_mismatch = rogue_as.strip().upper() != roa.origin_as.strip().upper()
    length_exceeded = ann.prefixlen > roa.max_length

    if origin_mismatch and length_exceeded:
        return (
            "invalid_origin_and_length",
            f"RPKI ROV REJECTED {announced_prefix} from {rogue_as}: expected origin {roa.origin_as} "
            f"with maxLength /{roa.max_length} (ROA for {roa.node_name}).",
        )
    if origin_mismatch:
        return (
            "invalid_origin",
            f"RPKI ROV REJECTED {announced_prefix} from {rogue_as}: unauthorized origin AS "
            f"(ROA authorizes {roa.origin_as} for {roa.node_name}).",
        )
    if length_exceeded:
        return (
            "invalid_length",
            f"RPKI ROV REJECTED {announced_prefix} from {rogue_as}: prefix length /{ann.prefixlen} "
            f"exceeds ROA maxLength /{roa.max_length}.",
        )
    return (
        "valid",
        f"RPKI ROV VALID: {announced_prefix} matches ROA ({roa.origin_as}, maxLength /{roa.max_length}).",
    )


def build_roa_table(
    *,
    node_meta: dict[str, dict[str, Any]],
    lab_cidr: str,
    rpki_enabled: bool,
    node_ips: dict[str, str] | None = None,
) -> list[RoaEntry]:
    """Generate ROA records for every Guard, Exit, Middle, and Bridge relay in the topology."""
    entries: list[RoaEntry] = []
    net = ipaddress.IPv4Network(lab_cidr, strict=False)
    base_len = min(24, max(net.prefixlen, 24))
    for nid, meta in node_meta.items():
        kind = str(meta.get("kind", ""))
        if kind not in ("guard_relay", "middle_relay", "exit_relay", "bridge", "directory_authority"):
            continue
        ip_str = node_ips.get(nid) if node_ips else None
        legit, _more_spec = derive_lab_prefixes(lab_cidr=str(net), target_ip=ip_str)
        legit_net = ipaddress.IPv4Network(legit, strict=False)
        entries.append(
            RoaEntry(
                node_id=nid,
                node_name=str(meta.get("name", nid)),
                node_kind=kind,
                origin_as=str(meta.get("as_number", "AS64512")),
                country_code=str(meta.get("country_code", "XX")),
                prefix=str(legit_net),
                max_length=max(base_len, legit_net.prefixlen),
                roa_protected=rpki_enabled,
            )
        )
    return entries


def compute_counter_raptor_guard_weights(
    *,
    node_meta: dict[str, dict[str, Any]],
    rogue_as: str,
    rogue_country: str,
    rogue_lat: float,
    rogue_lon: float,
    rpki_enabled: bool,
    compromised_guard_id: str | None = None,
) -> list[dict[str, Any]]:
    """Compute Counter-RAPTOR AS-hijack resilience weights for every Guard relay."""
    guards = [m for m in node_meta.values() if str(m.get("kind", "")) == "guard_relay"]
    if not guards:
        return []

    raw_rows: list[dict[str, Any]] = []
    total_score = 0.0
    for g in guards:
        nid = str(g["node_id"])
        g_as = str(g.get("as_number", ""))
        g_cc = str(g.get("country_code", ""))
        g_bloc = str(g.get("jurisdiction_bloc", "non_aligned"))
        g_lat = float(g.get("lat", 0.0))
        g_lon = float(g.get("lon", 0.0))

        # Base resilience factors (Counter-RAPTOR multi-factor AS hijack resilience score 0..100)
        as_disjoint_pts = 0.0 if g_as.upper() == rogue_as.upper() else 30.0
        country_disjoint_pts = 0.0 if g_cc.upper() == rogue_country.upper() else 18.0
        roa_pts = 26.0 if rpki_enabled else 6.0
        bloc_pts = 14.0 if g_bloc == "non_aligned" else (8.0 if g_bloc == "fourteen_eyes" else 4.0)
        dist_km = haversine_km(g_lat, g_lon, rogue_lat, rogue_lon)
        topo_sep_pts = min(12.0, (dist_km / 10_000.0) * 12.0)

        resilience = as_disjoint_pts + country_disjoint_pts + roa_pts + bloc_pts + topo_sep_pts
        # Penalize a guard currently targeted by an active hijack so evacuation selects an alternate guard
        if compromised_guard_id and nid == compromised_guard_id:
            resilience = max(8.0, resilience * 0.28)
        resilience = round(min(99.5, max(5.0, resilience)), 1)
        total_score += resilience
        raw_rows.append(
            {
                "node_id": nid,
                "node_name": str(g.get("name", nid)),
                "as_number": g_as,
                "country_code": g_cc,
                "jurisdiction_bloc": g_bloc,
                "roa_protected": rpki_enabled,
                "resilience_score": resilience,
                "hijack_targeted": bool(compromised_guard_id and nid == compromised_guard_id),
            }
        )

    for row in raw_rows:
        row["selection_weight"] = (
            round(float(row["resilience_score"]) / total_score, 4) if total_score > 0 else 0.0
        )

    raw_rows.sort(key=lambda r: float(r["resilience_score"]), reverse=True)
    return raw_rows


def compute_detour_added_rtt_ms(
    *,
    src_lat: float,
    src_lon: float,
    dst_lat: float,
    dst_lon: float,
    rogue_lat: float,
    rogue_lon: float,
) -> float:
    """Compute realistic extra fiber propagation RTT (~200 km/ms) caused by BGP route detour."""
    direct_km = haversine_km(src_lat, src_lon, dst_lat, dst_lon)
    detour_km = haversine_km(src_lat, src_lon, rogue_lat, rogue_lon) + haversine_km(
        rogue_lat, rogue_lon, dst_lat, dst_lon
    )
    extra_km = max(180.0, detour_km - direct_km)
    # ~200 km/ms one-way fiber speed => ~100 km/ms round-trip fiber propagation
    return round(extra_km / 100.0, 2)
