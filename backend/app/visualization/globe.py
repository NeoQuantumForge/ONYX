"""Geodesic projection and topology-to-globe layout utilities (NETWORK_MODEL.md §1.2)."""

from __future__ import annotations

import hashlib
import math
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.network.nodes import GeoPosition, NodeModel
from app.network.topology import TopologyModel
from app.protocols.registry import Execution, NodeKind

GLOBE_RADIUS = 1.0


def lat_lon_to_cartesian(lat: float, lon: float, radius: float = GLOBE_RADIUS) -> tuple[float, float, float]:
    """Convert geographic (lat, lon) degrees to right-handed Three.js XYZ coordinates.

    Matches Three.js `SphereGeometry` equirectangular UV mapping natively:
      - lat = +90° -> (0, +r, 0)  [North Pole]
      - lat =   0°, lon =   0° -> (+r, 0, 0)  [Prime Meridian / Equator]
      - lat =   0°, lon = +90° -> (0, 0, -r)  [90° East]
      - lat =   0°, lon = -90° -> (0, 0, +r)  [90° West]
    """
    if radius <= 0:
        raise ValueError("radius must be positive")
    clamped_lat = max(-90.0, min(90.0, float(lat)))
    clamped_lon = max(-180.0, min(180.0, float(lon)))
    theta = math.radians(90.0 - clamped_lat)
    phi = math.radians(clamped_lon + 180.0)
    sin_theta = math.sin(theta)
    x = -radius * sin_theta * math.cos(phi)
    y = radius * math.cos(theta)
    z = radius * sin_theta * math.sin(phi)
    return (x, y, z)


def cartesian_to_lat_lon(x: float, y: float, z: float) -> tuple[float, float]:
    """Invert Three.js spherical XYZ coordinates back to (lat, lon) degrees."""
    radius = math.sqrt(x * x + y * y + z * z)
    if radius <= 1e-12:
        return (0.0, 0.0)
    sin_lat = max(-1.0, min(1.0, y / radius))
    lat = math.degrees(math.asin(sin_lat))
    if abs(x) <= 1e-12 and abs(z) <= 1e-12:
        return (lat, 0.0)
    phi = math.atan2(z, -x)
    if phi < 0.0:
        phi += 2.0 * math.pi
    lon = math.degrees(phi) - 180.0
    if lon > 180.0:
        lon -= 360.0
    elif lon < -180.0:
        lon += 360.0
    return (lat, lon)


def great_circle_distance_rad(lat_a: float, lon_a: float, lat_b: float, lon_b: float) -> float:
    """Compute central angle in radians [0, pi] between two geographic coordinates."""
    phi1 = math.radians(lat_a)
    phi2 = math.radians(lat_b)
    d_phi = math.radians(lat_b - lat_a)
    d_lam = math.radians(lon_b - lon_a)
    h = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2.0) ** 2
    )
    return 2.0 * math.asin(min(1.0, math.sqrt(max(0.0, h))))


def compute_arc_apex_altitude(distance_rad: float, radius: float = GLOBE_RADIUS) -> float:
    """Return arc apex elevation above sphere surface, strictly proportional to great-circle distance."""
    clamped = max(0.0, min(math.pi, distance_rad))
    return radius * (0.04 + 0.36 * (clamped / math.pi))


def deterministic_illustrative_geo(node_id: str, kind: NodeKind) -> GeoPosition:
    """Assign deterministic illustrative coordinates for nodes without explicit globe layout."""
    digest = hashlib.sha256(f"{kind.value}:{node_id}".encode()).digest()
    u_lat = int.from_bytes(digest[0:4], "big") / 0xFFFFFFFF
    u_lon = int.from_bytes(digest[4:8], "big") / 0xFFFFFFFF
    lat = round(-48.0 + u_lat * 108.0, 4)  # [-48°, +60°]
    lon = round(-135.0 + u_lon * 280.0, 4)  # [-135°, +145°]
    return GeoPosition(lat=lat, lon=lon, basis="illustrative")


def resolve_node_geo(node: NodeModel) -> tuple[GeoPosition, bool]:
    """Resolve a node's globe coordinates, returning `(position, is_fallback)`."""
    if node.layout.globe is not None:
        return (node.layout.globe, False)
    return (deterministic_illustrative_geo(node.id, node.kind), True)


class GlobeProjectedNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str
    name: str
    kind: NodeKind
    execution: Execution
    lat: float
    lon: float
    basis: Literal["illustrative", "declared"]
    is_fallback_geo: bool
    position: tuple[float, float, float]


class GlobeProjectedArc(BaseModel):
    model_config = ConfigDict(extra="forbid")

    link_id: str
    a: str
    b: str
    kind: Literal["lan", "wan", "logical"]
    distance_rad: float
    apex_altitude: float
    start: tuple[float, float, float]
    end: tuple[float, float, float]


class GlobeProjection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topology_id: str
    version: int
    radius: float
    has_illustrative_geo: bool
    nodes: list[GlobeProjectedNode]
    arcs: list[GlobeProjectedArc]


def project_topology_for_globe(
    topology: TopologyModel,
    *,
    radius: float = GLOBE_RADIUS,
) -> GlobeProjection:
    """Project a full TopologyModel onto 3D globe coordinates and link arc metrics."""
    projected_nodes: list[GlobeProjectedNode] = []
    geo_by_id: dict[str, tuple[GeoPosition, tuple[float, float, float]]] = {}
    has_illustrative = False

    for node in topology.nodes:
        geo, is_fallback = resolve_node_geo(node)
        if geo.basis == "illustrative":
            has_illustrative = True
        pos = lat_lon_to_cartesian(geo.lat, geo.lon, radius=radius)
        geo_by_id[node.id] = (geo, pos)
        projected_nodes.append(
            GlobeProjectedNode(
                node_id=node.id,
                name=node.name,
                kind=node.kind,
                execution=node.execution,
                lat=geo.lat,
                lon=geo.lon,
                basis=geo.basis,
                is_fallback_geo=is_fallback,
                position=pos,
            )
        )

    projected_arcs: list[GlobeProjectedArc] = []
    for link in topology.links:
        ep_a = geo_by_id.get(link.a)
        ep_b = geo_by_id.get(link.b)
        if ep_a is None or ep_b is None:
            continue
        dist = great_circle_distance_rad(ep_a[0].lat, ep_a[0].lon, ep_b[0].lat, ep_b[0].lon)
        apex = compute_arc_apex_altitude(dist, radius=radius)
        projected_arcs.append(
            GlobeProjectedArc(
                link_id=link.id,
                a=link.a,
                b=link.b,
                kind=link.kind,
                distance_rad=dist,
                apex_altitude=apex,
                start=ep_a[1],
                end=ep_b[1],
            )
        )

    return GlobeProjection(
        topology_id=topology.id,
        version=topology.version,
        radius=radius,
        has_illustrative_geo=has_illustrative,
        nodes=projected_nodes,
        arcs=projected_arcs,
    )
