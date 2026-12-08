"""ONYX visualization projections for Globe Mode and Event Timeline."""

from app.visualization.globe import (
    GLOBE_RADIUS,
    GlobeProjectedArc,
    GlobeProjectedNode,
    GlobeProjection,
    cartesian_to_lat_lon,
    compute_arc_apex_altitude,
    deterministic_illustrative_geo,
    great_circle_distance_rad,
    lat_lon_to_cartesian,
    project_topology_for_globe,
    resolve_node_geo,
)

__all__ = [
    "GLOBE_RADIUS",
    "GlobeProjectedArc",
    "GlobeProjectedNode",
    "GlobeProjection",
    "cartesian_to_lat_lon",
    "compute_arc_apex_altitude",
    "deterministic_illustrative_geo",
    "great_circle_distance_rad",
    "lat_lon_to_cartesian",
    "project_topology_for_globe",
    "resolve_node_geo",
]
