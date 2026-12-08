import type { NodeKind, NodeRuntimeStatus } from "../types/api";

export interface NodeStatusVisual {
  status: NodeRuntimeStatus;
  label: string;
  hex: string;
  borderClass: string;
  badgeClass: string;
  dotClass: string;
}

/**
 * Shared status palette across Network Architect (2D) and Globe Mode (3D).
 * Matches NETWORK_MODEL.md §1.2 and tailwind.config.js onyx.status tokens.
 */
export const NODE_STATUS_VISUALS: Record<NodeRuntimeStatus, NodeStatusVisual> = {
  defined: {
    status: "defined",
    label: "DEFINED",
    hex: "#94a3b8",
    borderClass: "border-slate-500/80",
    badgeClass: "border-slate-600/70 bg-slate-900/90 text-slate-300",
    dotClass: "bg-slate-400",
  },
  deploying: {
    status: "deploying",
    label: "DEPLOYING",
    hex: "#38bdf8",
    borderClass: "border-sky-400",
    badgeClass: "border-sky-500/70 bg-sky-950/80 text-sky-300",
    dotClass: "bg-sky-400",
  },
  starting: {
    status: "starting",
    label: "STARTING",
    hex: "#38bdf8",
    borderClass: "border-sky-400",
    badgeClass: "border-sky-500/70 bg-sky-950/80 text-sky-300",
    dotClass: "bg-sky-400",
  },
  bootstrapping: {
    status: "bootstrapping",
    label: "BOOTSTRAPPING",
    hex: "#38bdf8",
    borderClass: "border-sky-400",
    badgeClass: "border-sky-500/70 bg-sky-950/80 text-sky-300",
    dotClass: "bg-sky-400",
  },
  running: {
    status: "running",
    label: "RUNNING",
    hex: "#34d399",
    borderClass: "border-emerald-400",
    badgeClass: "border-emerald-500/70 bg-emerald-950/80 text-emerald-300",
    dotClass: "bg-emerald-400",
  },
  degraded: {
    status: "degraded",
    label: "DEGRADED",
    hex: "#fbbf24",
    borderClass: "border-amber-400",
    badgeClass: "border-amber-500/70 bg-amber-950/80 text-amber-300",
    dotClass: "bg-amber-400",
  },
  isolated: {
    status: "isolated",
    label: "ISOLATED",
    hex: "#c084fc",
    borderClass: "border-purple-400",
    badgeClass: "border-purple-500/70 bg-purple-950/80 text-purple-300",
    dotClass: "bg-purple-400",
  },
  failed: {
    status: "failed",
    label: "FAILED",
    hex: "#fb7185",
    borderClass: "border-rose-500",
    badgeClass: "border-rose-500/80 bg-rose-950/85 text-rose-200",
    dotClass: "bg-rose-500",
  },
  stopped: {
    status: "stopped",
    label: "STOPPED",
    hex: "#64748b",
    borderClass: "border-slate-600",
    badgeClass: "border-slate-700 bg-slate-900 text-slate-400",
    dotClass: "bg-slate-500",
  },
};

export type GlobeGlyphShape =
  | "sphere"
  | "octahedron"
  | "cube"
  | "torus"
  | "box";

export interface GlobeKindVisual {
  kind: NodeKind;
  glyph: GlobeGlyphShape;
  hasBridgeRing: boolean;
  hasAdversaryHalo: boolean;
  isPulseMarker: boolean;
  roleHex: string;
  scale: number;
  legendLabel: string;
}

/**
 * Globe 3D glyph encoding per NETWORK_MODEL.md §1.2:
 * - tor_client: small sphere
 * - guard/middle/exit relay: octahedron coloured by role
 * - bridge: octahedron with ring
 * - directory_authority: cube
 * - onion_service: torus
 * - introduction_point / rendezvous_point: pulsing marker
 * - adversary: red halo + SIMULATED INTENT
 * - router / server / observer / simulated_infrastructure: small boxes
 */
export const GLOBE_KIND_VISUALS: Record<NodeKind, GlobeKindVisual> = {
  tor_client: {
    kind: "tor_client",
    glyph: "sphere",
    hasBridgeRing: false,
    hasAdversaryHalo: false,
    isPulseMarker: false,
    roleHex: "#2dd4bf",
    scale: 1.0,
    legendLabel: "Sphere (Tor Client)",
  },
  guard_relay: {
    kind: "guard_relay",
    glyph: "octahedron",
    hasBridgeRing: false,
    hasAdversaryHalo: false,
    isPulseMarker: false,
    roleHex: "#34d399",
    scale: 1.15,
    legendLabel: "Octahedron — Emerald (Guard)",
  },
  middle_relay: {
    kind: "middle_relay",
    glyph: "octahedron",
    hasBridgeRing: false,
    hasAdversaryHalo: false,
    isPulseMarker: false,
    roleHex: "#38bdf8",
    scale: 1.1,
    legendLabel: "Octahedron — Sky (Middle)",
  },
  exit_relay: {
    kind: "exit_relay",
    glyph: "octahedron",
    hasBridgeRing: false,
    hasAdversaryHalo: false,
    isPulseMarker: false,
    roleHex: "#fbbf24",
    scale: 1.15,
    legendLabel: "Octahedron — Amber (Exit)",
  },
  bridge: {
    kind: "bridge",
    glyph: "octahedron",
    hasBridgeRing: true,
    hasAdversaryHalo: false,
    isPulseMarker: false,
    roleHex: "#818cf8",
    scale: 1.15,
    legendLabel: "Octahedron + Ring (Bridge)",
  },
  directory_authority: {
    kind: "directory_authority",
    glyph: "cube",
    hasBridgeRing: false,
    hasAdversaryHalo: false,
    isPulseMarker: false,
    roleHex: "#22d3ee",
    scale: 1.2,
    legendLabel: "Cube (Directory Authority)",
  },
  onion_service: {
    kind: "onion_service",
    glyph: "torus",
    hasBridgeRing: false,
    hasAdversaryHalo: false,
    isPulseMarker: false,
    roleHex: "#c084fc",
    scale: 1.1,
    legendLabel: "Torus (Onion Service)",
  },
  introduction_point: {
    kind: "introduction_point",
    glyph: "sphere",
    hasBridgeRing: false,
    hasAdversaryHalo: false,
    isPulseMarker: true,
    roleHex: "#e879f9",
    scale: 0.95,
    legendLabel: "Pulsing Marker (Intro Point)",
  },
  rendezvous_point: {
    kind: "rendezvous_point",
    glyph: "sphere",
    hasBridgeRing: false,
    hasAdversaryHalo: false,
    isPulseMarker: true,
    roleHex: "#f472b6",
    scale: 0.95,
    legendLabel: "Pulsing Marker (Rendezvous)",
  },
  adversary: {
    kind: "adversary",
    glyph: "box",
    hasBridgeRing: false,
    hasAdversaryHalo: true,
    isPulseMarker: false,
    roleHex: "#fb7185",
    scale: 1.1,
    legendLabel: "Red Halo (Adversary — SIMULATED INTENT)",
  },
  router: {
    kind: "router",
    glyph: "box",
    hasBridgeRing: false,
    hasAdversaryHalo: false,
    isPulseMarker: false,
    roleHex: "#cbd5e1",
    scale: 1.0,
    legendLabel: "Box (Router)",
  },
  server: {
    kind: "server",
    glyph: "box",
    hasBridgeRing: false,
    hasAdversaryHalo: false,
    isPulseMarker: false,
    roleHex: "#60a5fa",
    scale: 1.0,
    legendLabel: "Box (Server)",
  },
  observer: {
    kind: "observer",
    glyph: "box",
    hasBridgeRing: false,
    hasAdversaryHalo: false,
    isPulseMarker: false,
    roleHex: "#a78bfa",
    scale: 0.95,
    legendLabel: "Box (Observer)",
  },
  simulated_infrastructure: {
    kind: "simulated_infrastructure",
    glyph: "box",
    hasBridgeRing: false,
    hasAdversaryHalo: false,
    isPulseMarker: false,
    roleHex: "#f59e0b",
    scale: 0.95,
    legendLabel: "Translucent Box (SIM Infra)",
  },
};

export function resolveEffectiveNodeHex(
  kind: NodeKind,
  status: NodeRuntimeStatus | undefined
): string {
  if (status && status !== "defined") {
    return NODE_STATUS_VISUALS[status].hex;
  }
  return GLOBE_KIND_VISUALS[kind].roleHex;
}

export function isValidNodeRuntimeStatus(value: unknown): value is NodeRuntimeStatus {
  return typeof value === "string" && value in NODE_STATUS_VISUALS;
}
