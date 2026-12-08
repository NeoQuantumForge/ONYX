import type { GeoPosition, NodeKind, NodeModel } from "../types/api";

export const GLOBE_RADIUS = 2.0;

const DEG2RAD = Math.PI / 180;
const RAD2DEG = 180 / Math.PI;

/**
 * Convert geographic (lat, lon) in degrees to right-handed Three.js XYZ coordinates.
 * Matches Three.js `SphereGeometry` equirectangular UV projection and `backend/app/visualization/globe.py`:
 *   - lat = +90°            -> (0, +r, 0)  [North Pole]
 *   - lat =   0°, lon =   0° -> (+r, 0, 0) [Prime Meridian / Equator]
 *   - lat =   0°, lon = +90° -> (0, 0, -r) [90° East]
 *   - lat =   0°, lon = -90° -> (0, 0, +r) [90° West]
 */
export function latLonToCartesian(
  lat: number,
  lon: number,
  radius: number = GLOBE_RADIUS
): [number, number, number] {
  const clampedLat = Math.max(-90, Math.min(90, lat));
  const clampedLon = Math.max(-180, Math.min(180, lon));
  const theta = (90 - clampedLat) * DEG2RAD;
  const phi = (clampedLon + 180) * DEG2RAD;
  const sinTheta = Math.sin(theta);
  const x = -radius * sinTheta * Math.cos(phi);
  const y = radius * Math.cos(theta);
  const z = radius * sinTheta * Math.sin(phi);
  return [x, y, z];
}

/**
 * Invert Three.js spherical XYZ coordinates back to geographic (lat, lon) degrees.
 */
export function cartesianToLatLon(
  x: number,
  y: number,
  z: number
): { lat: number; lon: number } {
  const radius = Math.hypot(x, y, z);
  if (radius <= 1e-12) {
    return { lat: 0, lon: 0 };
  }
  const sinLat = Math.max(-1, Math.min(1, y / radius));
  const lat = Math.asin(sinLat) * RAD2DEG;
  if (Math.abs(x) <= 1e-12 && Math.abs(z) <= 1e-12) {
    return { lat, lon: 0 };
  }
  let phi = Math.atan2(z, -x);
  if (phi < 0) phi += 2 * Math.PI;
  let lon = phi * RAD2DEG - 180;
  if (lon > 180) lon -= 360;
  if (lon < -180) lon += 360;
  return { lat, lon };
}

/**
 * Compute great-circle central angle in radians [0, pi] between two coordinates (haversine).
 */
export function greatCircleDistanceRad(
  latA: number,
  lonA: number,
  latB: number,
  lonB: number
): number {
  const phi1 = latA * DEG2RAD;
  const phi2 = latB * DEG2RAD;
  const dPhi = (latB - latA) * DEG2RAD;
  const dLam = (lonB - lonA) * DEG2RAD;
  const sinHalfPhi = Math.sin(dPhi / 2);
  const sinHalfLam = Math.sin(dLam / 2);
  const h =
    sinHalfPhi * sinHalfPhi +
    Math.cos(phi1) * Math.cos(phi2) * sinHalfLam * sinHalfLam;
  return 2 * Math.asin(Math.min(1, Math.sqrt(Math.max(0, h))));
}

/**
 * Compute elevated arc apex altitude strictly proportional to great-circle distance.
 */
export function computeArcApexAltitude(
  distanceRad: number,
  radius: number = GLOBE_RADIUS
): number {
  const clamped = Math.max(0, Math.min(Math.PI, distanceRad));
  return radius * (0.04 + 0.36 * (clamped / Math.PI));
}

/**
 * Sample points along an elevated great-circle arc between two geographic endpoints.
 * Uses spherical linear interpolation (slerp) with sinusoidal apex lift proportional to distance.
 */
export function sampleGreatCircleArcPoints(
  latA: number,
  lonA: number,
  latB: number,
  lonB: number,
  radius: number = GLOBE_RADIUS,
  segments: number = 24,
  extraAltitude: number = 0
): [number, number, number][] {
  const safeSegments = Math.max(4, segments);
  const [ax, ay, az] = latLonToCartesian(latA, lonA, 1);
  const [bx, by, bz] = latLonToCartesian(latB, lonB, 1);

  const dot = Math.max(-1, Math.min(1, ax * bx + ay * by + az * bz));
  const omega = Math.acos(dot);
  const distRad = greatCircleDistanceRad(latA, lonA, latB, lonB);
  const apexAlt = computeArcApexAltitude(distRad, radius) + extraAltitude;

  const points: [number, number, number][] = [];

  // Fallback axis when points are nearly antipodal (sin(omega) ~ 0 and dot < 0)
  let perpX = 0;
  let perpY = 1;
  const perpZ = 0;
  if (Math.abs(ay) > 0.9) {
    perpX = 1;
    perpY = 0;
  }
  // Cross product (a x perp) normalized for antipodal slerp plane
  const cx = ay * perpZ - az * perpY;
  const cy = az * perpX - ax * perpZ;
  const cz = ax * perpY - ay * perpX;
  const cLen = Math.hypot(cx, cy, cz) || 1;
  const ux = cx / cLen;
  const uy = cy / cLen;
  const uz = cz / cLen;

  const sinOmega = Math.sin(omega);

  for (let i = 0; i <= safeSegments; i += 1) {
    const t = i / safeSegments;
    let dx: number;
    let dy: number;
    let dz: number;

    if (omega < 1e-4) {
      dx = ax;
      dy = ay;
      dz = az;
    } else if (sinOmega < 1e-4 && dot < 0) {
      // Antipodal arc: rotate smoothly in the orthogonal great-circle plane
      const angle = t * Math.PI;
      const cosA = Math.cos(angle);
      const sinA = Math.sin(angle);
      dx = ax * cosA + ux * sinA;
      dy = ay * cosA + uy * sinA;
      dz = az * cosA + uz * sinA;
    } else {
      const wA = Math.sin((1 - t) * omega) / sinOmega;
      const wB = Math.sin(t * omega) / sinOmega;
      dx = ax * wA + bx * wB;
      dy = ay * wA + by * wB;
      dz = az * wA + bz * wB;
      const len = Math.hypot(dx, dy, dz) || 1;
      dx /= len;
      dy /= len;
      dz /= len;
    }

    const r = radius + Math.sin(Math.PI * t) * apexAlt;
    points.push([dx * r, dy * r, dz * r]);
  }

  return points;
}

/**
 * Deterministic 32-bit FNV-1a hash for stable illustrative globe coordinates (never uses Math.random).
 */
function fnv1a32(input: string, seed = 0x811c9dc5): number {
  let hash = seed >>> 0;
  for (let i = 0; i < input.length; i += 1) {
    hash ^= input.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash >>> 0;
}

/**
 * Assign deterministic illustrative coordinates for nodes without explicit `layout.globe`.
 * Always tagged `basis: "illustrative"` per PROJECT_OVERVIEW.md C7 and NETWORK_MODEL.md §1.2.
 */
export function deterministicIllustrativeGeo(nodeId: string, kind: NodeKind): GeoPosition {
  const key = `${kind}:${nodeId}`;
  const h1 = fnv1a32(key, 0x811c9dc5);
  const h2 = fnv1a32(`${key}:lon`, 0x9e3779b9);
  const uLat = h1 / 0xffffffff;
  const uLon = h2 / 0xffffffff;
  const lat = Math.round((-48 + uLat * 108) * 1000) / 1000;
  const lon = Math.round((-135 + uLon * 280) * 1000) / 1000;
  return { lat, lon, basis: "illustrative" };
}

export function resolveNodeGlobeGeo(node: NodeModel): {
  geo: GeoPosition;
  isFallback: boolean;
} {
  if (node.layout?.globe) {
    return { geo: node.layout.globe, isFallback: false };
  }
  return {
    geo: deterministicIllustrativeGeo(node.id, node.kind),
    isFallback: true,
  };
}

/**
 * Returns true if ANY visible node has `basis === "illustrative"` (including nodes using fallback placement).
 */
export function hasAnyIllustrativeGeo(nodes: NodeModel[]): boolean {
  for (const node of nodes) {
    const { geo } = resolveNodeGlobeGeo(node);
    if (geo.basis === "illustrative") {
      return true;
    }
  }
  return false;
}
