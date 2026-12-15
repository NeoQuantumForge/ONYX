"""Authoritative offline Submarine Cable & Landing Station catalogue (Phase 14)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

CableStatus = Literal["operational", "severed"]
CorridorId = Literal[
    "transatlantic",
    "eurasia",
    "transpacific",
    "indo_pacific",
    "south_atlantic",
    "africa_europe",
]


@dataclass(frozen=True)
class LandingStation:
    name: str
    country_code: str
    lat: float
    lon: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "country_code": self.country_code,
            "lat": self.lat,
            "lon": self.lon,
        }


@dataclass
class SubmarineCable:
    id: str
    name: str
    corridor: CorridorId
    length_km: float
    base_rtt_ms: float
    capacity_tbps: float
    landing_stations: list[LandingStation]
    # GeoJSON [lon, lat] waypoints along ocean floor
    waypoints: list[tuple[float, float]]
    status: CableStatus = "operational"
    regions: list[str] = field(default_factory=list)

    @property
    def midpoint(self) -> tuple[float, float]:
        """Return (lat, lon) midpoint along cable waypoints for camera focus / break marker."""
        mid = self.waypoints[len(self.waypoints) // 2]
        return (mid[1], mid[0])

    @property
    def country_codes(self) -> set[str]:
        return {ls.country_code for ls in self.landing_stations}

    def to_dict(self) -> dict[str, Any]:
        lat_mid, lon_mid = self.midpoint
        return {
            "id": self.id,
            "name": self.name,
            "corridor": self.corridor,
            "length_km": self.length_km,
            "base_rtt_ms": self.base_rtt_ms,
            "capacity_tbps": self.capacity_tbps,
            "status": self.status,
            "midpoint": {"lat": lat_mid, "lon": lon_mid},
            "landing_stations": [ls.to_dict() for ls in self.landing_stations],
            "waypoints": [[lon, lat] for lon, lat in self.waypoints],
            "regions": list(self.regions),
        }


def build_default_cables() -> list[SubmarineCable]:
    """Construct fresh mutable SubmarineCable instances for the offline geo-infrastructure engine."""
    return [
        SubmarineCable(
            id="marea",
            name="MAREA",
            corridor="transatlantic",
            length_km=6605.0,
            base_rtt_ms=66.1,
            capacity_tbps=200.0,
            landing_stations=[
                LandingStation("Virginia Beach", "US", 36.8529, -75.9780),
                LandingStation("Sopelana (Bilbao)", "ES", 43.3814, -2.9822),
            ],
            waypoints=[
                (-75.98, 36.85),
                (-66.0, 38.2),
                (-52.0, 40.5),
                (-38.0, 41.8),
                (-24.0, 42.6),
                (-12.0, 43.1),
                (-2.98, 43.38),
            ],
            regions=["North America", "Europe"],
        ),
        SubmarineCable(
            id="grace-hopper",
            name="Grace Hopper",
            corridor="transatlantic",
            length_km=7190.0,
            base_rtt_ms=71.9,
            capacity_tbps=340.0,
            landing_stations=[
                LandingStation("Bellport (NY)", "US", 40.7562, -72.9393),
                LandingStation("Bude", "GB", 50.8266, -4.5437),
                LandingStation("Bilbao", "ES", 43.3814, -2.9822),
            ],
            waypoints=[
                (-72.94, 40.76),
                (-60.0, 43.8),
                (-46.0, 46.8),
                (-31.0, 49.0),
                (-17.0, 50.4),
                (-4.54, 50.83),
            ],
            regions=["North America", "Europe"],
        ),
        SubmarineCable(
            id="dunant",
            name="Dunant",
            corridor="transatlantic",
            length_km=6400.0,
            base_rtt_ms=64.0,
            capacity_tbps=250.0,
            landing_stations=[
                LandingStation("Virginia Beach", "US", 36.8529, -75.9780),
                LandingStation("Saint-Hilaire-de-Riez", "FR", 46.7212, -1.9462),
            ],
            waypoints=[
                (-75.98, 36.85),
                (-62.0, 39.5),
                (-47.0, 42.6),
                (-31.0, 44.8),
                (-15.0, 46.2),
                (-1.95, 46.72),
            ],
            regions=["North America", "Europe"],
        ),
        SubmarineCable(
            id="tat-14",
            name="TAT-14 North Atlantic",
            corridor="transatlantic",
            length_km=7450.0,
            base_rtt_ms=74.5,
            capacity_tbps=120.0,
            landing_stations=[
                LandingStation("Manasquan (NJ)", "US", 40.1251, -74.0468),
                LandingStation("Bude", "GB", 50.8266, -4.5437),
                LandingStation("Katwijk", "NL", 52.2033, 4.3983),
                LandingStation("Norden", "DE", 53.5967, 7.2044),
            ],
            waypoints=[
                (-74.05, 40.13),
                (-58.0, 45.2),
                (-40.0, 49.4),
                (-22.0, 51.4),
                (-4.54, 50.83),
                (1.5, 51.2),
                (4.40, 52.20),
                (7.20, 53.60),
            ],
            regions=["North America", "Europe"],
        ),
        SubmarineCable(
            id="seamewe-5",
            name="SEA-ME-WE 5",
            corridor="eurasia",
            length_km=20000.0,
            base_rtt_ms=178.0,
            capacity_tbps=36.0,
            landing_stations=[
                LandingStation("Marseille", "FR", 43.2965, 5.3698),
                LandingStation("Alexandria", "EG", 31.2001, 29.9187),
                LandingStation("Fujairah", "AE", 25.1288, 56.3265),
                LandingStation("Karachi", "PK", 24.8607, 67.0011),
                LandingStation("Mumbai", "IN", 19.0760, 72.8777),
                LandingStation("Tuas", "SG", 1.3200, 103.6400),
            ],
            waypoints=[
                (5.37, 43.30),
                (14.0, 36.2),
                (29.92, 31.20),
                (34.5, 27.0),
                (43.2, 12.8),
                (56.33, 25.13),
                (67.00, 24.86),
                (72.88, 19.08),
                (79.0, 6.0),
                (94.0, 5.2),
                (103.64, 1.32),
            ],
            regions=["Europe", "North Africa", "Middle East", "South Asia", "Southeast Asia"],
        ),
        SubmarineCable(
            id="seamewe-6",
            name="SEA-ME-WE 6",
            corridor="eurasia",
            length_km=19200.0,
            base_rtt_ms=172.0,
            capacity_tbps=126.0,
            landing_stations=[
                LandingStation("Marseille", "FR", 43.2965, 5.3698),
                LandingStation("Alexandria", "EG", 31.2001, 29.9187),
                LandingStation("Jeddah", "SA", 21.4858, 39.1925),
                LandingStation("Karachi", "PK", 24.8607, 67.0011),
                LandingStation("Mumbai", "IN", 19.0760, 72.8777),
                LandingStation("Tuas", "SG", 1.3200, 103.6400),
            ],
            waypoints=[
                (5.37, 43.30),
                (16.5, 35.0),
                (29.92, 31.20),
                (39.19, 21.49),
                (43.4, 12.6),
                (58.0, 19.5),
                (67.00, 24.86),
                (72.88, 19.08),
                (81.0, 5.0),
                (96.0, 4.8),
                (103.64, 1.32),
            ],
            regions=["Europe", "North Africa", "Middle East", "South Asia", "Southeast Asia"],
        ),
        SubmarineCable(
            id="peace-cable",
            name="PEACE Cable",
            corridor="eurasia",
            length_km=15000.0,
            base_rtt_ms=142.0,
            capacity_tbps=192.0,
            landing_stations=[
                LandingStation("Marseille", "FR", 43.2965, 5.3698),
                LandingStation("Abu Talat", "EG", 31.0700, 29.7000),
                LandingStation("Karachi", "PK", 24.8607, 67.0011),
                LandingStation("Mombasa", "KE", -4.0435, 39.6682),
                LandingStation("Singapore", "SG", 1.3521, 103.8198),
            ],
            waypoints=[
                (5.37, 43.30),
                (18.0, 34.0),
                (29.70, 31.07),
                (38.5, 22.0),
                (44.0, 12.2),
                (52.0, 14.0),
                (67.00, 24.86),
                (75.0, 10.0),
                (92.0, 4.0),
                (103.82, 1.35),
            ],
            regions=["Europe", "North Africa", "South Asia", "East Africa", "Southeast Asia"],
        ),
        SubmarineCable(
            id="aae-1",
            name="AAE-1 (Asia-Africa-Europe)",
            corridor="eurasia",
            length_km=25000.0,
            base_rtt_ms=196.0,
            capacity_tbps=40.0,
            landing_stations=[
                LandingStation("Marseille", "FR", 43.2965, 5.3698),
                LandingStation("Bari", "IT", 41.1171, 16.8719),
                LandingStation("Zafarana", "EG", 29.1100, 32.6500),
                LandingStation("Fujairah", "AE", 25.1288, 56.3265),
                LandingStation("Karachi", "PK", 24.8607, 67.0011),
                LandingStation("Mumbai", "IN", 19.0760, 72.8777),
                LandingStation("Changi", "SG", 1.3644, 103.9915),
            ],
            waypoints=[
                (5.37, 43.30),
                (16.87, 41.12),
                (24.0, 34.5),
                (32.65, 29.11),
                (43.5, 13.0),
                (56.33, 25.13),
                (67.00, 24.86),
                (72.88, 19.08),
                (86.0, 6.2),
                (103.99, 1.36),
            ],
            regions=["Europe", "North Africa", "Middle East", "South Asia", "Southeast Asia"],
        ),
        SubmarineCable(
            id="faster",
            name="FASTER",
            corridor="transpacific",
            length_km=9000.0,
            base_rtt_ms=90.0,
            capacity_tbps=60.0,
            landing_stations=[
                LandingStation("Bandon (OR)", "US", 43.1190, -124.4084),
                LandingStation("Chikura", "JP", 34.9760, 139.9560),
                LandingStation("Tanshui", "TW", 25.1695, 121.4408),
            ],
            waypoints=[
                (-124.41, 43.12),
                (-140.0, 44.5),
                (-160.0, 43.2),
                (-178.0, 41.0),
                (165.0, 38.8),
                (150.0, 36.6),
                (139.96, 34.98),
                (121.44, 25.17),
            ],
            regions=["North America", "East Asia"],
        ),
        SubmarineCable(
            id="unity",
            name="Unity Trans-Pacific",
            corridor="transpacific",
            length_km=9620.0,
            base_rtt_ms=96.2,
            capacity_tbps=7.68,
            landing_stations=[
                LandingStation("Redondo Beach (CA)", "US", 33.8492, -118.3884),
                LandingStation("Chikura", "JP", 34.9760, 139.9560),
            ],
            waypoints=[
                (-118.39, 33.85),
                (-136.0, 36.2),
                (-158.0, 37.5),
                (-178.0, 37.0),
                (164.0, 36.0),
                (149.0, 35.4),
                (139.96, 34.98),
            ],
            regions=["North America", "East Asia"],
        ),
        SubmarineCable(
            id="apg",
            name="APG (Asia Pacific Gateway)",
            corridor="indo_pacific",
            length_km=10400.0,
            base_rtt_ms=72.0,
            capacity_tbps=54.8,
            landing_stations=[
                LandingStation("Shima", "JP", 34.3360, 136.8300),
                LandingStation("Busan", "KR", 35.1796, 129.0756),
                LandingStation("Toucheng", "TW", 24.8590, 121.8230),
                LandingStation("Tanah Merah", "SG", 1.3180, 103.9890),
            ],
            waypoints=[
                (136.83, 34.34),
                (129.08, 35.18),
                (125.0, 30.0),
                (121.82, 24.86),
                (114.5, 16.0),
                (108.0, 7.5),
                (103.99, 1.32),
            ],
            regions=["East Asia", "Southeast Asia"],
        ),
        SubmarineCable(
            id="ellalink",
            name="EllaLink",
            corridor="south_atlantic",
            length_km=6000.0,
            base_rtt_ms=60.0,
            capacity_tbps=100.0,
            landing_stations=[
                LandingStation("Sines", "PT", 37.9562, -8.8698),
                LandingStation("Fortaleza", "BR", -3.7172, -38.5433),
            ],
            waypoints=[
                (-8.87, 37.96),
                (-16.0, 29.0),
                (-23.0, 18.0),
                (-30.0, 7.0),
                (-38.54, -3.72),
            ],
            regions=["Europe", "South America"],
        ),
        SubmarineCable(
            id="2africa-west",
            name="2Africa West",
            corridor="africa_europe",
            length_km=13500.0,
            base_rtt_ms=135.0,
            capacity_tbps=180.0,
            landing_stations=[
                LandingStation("Bude", "GB", 50.8266, -4.5437),
                LandingStation("Carcavelos", "PT", 38.6800, -9.3300),
                LandingStation("Lagos", "NG", 6.5244, 3.3792),
                LandingStation("Cape Town", "ZA", -33.9249, 18.4241),
            ],
            waypoints=[
                (-4.54, 50.83),
                (-9.33, 38.68),
                (-16.5, 22.0),
                (-17.8, 12.0),
                (-6.0, 3.0),
                (3.38, 6.52),
                (8.5, -8.0),
                (12.5, -22.0),
                (18.42, -33.92),
            ],
            regions=["Europe", "West Africa", "Southern Africa"],
        ),
        SubmarineCable(
            id="southern-cross",
            name="Southern Cross NEXT",
            corridor="transpacific",
            length_km=15840.0,
            base_rtt_ms=148.0,
            capacity_tbps=72.0,
            landing_stations=[
                LandingStation("Hermosa Beach (CA)", "US", 33.8622, -118.3995),
                LandingStation("Auckland", "NZ", -36.8485, 174.7633),
                LandingStation("Sydney", "AU", -33.8688, 151.2093),
            ],
            waypoints=[
                (-118.40, 33.86),
                (-138.0, 16.0),
                (-158.0, -4.0),
                (-174.0, -21.0),
                (174.76, -36.85),
                (163.0, -35.8),
                (151.21, -33.87),
            ],
            regions=["North America", "Oceania"],
        ),
    ]


SUBMARINE_CABLES_BY_ID: dict[str, SubmarineCable] = {c.id: c for c in build_default_cables()}


def export_submarine_cables_geojson() -> dict[str, Any]:
    """Export all submarine cables and coastal landing stations as a standard GeoJSON FeatureCollection."""
    features: list[dict[str, Any]] = []
    for cable in build_default_cables():
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "feature_kind": "submarine_cable",
                    "id": cable.id,
                    "name": cable.name,
                    "corridor": cable.corridor,
                    "length_km": cable.length_km,
                    "base_rtt_ms": cable.base_rtt_ms,
                    "capacity_tbps": cable.capacity_tbps,
                },
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[lon, lat] for lon, lat in cable.waypoints],
                },
            }
        )
        for ls in cable.landing_stations:
            features.append(
                {
                    "type": "Feature",
                    "properties": {
                        "feature_kind": "landing_station",
                        "cable_id": cable.id,
                        "name": ls.name,
                        "country_code": ls.country_code,
                    },
                    "geometry": {
                        "type": "Point",
                        "coordinates": [ls.lon, ls.lat],
                    },
                }
            )
    return {"type": "FeatureCollection", "features": features}
