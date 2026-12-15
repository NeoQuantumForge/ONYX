import * as THREE from "three";
import type {
  CountryCensorshipModel,
  GlobeThemeId,
  JurisdictionBloc,
} from "../types/api";
import { latLonToCartesian } from "./projection";

export interface GlobeThemeSpec {
  id: GlobeThemeId;
  label: string;
  shortLabel: string;
  voidBg: string;
  oceanHex: string;
  oceanDeepHex: string;
  landHex: string;
  landHighlightHex: string;
  borderHex: string;
  atmosphereHex: string;
  atmosphereOpacity: number;
  circuitPrimaryHex: string;
  circuitHsHex: string;
  cableOperationalHex: string;
  cableSeveredHex: string;
  graticuleHex: string;
  showGraticule: boolean;
  reliefStrength: number;
  ambientIntensity: number;
  sunIntensity: number;
}

export const GLOBE_THEMES: Record<GlobeThemeId, GlobeThemeSpec> = {
  "obsidian-monochrome": {
    id: "obsidian-monochrome",
    label: "Obsidian Monochrome",
    shortLabel: "Obsidian",
    voidBg: "#040608",
    oceanHex: "#080A0D",
    oceanDeepHex: "#05070A",
    landHex: "#14181F",
    landHighlightHex: "#1E242E",
    borderHex: "#5A6577",
    atmosphereHex: "#64748B",
    atmosphereOpacity: 0.05,
    circuitPrimaryHex: "#22D3EE",
    circuitHsHex: "#E879F9",
    cableOperationalHex: "#38BDF8",
    cableSeveredHex: "#EF4444",
    graticuleHex: "#1B2230",
    showGraticule: false,
    reliefStrength: 0.3,
    ambientIntensity: 0.88,
    sunIntensity: 1.25,
  },
  "tactical-cyber-dark": {
    id: "tactical-cyber-dark",
    label: "Tactical Cyber Dark",
    shortLabel: "Cyber Dark",
    voidBg: "#040A16",
    oceanHex: "#071122",
    oceanDeepHex: "#040B18",
    landHex: "#12233B",
    landHighlightHex: "#1C3558",
    borderHex: "#22D3EE",
    atmosphereHex: "#22D3EE",
    atmosphereOpacity: 0.08,
    circuitPrimaryHex: "#34D399",
    circuitHsHex: "#F472B6",
    cableOperationalHex: "#06B6D4",
    cableSeveredHex: "#FB7185",
    graticuleHex: "#16304E",
    showGraticule: true,
    reliefStrength: 0.22,
    ambientIntensity: 0.82,
    sunIntensity: 1.35,
  },
  "satellite-topographic": {
    id: "satellite-topographic",
    label: "Satellite Topographic",
    shortLabel: "Topographic",
    voidBg: "#040B14",
    oceanHex: "#0A2540",
    oceanDeepHex: "#06172B",
    landHex: "#2A3E2F",
    landHighlightHex: "#526349",
    borderHex: "#94A3B8",
    atmosphereHex: "#38BDF8",
    atmosphereOpacity: 0.09,
    circuitPrimaryHex: "#38BDF8",
    circuitHsHex: "#F0ABFC",
    cableOperationalHex: "#2DD4BF",
    cableSeveredHex: "#EF4444",
    graticuleHex: "#1E3A5F",
    showGraticule: false,
    reliefStrength: 0.45,
    ambientIntensity: 0.92,
    sunIntensity: 1.45,
  },
  "high-contrast-blueprint": {
    id: "high-contrast-blueprint",
    label: "High-Contrast Blueprint",
    shortLabel: "Blueprint",
    voidBg: "#040D1E",
    oceanHex: "#081B38",
    oceanDeepHex: "#06142B",
    landHex: "#0F2F5E",
    landHighlightHex: "#174280",
    borderHex: "#7DD3FC",
    atmosphereHex: "#7DD3FC",
    atmosphereOpacity: 0.1,
    circuitPrimaryHex: "#FACC15",
    circuitHsHex: "#F472B6",
    cableOperationalHex: "#38BDF8",
    cableSeveredHex: "#F43F5E",
    graticuleHex: "#1D4E89",
    showGraticule: true,
    reliefStrength: 0.15,
    ambientIntensity: 1.0,
    sunIntensity: 1.15,
  },
  "jurisdiction-risk-heatmap": {
    id: "jurisdiction-risk-heatmap",
    label: "Jurisdiction Risk Heatmap",
    shortLabel: "Jurisdiction",
    voidBg: "#05070B",
    oceanHex: "#090C12",
    oceanDeepHex: "#05070B",
    landHex: "#16202A",
    landHighlightHex: "#1E2B38",
    borderHex: "#94A3B8",
    atmosphereHex: "#F59E0B",
    atmosphereOpacity: 0.06,
    circuitPrimaryHex: "#22D3EE",
    circuitHsHex: "#C084FC",
    cableOperationalHex: "#60A5FA",
    cableSeveredHex: "#EF4444",
    graticuleHex: "#1F2937",
    showGraticule: false,
    reliefStrength: 0.18,
    ambientIntensity: 0.95,
    sunIntensity: 1.15,
  },
};

export const GLOBE_THEME_LIST: GlobeThemeSpec[] = [
  GLOBE_THEMES["obsidian-monochrome"],
  GLOBE_THEMES["tactical-cyber-dark"],
  GLOBE_THEMES["satellite-topographic"],
  GLOBE_THEMES["high-contrast-blueprint"],
  GLOBE_THEMES["jurisdiction-risk-heatmap"],
];

const FIVE_EYES = new Set(["US", "GB", "CA", "AU", "NZ"]);
const NINE_EYES = new Set(["FR", "NL", "DK", "NO"]);
const FOURTEEN_EYES = new Set(["DE", "SE", "BE", "IT", "ES"]);

export function getCountryJurisdictionBloc(iso2: string | undefined | null): JurisdictionBloc {
  const cc = (iso2 ?? "").toUpperCase();
  if (FIVE_EYES.has(cc)) return "five_eyes";
  if (NINE_EYES.has(cc)) return "nine_eyes";
  if (FOURTEEN_EYES.has(cc)) return "fourteen_eyes";
  return "non_aligned";
}

export const JURISDICTION_BLOC_COLORS: Record<JurisdictionBloc, string> = {
  five_eyes: "#991B1B",
  nine_eyes: "#9A3412",
  fourteen_eyes: "#854D0E",
  non_aligned: "#065F46",
};

export interface GeoJsonFeature {
  type: "Feature";
  properties: {
    ISO_A2?: string;
    ISO_A2_EH?: string;
    ISO_A3?: string;
    ADMIN?: string;
    NAME?: string;
    CONTINENT?: string;
  };
  geometry: {
    type: "Polygon" | "MultiPolygon";
    coordinates: number[][][] | number[][][][];
  };
}

export interface GeoJsonFeatureCollection {
  type: "FeatureCollection";
  features: GeoJsonFeature[];
}

export function resolveFeatureIso2(feature: GeoJsonFeature): string {
  const a2 = feature.properties?.ISO_A2;
  if (a2 && a2 !== "-99") return a2.toUpperCase();
  const eh = feature.properties?.ISO_A2_EH;
  if (eh && eh !== "-99") return eh.toUpperCase();
  return "";
}

function iterFeatureRings(feature: GeoJsonFeature): number[][][] {
  const geom = feature.geometry;
  if (!geom) return [];
  if (geom.type === "Polygon") {
    return geom.coordinates as number[][][];
  }
  if (geom.type === "MultiPolygon") {
    const out: number[][][] = [];
    for (const poly of geom.coordinates as number[][][][]) {
      for (const ring of poly) out.push(ring);
    }
    return out;
  }
  return [];
}

/**
 * Build a crisp 3D LineSegments BufferGeometry for all Natural Earth country borders
 * directly on the sphere surface at `radius`.
 */
export function buildCountryBorderGeometry(
  geojson: GeoJsonFeatureCollection,
  radius: number
): THREE.BufferGeometry {
  const coords: number[] = [];
  for (const feature of geojson.features) {
    const rings = iterFeatureRings(feature);
    for (const ring of rings) {
      for (let i = 0; i < ring.length - 1; i += 1) {
        const [lonA, latA] = ring[i];
        const [lonB, latB] = ring[i + 1];
        // Skip antimeridian wrap artifacts
        if (Math.abs(lonB - lonA) > 180) continue;
        const a = latLonToCartesian(latA, lonA, radius);
        const b = latLonToCartesian(latB, lonB, radius);
        coords.push(a[0], a[1], a[2], b[0], b[1], b[2]);
      }
    }
  }
  const geom = new THREE.BufferGeometry();
  geom.setAttribute("position", new THREE.Float32BufferAttribute(coords, 3));
  return geom;
}

/**
 * Rasterize an offline equirectangular CanvasTexture from Natural Earth GeoJSON
 * with subtle topographic relief shading, optional Jurisdiction Risk Heatmap,
 * and per-country National DPI Censorship shading. Zero external network calls.
 */
export function buildThemedEarthCanvasTexture(
  geojson: GeoJsonFeatureCollection | null,
  themeId: GlobeThemeId,
  censorship: Record<string, CountryCensorshipModel>,
  showJurisdictionOverlay: boolean,
  lightweight: boolean
): THREE.CanvasTexture | null {
  if (typeof document === "undefined") return null;
  const width = lightweight ? 1024 : 2048;
  const height = lightweight ? 512 : 1024;
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;

  const theme = GLOBE_THEMES[themeId];

  // 1. Ocean backdrop with subtle bathymetry latitude gradient
  const oceanGrad = ctx.createLinearGradient(0, 0, 0, height);
  oceanGrad.addColorStop(0.0, theme.oceanDeepHex);
  oceanGrad.addColorStop(0.22, theme.oceanHex);
  oceanGrad.addColorStop(0.5, theme.oceanHex);
  oceanGrad.addColorStop(0.78, theme.oceanHex);
  oceanGrad.addColorStop(1.0, theme.oceanDeepHex);
  ctx.fillStyle = oceanGrad;
  ctx.fillRect(0, 0, width, height);

  // Optional subtle latitude/longitude graticule
  if (theme.showGraticule) {
    ctx.strokeStyle = theme.graticuleHex;
    ctx.lineWidth = lightweight ? 0.6 : 1.0;
    ctx.globalAlpha = 0.55;
    for (let lon = -150; lon <= 180; lon += 30) {
      const x = ((lon + 180) / 360) * width;
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, height);
      ctx.stroke();
    }
    for (let lat = -60; lat <= 60; lat += 30) {
      const y = ((90 - lat) / 180) * height;
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(width, y);
      ctx.stroke();
    }
    ctx.globalAlpha = 1.0;
  }

  // 2. Render each Natural Earth country polygon
  const heatmapActive = themeId === "jurisdiction-risk-heatmap" || showJurisdictionOverlay;

  if (geojson) {
    for (const feature of geojson.features) {
      const iso2 = resolveFeatureIso2(feature);
      const bloc = getCountryJurisdictionBloc(iso2);
      const censorState = iso2 ? censorship[iso2] : undefined;
      const isCensored = Boolean(censorState && censorState.mode !== "off");

      let fill = theme.landHex;
      if (isCensored && censorState) {
        if (censorState.mode === "full_blackout") {
          fill = "#7F1D1D";
        } else if (censorState.mode === "active_probing_obfs4_block") {
          fill = "#991B1B";
        } else {
          fill = "#92400E";
        }
      } else if (heatmapActive) {
        fill = JURISDICTION_BLOC_COLORS[bloc];
      }

      const rings = iterFeatureRings(feature);
      // Draw subtle north-west topographic relief offset first
      if (theme.reliefStrength > 0 && !isCensored && !heatmapActive) {
        ctx.fillStyle = theme.landHighlightHex;
        ctx.globalAlpha = theme.reliefStrength;
        for (const ring of rings) {
          if (ring.length < 3) continue;
          ctx.beginPath();
          for (let i = 0; i < ring.length; i += 1) {
            const x = ((ring[i][0] + 180) / 360) * width - 1.5;
            const y = ((90 - ring[i][1]) / 180) * height - 1.5;
            if (i === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
          }
          ctx.closePath();
          ctx.fill();
        }
        ctx.globalAlpha = 1.0;
      }

      ctx.fillStyle = fill;
      ctx.strokeStyle = isCensored ? "#F87171" : theme.borderHex;
      ctx.lineWidth = isCensored ? (lightweight ? 1.4 : 2.2) : lightweight ? 0.65 : 1.05;

      for (const ring of rings) {
        if (ring.length < 3) continue;
        ctx.beginPath();
        for (let i = 0; i < ring.length; i += 1) {
          const x = ((ring[i][0] + 180) / 360) * width;
          const y = ((90 - ring[i][1]) / 180) * height;
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      }
    }
  }

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.wrapS = THREE.RepeatWrapping;
  texture.wrapT = THREE.ClampToEdgeWrapping;
  texture.needsUpdate = true;
  return texture;
}
