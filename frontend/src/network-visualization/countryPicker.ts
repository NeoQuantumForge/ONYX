import type { GeoCountryItem } from "../types/api";

export interface PickedCountry {
  code: string;
  name: string;
  lat: number;
  lon: number;
  matchedByPolygon: boolean;
}

interface CountryFeatureCache {
  code: string;
  name: string;
  bbox: [number, number, number, number]; // [minLon, minLat, maxLon, maxLat]
  polygons: number[][][][]; // Array of Polygon -> Ring -> [lon, lat]
}

let cachedFeatures: CountryFeatureCache[] | null = null;
let inflightLoad: Promise<CountryFeatureCache[]> | null = null;

function computeBbox(polygons: number[][][][]): [number, number, number, number] {
  let minLon = Infinity;
  let minLat = Infinity;
  let maxLon = -Infinity;
  let maxLat = -Infinity;
  for (const poly of polygons) {
    for (const ring of poly) {
      for (const pt of ring) {
        const lon = pt[0];
        const lat = pt[1];
        if (lon < minLon) minLon = lon;
        if (lon > maxLon) maxLon = lon;
        if (lat < minLat) minLat = lat;
        if (lat > maxLat) maxLat = lat;
      }
    }
  }
  return [minLon, minLat, maxLon, maxLat];
}

function pointInRing(lon: number, lat: number, ring: number[][]): boolean {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const xi = ring[i][0];
    const yi = ring[i][1];
    const xj = ring[j][0];
    const yj = ring[j][1];
    const intersects =
      yi > lat !== yj > lat && lon < ((xj - xi) * (lat - yi)) / (yj - yi + 1e-12) + xi;
    if (intersects) inside = !inside;
  }
  return inside;
}

function pointInPolygon(lon: number, lat: number, poly: number[][][]): boolean {
  if (poly.length === 0) return false;
  if (!pointInRing(lon, lat, poly[0])) return false;
  // Exclude holes
  for (let i = 1; i < poly.length; i++) {
    if (pointInRing(lon, lat, poly[i])) return false;
  }
  return true;
}

function resolveFeatureIso2(props: Record<string, unknown>): string {
  const candidates = [props.ISO_A2, props.ISO_A2_EH, props.POSTAL, props.ADM0_A3];
  for (const raw of candidates) {
    if (typeof raw === "string") {
      const cleaned = raw.trim().toUpperCase();
      if (cleaned.length === 2 && cleaned !== "-9" && cleaned !== "XX") {
        return cleaned;
      }
    }
  }
  const adm3 = typeof props.ADM0_A3 === "string" ? props.ADM0_A3.trim().toUpperCase() : "";
  if (adm3 === "FRA") return "FR";
  if (adm3 === "NOR") return "NO";
  if (adm3 === "KOS") return "XK";
  return adm3.slice(0, 2) || "UN";
}

export async function ensureCountryPolygonsLoaded(): Promise<CountryFeatureCache[]> {
  if (cachedFeatures) return cachedFeatures;
  if (inflightLoad) return inflightLoad;

  inflightLoad = fetch("/geo/ne_110m_admin_0_countries.geojson")
    .then(async (res) => {
      if (!res.ok) return [];
      const data = (await res.json()) as {
        features?: Array<{
          properties?: Record<string, unknown>;
          geometry?: { type?: string; coordinates?: unknown };
        }>;
      };
      const features: CountryFeatureCache[] = [];
      for (const feat of data.features ?? []) {
        const props = feat.properties ?? {};
        const geom = feat.geometry;
        if (!geom || !geom.coordinates) continue;
        let polygons: number[][][][] = [];
        if (geom.type === "Polygon") {
          polygons = [geom.coordinates as number[][][]];
        } else if (geom.type === "MultiPolygon") {
          polygons = geom.coordinates as number[][][][];
        } else {
          continue;
        }
        const code = resolveFeatureIso2(props);
        const name = String(props.NAME ?? props.ADMIN ?? code);
        features.push({
          code,
          name,
          bbox: computeBbox(polygons),
          polygons,
        });
      }
      cachedFeatures = features;
      return features;
    })
    .catch(() => [])
    .finally(() => {
      inflightLoad = null;
    });

  return inflightLoad;
}

function haversineApproxKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const rad = Math.PI / 180;
  const dLat = (lat2 - lat1) * rad;
  const dLon = (lon2 - lon1) * rad;
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dLon / 2) ** 2;
  return 6371 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

/**
 * Resolve a clicked (lat, lon) on the 3D globe into the exact country polygon,
 * falling back to the closest curated ONYX country profile within 1,100 km.
 */
export function pickCountryAtLatLon(
  lat: number,
  lon: number,
  catalogue: GeoCountryItem[]
): PickedCountry | null {
  if (cachedFeatures && cachedFeatures.length > 0) {
    for (const feat of cachedFeatures) {
      const [minLon, minLat, maxLon, maxLat] = feat.bbox;
      if (lon < minLon || lon > maxLon || lat < minLat || lat > maxLat) continue;
      for (const poly of feat.polygons) {
        if (pointInPolygon(lon, lat, poly)) {
          const catMatch = catalogue.find((c) => c.code === feat.code);
          return {
            code: feat.code,
            name: catMatch?.name ?? feat.name,
            lat: Math.round(lat * 100) / 100,
            lon: Math.round(lon * 100) / 100,
            matchedByPolygon: true,
          };
        }
      }
    }
  }

  // Fallback to closest known country hub within 1,100 km (helps small islands & coastal clicks)
  let best: GeoCountryItem | null = null;
  let bestDist = Infinity;
  for (const c of catalogue) {
    const d = haversineApproxKm(lat, lon, c.lat, c.lon);
    if (d < bestDist) {
      bestDist = d;
      best = c;
    }
  }
  if (best && bestDist <= 1100) {
    return {
      code: best.code,
      name: best.name,
      lat: Math.round(lat * 100) / 100,
      lon: Math.round(lon * 100) / 100,
      matchedByPolygon: false,
    };
  }
  return null;
}
