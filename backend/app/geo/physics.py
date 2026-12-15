"""Great-circle distance, subsea fiber propagation (~200 km/ms), and orbital RTT physics (Phase 14)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

from app.geo.cables import SubmarineCable
from app.geo.satellites import OrbitalShell, SatelliteNode, pick_best_satellite

EARTH_RADIUS_KM = 6371.0
FIBER_PROPAGATION_KM_PER_MS = 200.0  # c / n_silica (~300,000 / 1.468 ≈ 204 km/ms)
TERRESTRIAL_ROUTE_FACTOR = 1.22

TransportPreference = Literal[
    "auto",
    "subsea_fiber",
    "leo_satellite",
    "meo_satellite",
    "geo_satellite",
]

ResolvedTransportMedium = Literal[
    "terrestrial_fiber",
    "subsea_fiber",
    "leo_satellite",
    "meo_satellite",
    "geo_satellite",
    "severed",
]


def haversine_km(lat_a: float, lon_a: float, lat_b: float, lon_b: float) -> float:
    """Compute great-circle distance in kilometers between two WGS84 points."""
    phi1 = math.radians(lat_a)
    phi2 = math.radians(lat_b)
    d_phi = math.radians(lat_b - lat_a)
    d_lam = math.radians(lon_b - lon_a)
    h = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(max(0.0, h))))


def _cable_corridor_distance_km(
    lat_a: float,
    lon_a: float,
    lat_b: float,
    lon_b: float,
    cable: SubmarineCable,
) -> float:
    """Compute realistic route distance via nearest landing stations of `cable`."""
    if not cable.landing_stations:
        return haversine_km(lat_a, lon_a, lat_b, lon_b) * TERRESTRIAL_ROUTE_FACTOR
    ls_a = min(cable.landing_stations, key=lambda ls: haversine_km(lat_a, lon_a, ls.lat, ls.lon))
    ls_b = min(cable.landing_stations, key=lambda ls: haversine_km(lat_b, lon_b, ls.lat, ls.lon))
    access_a = haversine_km(lat_a, lon_a, ls_a.lat, ls_a.lon) * TERRESTRIAL_ROUTE_FACTOR
    access_b = haversine_km(lat_b, lon_b, ls_b.lat, ls_b.lon) * TERRESTRIAL_ROUTE_FACTOR
    if ls_a.name == ls_b.name:
        return haversine_km(lat_a, lon_a, lat_b, lon_b) * TERRESTRIAL_ROUTE_FACTOR
    subsea_leg = haversine_km(ls_a.lat, ls_a.lon, ls_b.lat, ls_b.lon) * 1.15
    return access_a + subsea_leg + access_b


def select_best_cable_for_pair(
    lat_a: float,
    lon_a: float,
    lat_b: float,
    lon_b: float,
    cables: dict[str, SubmarineCable],
    *,
    only_operational: bool = True,
) -> tuple[SubmarineCable | None, float]:
    """Find the best submarine cable connecting two intercontinental endpoints."""
    direct_km = haversine_km(lat_a, lon_a, lat_b, lon_b)
    if direct_km < 1200.0:
        return None, direct_km * TERRESTRIAL_ROUTE_FACTOR

    best_cable: SubmarineCable | None = None
    best_dist = float("inf")
    for cable in cables.values():
        if only_operational and cable.status != "operational":
            continue
        if len(cable.landing_stations) < 2:
            continue
        ls_a = min(cable.landing_stations, key=lambda ls: haversine_km(lat_a, lon_a, ls.lat, ls.lon))
        ls_b = min(cable.landing_stations, key=lambda ls: haversine_km(lat_b, lon_b, ls.lat, ls.lon))
        if ls_a.name == ls_b.name:
            continue
        dist_a = haversine_km(lat_a, lon_a, ls_a.lat, ls_a.lon)
        dist_b = haversine_km(lat_b, lon_b, ls_b.lat, ls_b.lon)
        # Only bind to a cable if both endpoints are within reasonable terrestrial backhaul of its landings
        if dist_a > 4200.0 or dist_b > 4200.0:
            continue
        total_km = _cable_corridor_distance_km(lat_a, lon_a, lat_b, lon_b, cable)
        if total_km < best_dist and total_km <= direct_km * 2.15 + 1200.0:
            best_dist = total_km
            best_cable = cable

    return best_cable, best_dist if best_cable is not None else direct_km * TERRESTRIAL_ROUTE_FACTOR


@dataclass(frozen=True)
class LinkPhysicsResult:
    great_circle_km: float
    corridor_km: float
    transport_medium: ResolvedTransportMedium
    cable_id: str | None
    cable_name: str | None
    satellite_id: str | None
    satellite_name: str | None
    satellite_shell: OrbitalShell | None
    rtt_ms: float
    jitter_ms: float
    loss_pct: float
    failover_active: bool
    failover_reason: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "great_circle_km": round(self.great_circle_km, 1),
            "corridor_km": round(self.corridor_km, 1),
            "transport_medium": self.transport_medium,
            "cable_id": self.cable_id,
            "cable_name": self.cable_name,
            "satellite_id": self.satellite_id,
            "satellite_name": self.satellite_name,
            "satellite_shell": self.satellite_shell,
            "rtt_ms": round(self.rtt_ms, 2),
            "jitter_ms": round(self.jitter_ms, 2),
            "loss_pct": round(self.loss_pct, 2),
            "failover_active": self.failover_active,
            "failover_reason": self.failover_reason,
        }


def compute_link_physics(
    *,
    lat_a: float,
    lon_a: float,
    lat_b: float,
    lon_b: float,
    cables: dict[str, SubmarineCable],
    satellites: dict[str, SatelliteNode],
    transport_pref: TransportPreference = "auto",
) -> LinkPhysicsResult:
    """Resolve physical transport medium, subsea cable / orbital satellite, RTT (~200 km/ms), and jitter."""
    direct_km = haversine_km(lat_a, lon_a, lat_b, lon_b)

    # Explicit orbital transport preference
    if transport_pref in ("leo_satellite", "meo_satellite", "geo_satellite"):
        shell_map: dict[str, OrbitalShell] = {
            "leo_satellite": "LEO",
            "meo_satellite": "MEO",
            "geo_satellite": "GEO",
        }
        pref_shell = shell_map[transport_pref]
        sat = pick_best_satellite(satellites, lat_a, lon_a, lat_b, lon_b, preferred_shell=pref_shell)
        if sat is not None and sat.shell == pref_shell:
            isl_extra = (direct_km / 300.0) if (sat.shell == "LEO" and direct_km > 2500.0) else 0.0
            rtt = sat.rtt_ms + isl_extra
            medium_map: dict[OrbitalShell, ResolvedTransportMedium] = {
                "LEO": "leo_satellite",
                "MEO": "meo_satellite",
                "GEO": "geo_satellite",
            }
            return LinkPhysicsResult(
                great_circle_km=direct_km,
                corridor_km=direct_km + sat.altitude_km * 2.0,
                transport_medium=medium_map[sat.shell],
                cable_id=None,
                cable_name=None,
                satellite_id=sat.id,
                satellite_name=sat.name,
                satellite_shell=sat.shell,
                rtt_ms=rtt,
                jitter_ms=sat.handover_jitter_ms,
                loss_pct=0.0,
                failover_active=False,
                failover_reason=None,
            )
        # Preferred orbital shell offline -> failover to any other operational shell or subsea fiber
        fallback_sat = pick_best_satellite(satellites, lat_a, lon_a, lat_b, lon_b)
        if fallback_sat is not None:
            isl_extra = (direct_km / 300.0) if (fallback_sat.shell == "LEO" and direct_km > 2500.0) else 0.0
            medium_map = {
                "LEO": "leo_satellite",
                "MEO": "meo_satellite",
                "GEO": "geo_satellite",
            }
            return LinkPhysicsResult(
                great_circle_km=direct_km,
                corridor_km=direct_km + fallback_sat.altitude_km * 2.0,
                transport_medium=medium_map[fallback_sat.shell],
                cable_id=None,
                cable_name=None,
                satellite_id=fallback_sat.id,
                satellite_name=fallback_sat.name,
                satellite_shell=fallback_sat.shell,
                rtt_ms=fallback_sat.rtt_ms + isl_extra,
                jitter_ms=fallback_sat.handover_jitter_ms,
                loss_pct=0.0,
                failover_active=True,
                failover_reason=(
                    f"{pref_shell} shell offline; failed over to {fallback_sat.name} ({fallback_sat.shell})."
                ),
            )
        # Try falling back to fiber if all satellites offline
        cable, corr_km = select_best_cable_for_pair(lat_a, lon_a, lat_b, lon_b, cables, only_operational=True)
        if cable is not None or direct_km < 2500.0:
            rtt_ms = max(2.0, (corr_km / FIBER_PROPAGATION_KM_PER_MS) * 2.0)
            jitter_ms = max(0.8, round(rtt_ms * 0.04, 2))
            return LinkPhysicsResult(
                great_circle_km=direct_km,
                corridor_km=corr_km,
                transport_medium="subsea_fiber" if cable else "terrestrial_fiber",
                cable_id=cable.id if cable else None,
                cable_name=cable.name if cable else None,
                satellite_id=None,
                satellite_name=None,
                satellite_shell=None,
                rtt_ms=rtt_ms,
                jitter_ms=jitter_ms,
                loss_pct=0.0,
                failover_active=True,
                failover_reason=(
                    "All satellites offline; failed over to "
                    f"{'subsea ' + cable.name if cable else 'terrestrial fiber'}."
                ),
            )
        return LinkPhysicsResult(
            great_circle_km=direct_km,
            corridor_km=direct_km,
            transport_medium="severed",
            cable_id=None,
            cable_name=None,
            satellite_id=None,
            satellite_name=None,
            satellite_shell=None,
            rtt_ms=0.0,
            jitter_ms=0.0,
            loss_pct=100.0,
            failover_active=True,
            failover_reason="All orbital shells and subsea cables severed.",
        )

    # Fiber / Auto transport resolution
    # Check primary cable (including severed) to detect whether a primary corridor was cut
    primary_cable, primary_km = select_best_cable_for_pair(
        lat_a, lon_a, lat_b, lon_b, cables, only_operational=False
    )
    active_cable, active_km = select_best_cable_for_pair(
        lat_a, lon_a, lat_b, lon_b, cables, only_operational=True
    )

    if primary_cable is not None and primary_cable.status == "severed":
        # Primary subsea cable is severed!
        if active_cable is not None:
            rtt_ms = max(4.0, (active_km / FIBER_PROPAGATION_KM_PER_MS) * 2.0)
            jitter_ms = max(1.0, round(rtt_ms * 0.045, 2))
            return LinkPhysicsResult(
                great_circle_km=direct_km,
                corridor_km=active_km,
                transport_medium="subsea_fiber",
                cable_id=active_cable.id,
                cable_name=active_cable.name,
                satellite_id=None,
                satellite_name=None,
                satellite_shell=None,
                rtt_ms=rtt_ms,
                jitter_ms=jitter_ms,
                loss_pct=0.0,
                failover_active=True,
                failover_reason=(
                    f"Primary cable {primary_cable.name} severed; rerouted via {active_cable.name}."
                ),
            )
        # All cables in corridor severed -> failover to active satellite unless strictly pinned to fiber
        if transport_pref != "subsea_fiber":
            sat = pick_best_satellite(satellites, lat_a, lon_a, lat_b, lon_b)
            if sat is not None:
                isl_extra = (direct_km / 300.0) if (sat.shell == "LEO" and direct_km > 2500.0) else 0.0
                medium_map = {
                    "LEO": "leo_satellite",
                    "MEO": "meo_satellite",
                    "GEO": "geo_satellite",
                }
                return LinkPhysicsResult(
                    great_circle_km=direct_km,
                    corridor_km=direct_km + sat.altitude_km * 2.0,
                    transport_medium=medium_map[sat.shell],
                    cable_id=None,
                    cable_name=None,
                    satellite_id=sat.id,
                    satellite_name=sat.name,
                    satellite_shell=sat.shell,
                    rtt_ms=sat.rtt_ms + isl_extra,
                    jitter_ms=sat.handover_jitter_ms,
                    loss_pct=0.0,
                    failover_active=True,
                    failover_reason=(
                        f"Corridor cable {primary_cable.name} severed; "
                        f"orbital failover via {sat.name} ({sat.shell})."
                    ),
                )
        # Total blackout on this corridor (100% packet loss)
        return LinkPhysicsResult(
            great_circle_km=direct_km,
            corridor_km=primary_km,
            transport_medium="severed",
            cable_id=primary_cable.id,
            cable_name=primary_cable.name,
            satellite_id=None,
            satellite_name=None,
            satellite_shell=None,
            rtt_ms=0.0,
            jitter_ms=0.0,
            loss_pct=100.0,
            failover_active=True,
            failover_reason=f"Cable {primary_cable.name} severed with no alternate subsea or satellite path.",
        )

    if active_cable is not None:
        rtt_ms = max(4.0, (active_km / FIBER_PROPAGATION_KM_PER_MS) * 2.0)
        jitter_ms = max(0.8, round(rtt_ms * 0.04, 2))
        return LinkPhysicsResult(
            great_circle_km=direct_km,
            corridor_km=active_km,
            transport_medium="subsea_fiber",
            cable_id=active_cable.id,
            cable_name=active_cable.name,
            satellite_id=None,
            satellite_name=None,
            satellite_shell=None,
            rtt_ms=rtt_ms,
            jitter_ms=jitter_ms,
            loss_pct=0.0,
            failover_active=False,
            failover_reason=None,
        )

    # Terrestrial fiber path
    corr_km = direct_km * TERRESTRIAL_ROUTE_FACTOR
    rtt_ms = max(1.5, (corr_km / FIBER_PROPAGATION_KM_PER_MS) * 2.0)
    jitter_ms = max(0.5, round(rtt_ms * 0.04, 2))
    return LinkPhysicsResult(
        great_circle_km=direct_km,
        corridor_km=corr_km,
        transport_medium="terrestrial_fiber",
        cable_id=None,
        cable_name=None,
        satellite_id=None,
        satellite_name=None,
        satellite_shell=None,
        rtt_ms=rtt_ms,
        jitter_ms=jitter_ms,
        loss_pct=0.0,
        failover_active=False,
        failover_reason=None,
    )
