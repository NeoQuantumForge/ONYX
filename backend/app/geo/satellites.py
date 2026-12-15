"""Authoritative LEO / MEO / GEO Orbital Satellite Constellation catalogue (Phase 14)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

OrbitalShell = Literal["LEO", "MEO", "GEO"]
SatelliteStatus = Literal["operational", "offline"]


@dataclass
class SatelliteNode:
    id: str
    name: str
    shell: OrbitalShell
    altitude_km: float
    inclination_deg: float
    base_lon_deg: float
    base_lat_deg: float
    orbital_speed_deg_s: float
    rtt_ms: float
    handover_jitter_ms: float
    coverage_radius_deg: float
    status: SatelliteStatus = "operational"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "shell": self.shell,
            "altitude_km": self.altitude_km,
            "inclination_deg": self.inclination_deg,
            "base_lon_deg": self.base_lon_deg,
            "base_lat_deg": self.base_lat_deg,
            "orbital_speed_deg_s": self.orbital_speed_deg_s,
            "rtt_ms": self.rtt_ms,
            "handover_jitter_ms": self.handover_jitter_ms,
            "coverage_radius_deg": self.coverage_radius_deg,
            "status": self.status,
        }


def build_default_satellites() -> list[SatelliteNode]:
    """Return 13 interactive satellites across LEO (25-45 ms), MEO (120-150 ms), and GEO (550-600 ms)."""
    return [
        # LEO Shell (550-1,150 km; 25-45 ms RTT + handover jitter)
        SatelliteNode(
            "leo-atlantic-1", "ONYX-LEO Atlantic-1", "LEO", 550.0, 53.0, -40.0, 42.0, 4.8, 32.0, 5.2, 55.0
        ),
        SatelliteNode(
            "leo-europe-2", "ONYX-LEO Europe-2", "LEO", 575.0, 53.0, 12.0, 48.0, 4.7, 29.0, 4.8, 55.0
        ),
        SatelliteNode(
            "leo-eurasia-3", "ONYX-LEO Eurasia-3", "LEO", 620.0, 55.0, 66.0, 32.0, 4.5, 36.0, 5.8, 55.0
        ),
        SatelliteNode(
            "leo-pacific-4", "ONYX-LEO Pacific-4", "LEO", 680.0, 53.0, 145.0, 34.0, 4.3, 41.0, 6.4, 58.0
        ),
        SatelliteNode(
            "leo-americas-5", "ONYX-LEO Americas-5", "LEO", 560.0, 53.0, -95.0, 22.0, 4.8, 34.0, 5.4, 55.0
        ),
        SatelliteNode(
            "leo-south-6", "ONYX-LEO Southern-6", "LEO", 710.0, 55.0, 20.0, -24.0, 4.2, 43.0, 6.8, 60.0
        ),
        # MEO Shell (8,062-10,355 km; 120-150 ms RTT + jitter)
        SatelliteNode(
            "meo-amer-1", "ONYX-MEO Americas", "MEO", 8062.0, 12.0, -75.0, 6.0, 1.4, 128.0, 7.5, 95.0
        ),
        SatelliteNode("meo-emea-2", "ONYX-MEO EMEA", "MEO", 8062.0, 12.0, 18.0, 12.0, 1.4, 134.0, 8.0, 95.0),
        SatelliteNode(
            "meo-indo-3", "ONYX-MEO Indo-Asia", "MEO", 8500.0, 15.0, 82.0, 8.0, 1.3, 142.0, 8.5, 95.0
        ),
        SatelliteNode(
            "meo-pac-4", "ONYX-MEO Pacific", "MEO", 9200.0, 15.0, 162.0, -6.0, 1.2, 148.0, 9.0, 98.0
        ),
        # GEO Shell (35,786 km geostationary; 550-600 ms RTT + jitter)
        SatelliteNode(
            "geo-atl-30w", "ONYX-GEO Atlantic 30W", "GEO", 35786.0, 0.0, -30.0, 0.0, 0.0, 562.0, 13.0, 150.0
        ),
        SatelliteNode(
            "geo-ind-65e", "ONYX-GEO Indian 65E", "GEO", 35786.0, 0.0, 65.0, 0.0, 0.0, 578.0, 14.5, 150.0
        ),
        SatelliteNode(
            "geo-pac-165e", "ONYX-GEO Pacific 165E", "GEO", 35786.0, 0.0, 165.0, 0.0, 0.0, 592.0, 15.0, 150.0
        ),
    ]


SATELLITES_BY_ID: dict[str, SatelliteNode] = {s.id: s for s in build_default_satellites()}


def pick_best_satellite(
    satellites: dict[str, SatelliteNode],
    lat_a: float,
    lon_a: float,
    lat_b: float | None = None,
    lon_b: float | None = None,
    *,
    preferred_shell: OrbitalShell | None = None,
) -> SatelliteNode | None:
    """Select the lowest-latency operational satellite closest to the endpoint(s)."""
    operational = [s for s in satellites.values() if s.status == "operational"]
    if not operational:
        return None
    if preferred_shell is not None:
        shell_candidates = [s for s in operational if s.shell == preferred_shell]
        if shell_candidates:
            operational = shell_candidates

    target_lat = lat_a if lat_b is None else (lat_a + lat_b) / 2.0
    if lon_b is None:
        target_lon = lon_a
    else:
        dlon = lon_b - lon_a
        if abs(dlon) > 180.0:
            target_lon = ((lon_a + lon_b + 360.0) / 2.0) % 360.0
            if target_lon > 180.0:
                target_lon -= 360.0
        else:
            target_lon = (lon_a + lon_b) / 2.0

    shell_rank = {"LEO": 0, "MEO": 1, "GEO": 2}

    def _score(sat: SatelliteNode) -> tuple[int, float]:
        dlon_s = abs(sat.base_lon_deg - target_lon)
        dlon_s = min(dlon_s, 360.0 - dlon_s)
        dlat_s = abs(sat.base_lat_deg - target_lat)
        angular = dlon_s + dlat_s * 1.15
        return (shell_rank[sat.shell], angular)

    return min(operational, key=_score)
