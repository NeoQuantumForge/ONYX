"""Phase 14 Geo-Infrastructure, Subsea Cables, Satellites, Censorship & Conflux engine."""

from app.geo.cables import SUBMARINE_CABLES_BY_ID, build_default_cables, export_submarine_cables_geojson
from app.geo.countries import COUNTRIES_BY_CODE, COUNTRIES_CATALOGUE, evaluate_path_jurisdiction_risk
from app.geo.physics import compute_link_physics, haversine_km
from app.geo.satellites import SATELLITES_BY_ID, build_default_satellites
from app.geo.service import GeoInfrastructureService

__all__ = [
    "COUNTRIES_BY_CODE",
    "COUNTRIES_CATALOGUE",
    "SATELLITES_BY_ID",
    "SUBMARINE_CABLES_BY_ID",
    "GeoInfrastructureService",
    "build_default_cables",
    "build_default_satellites",
    "compute_link_physics",
    "evaluate_path_jurisdiction_risk",
    "export_submarine_cables_geojson",
    "haversine_km",
]
