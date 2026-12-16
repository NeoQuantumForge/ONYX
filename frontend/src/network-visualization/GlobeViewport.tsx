import { Component, useCallback, useMemo, useState, type ReactNode } from "react";
import { Canvas } from "@react-three/fiber";
import {
  Cable,
  Crosshair,
  Eye,
  GitBranch,
  Globe2,
  Info,
  MapPin,
  Palette,
  Radio,
  RotateCcw,
  ShieldAlert,
  Split,
  Tag,
} from "lucide-react";
import type {
  NodeRuntimeRecord,
  RuntimeCircuitRecord,
  RuntimePartitionRecord,
} from "../stores/runtimeStore";
import type {
  ActiveGlobeCommandModel,
  AgencyTradecraftStateModel,
  BgpHijackStateModel,
  CircuitOnionXRayModel,
  CircuitPaddingStateModel,
  ConfluxStateModel,
  CountryCensorshipModel,
  GeoLinkPhysicsModel,
  GeoNodeMetaModel,
  GlobeThemeId,
  LinkModel,
  LiveWorldStateModel,
  NodeModel,
  OnionPowStateModel,
  OrbitalShell,
  RpkiCounterRaptorStateModel,
  SatelliteModel,
  SatelliteShellSummary,
  SubmarineCableModel,
} from "../types/api";
import { ArcInspectorPopover, type InspectedGlobeEntity } from "./ArcInspectorPopover";
import {
  CountryContextMenu,
  type CountryContextMenuState,
} from "../features/geo-lab/CountryContextMenu";
import { useGeoStore } from "../stores/geoStore";
import { useUiStore } from "../stores/uiStore";
import { GlobeScene, type GlobePerfTelemetry } from "./GlobeScene";
import { GLOBE_THEME_LIST, GLOBE_THEMES } from "./globeThemes";
import {
  GLOBE_RADIUS,
  hasAnyIllustrativeGeo,
  latLonToCartesian,
  resolveNodeGlobeGeo,
} from "./projection";
import { NODE_STATUS_VISUALS } from "./visualEncoding";

function detectWebGLSupport(): boolean {
  if (typeof window === "undefined" || typeof document === "undefined") return false;
  try {
    const canvas = document.createElement("canvas");
    const gl = canvas.getContext("webgl2") || canvas.getContext("webgl");
    return Boolean(gl);
  } catch {
    return false;
  }
}

class CanvasErrorBoundary extends Component<
  { children: ReactNode },
  { hasError: boolean; message: string }
> {
  constructor(props: { children: ReactNode }) {
    super(props);
    this.state = { hasError: false, message: "" };
  }

  static getDerivedStateFromError(error: Error) {
    return { hasError: true, message: error.message };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex h-full items-center justify-center p-6 text-center font-mono text-xs text-rose-300">
          WebGL renderer encountered an error: {this.state.message}
        </div>
      );
    }
    return this.props.children;
  }
}

export interface GlobeViewportProps {
  topologyName: string | null;
  topologyVersion: number | null;
  nodes: NodeModel[];
  links: LinkModel[];
  nodeRuntime: Record<string, NodeRuntimeRecord>;
  circuits: Record<string, RuntimeCircuitRecord>;
  partitions: Record<string, RuntimePartitionRecord>;
  linkThroughputBps: Record<string, number>;
  selectedNodeId: string | null;
  selectedLinkId: string | null;
  lightweightMode: boolean;
  repositionMode: boolean;
  onToggleRepositionMode: () => void;
  onSelectNode: (nodeId: string | null) => void;
  onRepositionNode: (nodeId: string, lat: number, lon: number) => void;
  // Phase 14 optional geo-infrastructure props (backwards-compatible with Phase 5 callers)
  themeId?: GlobeThemeId;
  onThemeChange?: (theme: GlobeThemeId) => void;
  showSubseaCables?: boolean;
  onToggleSubseaCables?: () => void;
  showSatellites?: boolean;
  onToggleSatellites?: () => void;
  showJurisdictionOverlay?: boolean;
  onToggleJurisdictionOverlay?: () => void;
  showConfluxOverlay?: boolean;
  onToggleConfluxOverlay?: () => void;
  cables?: SubmarineCableModel[];
  satellites?: SatelliteModel[];
  satelliteShells?: Record<OrbitalShell, SatelliteShellSummary>;
  censorship?: Record<string, CountryCensorshipModel>;
  geoNodes?: Record<string, GeoNodeMetaModel>;
  linkPhysics?: Record<string, GeoLinkPhysicsModel>;
  conflux?: ConfluxStateModel;
  activeCommands?: ActiveGlobeCommandModel[];
  bgpHijack?: BgpHijackStateModel;
  rpkiDefense?: RpkiCounterRaptorStateModel;
  onionPow?: OnionPowStateModel;
  circuitPadding?: CircuitPaddingStateModel;
  circuitXrays?: CircuitOnionXRayModel[];
  liveWorld?: LiveWorldStateModel;
  agencyTradecraft?: AgencyTradecraftStateModel;
  compactHud?: boolean;
  minHeightClass?: string;
  externalCameraFocus?: { lat: number; lon: number; label?: string; nonce: number } | null;
  mutatingGeo?: boolean;
  onToggleCable?: (cableId: string, nextStatus: "operational" | "severed") => void;
  onToggleSatellite?: (satId: string, nextStatus: "operational" | "offline") => void;
  onToggleSatelliteShell?: (shell: OrbitalShell) => void;
  inspectedEntity?: InspectedGlobeEntity | null;
  onInspectEntity?: (entity: InspectedGlobeEntity | null) => void;
}

export function GlobeViewport({
  topologyName,
  topologyVersion,
  nodes,
  links,
  nodeRuntime,
  circuits,
  partitions,
  linkThroughputBps,
  selectedNodeId,
  selectedLinkId,
  lightweightMode,
  repositionMode,
  onToggleRepositionMode,
  onSelectNode,
  onRepositionNode,
  themeId = "obsidian-monochrome",
  onThemeChange,
  showSubseaCables = true,
  onToggleSubseaCables,
  showSatellites = true,
  onToggleSatellites,
  showJurisdictionOverlay = false,
  onToggleJurisdictionOverlay,
  showConfluxOverlay = true,
  onToggleConfluxOverlay,
  cables = [],
  satellites = [],
  satelliteShells,
  censorship = {},
  geoNodes = {},
  linkPhysics = {},
  conflux = { enabled: false },
  activeCommands = [],
  bgpHijack,
  rpkiDefense,
  onionPow,
  circuitPadding,
  circuitXrays = [],
  liveWorld,
  agencyTradecraft,
  compactHud = false,
  minHeightClass = "min-h-[500px]",
  externalCameraFocus = null,
  mutatingGeo = false,
  onToggleCable,
  onToggleSatellite,
  onToggleSatelliteShell,
  inspectedEntity,
  onInspectEntity,
}: GlobeViewportProps) {
  const webglAvailable = useMemo(() => detectWebGLSupport(), []);
  const [showArcs, setShowArcs] = useState(true);
  const [showLogicalArcs, setShowLogicalArcs] = useState(false);
  const [showLabels, setShowLabels] = useState(true);
  const [autoRotate, setAutoRotate] = useState(false);
  const [legendOpen, setLegendOpen] = useState(false);
  const [localInspected, setLocalInspected] = useState<InspectedGlobeEntity | null>(null);
  const [countryContextMenu, setCountryContextMenu] = useState<CountryContextMenuState | null>(null);
  const [countryActionToast, setCountryActionToast] = useState<string | null>(null);
  const geoCountries = useGeoStore((s) => s.countries);
  const openCountryDossier = useUiStore((s) => s.openCountryDossier);
  const setSelectedCountryCode = useUiStore((s) => s.setSelectedCountryCode);
  const [perf, setPerf] = useState<GlobePerfTelemetry | null>(null);
  const [cameraCommand, setCameraCommand] = useState<{
    type: "reset" | "focus";
    target?: [number, number, number];
    nonce: number;
  } | null>(null);

  const activeInspected = inspectedEntity !== undefined ? inspectedEntity : localInspected;
  const setInspected = useCallback(
    (entity: InspectedGlobeEntity | null) => {
      if (onInspectEntity) onInspectEntity(entity);
      else setLocalInspected(entity);
    },
    [onInspectEntity]
  );

  const theme = GLOBE_THEMES[themeId];
  const hasIllustrative = useMemo(() => hasAnyIllustrativeGeo(nodes), [nodes]);
  const activeCircuitCount = useMemo(
    () =>
      Object.values(circuits).filter((c) => c.status !== "closed" && c.status !== "failed").length,
    [circuits]
  );
  const activeTrafficArcCount = useMemo(
    () =>
      links.filter((l) => l.kind !== "logical" && (linkThroughputBps[l.id] ?? 0) > 0).length,
    [links, linkThroughputBps]
  );
  const severedCablesCount = useMemo(
    () => cables.filter((c) => c.status === "severed").length,
    [cables]
  );
  const activeCensoredCount = useMemo(
    () => Object.values(censorship).filter((c) => c.mode !== "off").length,
    [censorship]
  );

  // Merge local camera commands with external focus commands (cable sever, attack/defence, Viva)
  const effectiveCameraCommand = useMemo(() => {
    const extCmd = externalCameraFocus
      ? {
          type: "focus" as const,
          target: latLonToCartesian(
            externalCameraFocus.lat,
            externalCameraFocus.lon,
            GLOBE_RADIUS
          ),
          nonce: externalCameraFocus.nonce,
        }
      : null;
    if (!cameraCommand) return extCmd;
    if (!extCmd) return cameraCommand;
    return extCmd.nonce >= cameraCommand.nonce ? extCmd : cameraCommand;
  }, [cameraCommand, externalCameraFocus]);

  const handleResetView = useCallback(() => {
    setCameraCommand({ type: "reset", nonce: Date.now() });
  }, []);

  const handleFocusCoords = useCallback((lat: number, lon: number) => {
    const target = latLonToCartesian(lat, lon, GLOBE_RADIUS);
    setCameraCommand({ type: "focus", target, nonce: Date.now() });
  }, []);

  const handleFocusSelected = useCallback(() => {
    if (!selectedNodeId) return;
    const node = nodes.find((n) => n.id === selectedNodeId);
    if (!node) return;
    const { geo } = resolveNodeGlobeGeo(node);
    handleFocusCoords(geo.lat, geo.lon);
  }, [selectedNodeId, nodes, handleFocusCoords]);

  const handleClickLink = useCallback(
    (linkId: string) => {
      const link = links.find((l) => l.id === linkId);
      const phys = linkPhysics[linkId] ?? null;
      const nodeA = link ? geoNodes[link.a] ?? null : null;
      const nodeB = link ? geoNodes[link.b] ?? null : null;
      const matchingXray =
        link && circuitXrays.length > 0
          ? circuitXrays.find(
              (cx) => cx.hop_node_ids.includes(link.a) && cx.hop_node_ids.includes(link.b)
            ) ?? circuitXrays[0]
          : null;
      setInspected({
        kind: "link",
        linkId,
        physics: phys,
        nodeA,
        nodeB,
        throughputBps: linkThroughputBps[linkId] ?? 0,
        circuitXray: matchingXray,
      });
    },
    [links, linkPhysics, geoNodes, linkThroughputBps, circuitXrays, setInspected]
  );

  const handleClickCircuit = useCallback(
    (xray: CircuitOnionXRayModel) => {
      setInspected({
        kind: "circuit",
        xray,
      });
    },
    [setInspected]
  );

  return (
    <div
      onContextMenu={(e) => e.preventDefault()}
      onClick={() => {
        if (countryContextMenu) setCountryContextMenu(null);
      }}
      data-testid={compactHud ? "mini-globe-viewport" : "globe-viewport"}
      data-globe-theme={themeId}
      className={`relative h-full ${minHeightClass} w-full overflow-hidden rounded-lg border border-onyx-border`}
      style={{ backgroundColor: theme.voidBg }}
    >
      {/* 3D WebGL Canvas (React Three Fiber) */}
      {webglAvailable ? (
        <CanvasErrorBoundary>
          <Canvas
            dpr={lightweightMode ? [1, 1.25] : [1, 2]}
            gl={{
              antialias: !lightweightMode,
              powerPreference: "high-performance",
              alpha: false,
            }}
            camera={{ position: [0, 1.35, 5.2], fov: 42, near: 0.1, far: 100 }}
          >
            <GlobeScene
              nodes={nodes}
              links={links}
              nodeRuntime={nodeRuntime}
              circuits={circuits}
              partitions={partitions}
              linkThroughputBps={linkThroughputBps}
              selectedNodeId={selectedNodeId}
              selectedLinkId={selectedLinkId}
              lightweightMode={lightweightMode}
              showArcs={showArcs}
              showLogicalArcs={showLogicalArcs}
              showLabels={showLabels}
              autoRotate={autoRotate}
              repositionMode={repositionMode}
              themeId={themeId}
              showSubseaCables={showSubseaCables}
              showSatellites={showSatellites}
              showJurisdictionOverlay={showJurisdictionOverlay}
              showConfluxOverlay={showConfluxOverlay}
              cables={cables}
              satellites={satellites}
              countries={geoCountries}
              censorship={censorship}
              linkPhysics={linkPhysics}
              conflux={conflux}
              activeCommands={activeCommands}
              bgpHijack={bgpHijack}
              rpkiDefense={rpkiDefense}
              onionPow={onionPow}
              circuitPadding={circuitPadding}
              circuitXrays={circuitXrays}
              liveWorld={liveWorld}
              agencyTradecraft={agencyTradecraft}
              cameraCommand={effectiveCameraCommand}
              onSelectNode={onSelectNode}
              onRepositionNode={onRepositionNode}
              onClickCable={(cable) => {
                setInspected({ kind: "cable", cable });
                handleFocusCoords(cable.midpoint.lat, cable.midpoint.lon);
              }}
              onClickSatellite={(satellite) => {
                setInspected({ kind: "satellite", satellite });
                handleFocusCoords(satellite.base_lat_deg, satellite.base_lon_deg);
              }}
              onClickLink={handleClickLink}
              onClickCircuit={handleClickCircuit}
              onDoubleClickCountry={(picked) => {
                setCountryContextMenu(null);
                setSelectedCountryCode(picked.code);
                openCountryDossier(picked.code);
                handleFocusCoords(picked.lat, picked.lon);
              }}
              onContextMenuCountry={(picked, clientX, clientY) => {
                setSelectedCountryCode(picked.code);
                setCountryContextMenu({
                  countryCode: picked.code,
                  countryName: picked.name,
                  lat: picked.lat,
                  lon: picked.lon,
                  x: clientX,
                  y: clientY,
                });
              }}
              onPerfUpdate={setPerf}
            />
          </Canvas>
        </CanvasErrorBoundary>
      ) : (
        <div
          data-testid="globe-webgl-fallback"
          className="flex h-full flex-col items-center justify-center gap-2 p-6 text-center font-mono text-xs text-slate-400"
        >
          <Globe2 className="h-8 w-8 text-cyan-400/70" />
          <div className="text-slate-200">3D WebGL context unavailable in this environment</div>
          <div className="max-w-md text-[11px] text-slate-500">
            Globe Mode theme ({theme.label}), Natural Earth borders, submarine cable/satellite
            failover, censorship lab, and shared node selection remain active.
          </div>
        </div>
      )}

      {/* Top HUD Bar */}
      <div className="pointer-events-none absolute inset-x-3 top-3 flex flex-wrap items-start justify-between gap-2">
        <div className="flex flex-col items-start gap-1.5">
          {!compactHud && hasIllustrative && (
            <div
              data-testid="illustrative-geo-watermark"
              title="One or more visible lab nodes use illustrative coordinates rather than real geographic locations."
              className="pointer-events-auto inline-flex items-center gap-1.5 rounded border border-amber-500/60 bg-amber-950/80 px-2.5 py-1 font-mono text-[10px] font-bold uppercase tracking-widest text-amber-200 backdrop-blur-sm"
            >
              <Globe2 className="h-3.5 w-3.5 text-amber-300" />
              ILLUSTRATIVE GEOGRAPHY
            </div>
          )}
          <div className="flex flex-wrap items-center gap-1.5">
            {!compactHud && topologyName && (
              <span className="rounded border border-onyx-border bg-onyx-panel/85 px-2 py-0.5 font-mono text-[10px] text-slate-200 backdrop-blur-sm">
                {topologyName} {topologyVersion !== null ? `(v${topologyVersion})` : ""}
              </span>
            )}
            {!compactHud && (
              <span
                data-testid="globe-active-theme-badge"
                className="rounded border border-slate-700 bg-onyx-panel/90 px-2 py-0.5 font-mono text-[10px] text-slate-200 backdrop-blur-sm"
              >
                {theme.label}
              </span>
            )}
            {!compactHud && lightweightMode && (
              <span
                data-testid="globe-lightweight-badge"
                className="rounded border border-cyan-700/60 bg-cyan-950/75 px-2 py-0.5 font-mono text-[10px] text-cyan-200 backdrop-blur-sm"
              >
                LIGHTWEIGHT FX
              </span>
            )}
            {conflux.enabled && (
              <span
                data-testid="globe-conflux-badge"
                className="rounded border border-fuchsia-500/70 bg-fuchsia-950/80 px-2 py-0.5 font-mono text-[10px] text-fuchsia-200 backdrop-blur-sm"
              >
                CONFLUX 2× (+{conflux.gain_pct ?? 0}%)
              </span>
            )}
            {bgpHijack?.active && (
              <span
                data-testid="globe-bgp-hijack-badge"
                className="rounded border border-rose-500 bg-rose-950/90 px-2 py-0.5 font-mono text-[10px] font-bold text-rose-100 backdrop-blur-sm"
              >
                BGP HIJACK: {bgpHijack.rogue_as} ({bgpHijack.announced_prefix})
                {bgpHijack.asymmetric_raptor ? " · RAPTOR ACK" : ""}
              </span>
            )}
            {bgpHijack?.status === "deflected" && (
              <span
                data-testid="globe-rpki-deflected-badge"
                className="rounded border border-emerald-400 bg-emerald-950/90 px-2 py-0.5 font-mono text-[10px] font-bold text-emerald-100 backdrop-blur-sm"
              >
                RPKI ROV DEFLECTED: {bgpHijack.rogue_as}
              </span>
            )}
            {bgpHijack?.status === "evacuated" && rpkiDefense?.evacuated_circuit && (
              <span
                data-testid="globe-rpki-evacuated-badge"
                className="rounded border border-emerald-400 bg-emerald-950/90 px-2 py-0.5 font-mono text-[10px] font-bold text-emerald-100 backdrop-blur-sm"
              >
                EVACUATED → {rpkiDefense.evacuated_circuit.new_guard_name} (
                {rpkiDefense.evacuated_circuit.new_guard_as})
              </span>
            )}
            {onionPow?.flood_active && (
              <span
                data-testid="globe-onion-flood-badge"
                className="rounded border border-rose-500 bg-rose-950/90 px-2 py-0.5 font-mono text-[10px] font-bold text-rose-100 backdrop-blur-sm"
              >
                ONION FLOOD: {onionPow.flood_rate_rps}/s · SURVIVAL{" "}
                {onionPow.legit_survival_pct.toFixed(1)}%
              </span>
            )}
            {onionPow?.pow_enabled && (
              <span
                data-testid="globe-onion-pow-badge"
                className="rounded border border-cyan-400 bg-cyan-950/90 px-2 py-0.5 font-mono text-[10px] font-bold text-cyan-100 backdrop-blur-sm"
              >
                EQUI-X PoW: EFFORT {onionPow.suggested_effort} ·{" "}
                {onionPow.legit_survival_latency_ms.toFixed(0)} ms
              </span>
            )}
            {circuitPadding?.enabled && (
              <span
                data-testid="globe-circpad-badge"
                className="rounded border border-violet-400 bg-violet-950/90 px-2 py-0.5 font-mono text-[10px] font-bold text-violet-100 backdrop-blur-sm"
              >
                CIRCPAD: {circuitPadding.current_state} · +{circuitPadding.padding_overhead_pct.toFixed(1)}%
              </span>
            )}
            {!compactHud && circuitXrays.length > 0 && (
              <button
                type="button"
                data-testid="globe-inspect-circuit-xray-btn"
                onClick={() => handleClickCircuit(circuitXrays[0])}
                className="pointer-events-auto rounded border border-cyan-500/80 bg-cyan-950/85 px-2 py-0.5 font-mono text-[10px] font-semibold text-cyan-100 backdrop-blur-sm hover:bg-cyan-900"
              >
                Onion-Peel X-Ray ({circuitXrays.length})
              </button>
            )}
            {rpkiDefense?.enabled && (
              <span
                data-testid="globe-rpki-active-badge"
                className="rounded border border-emerald-500/70 bg-emerald-950/80 px-2 py-0.5 font-mono text-[10px] text-emerald-200 backdrop-blur-sm"
              >
                RPKI/ROV + COUNTER-RAPTOR ON
              </span>
            )}
            {activeCommands.length > 0 && (
              <span
                data-testid="globe-active-commands-badge"
                className="rounded border border-rose-500/70 bg-rose-950/80 px-2 py-0.5 font-mono text-[10px] text-rose-200 backdrop-blur-sm"
              >
                LIVE VFX: {activeCommands.length}
              </span>
            )}
            {!compactHud && repositionMode && selectedNodeId && (
              <span
                data-testid="globe-reposition-banner"
                className="rounded border border-emerald-500/80 bg-emerald-950/85 px-2 py-0.5 font-mono text-[10px] text-emerald-200 backdrop-blur-sm"
              >
                CLICK GLOBE SURFACE TO PLACE SELECTED NODE
              </span>
            )}
            {!compactHud && (
              <span className="rounded border border-cyan-800/60 bg-slate-950/80 px-2 py-0.5 font-mono text-[9px] text-cyan-200/90 backdrop-blur-sm">
                Right-click country: configure · Double-click: Network Dossier
              </span>
            )}
            {countryActionToast && (
              <span className="rounded border border-emerald-500/70 bg-emerald-950/85 px-2 py-0.5 font-mono text-[10px] text-emerald-200 backdrop-blur-sm">
                {countryActionToast}
              </span>
            )}
          </div>
          {/* Live End-to-End Correlation Risk Alert Banner on BGP / RAPTOR Hijack */}
          {bgpHijack?.active && bgpHijack.correlation_risk_alert && (
            <div
              role="alert"
              data-testid={compactHud ? "mini-globe-correlation-alert" : "globe-correlation-alert"}
              className="pointer-events-auto max-w-md rounded border border-rose-500/90 bg-rose-950/90 px-2.5 py-1.5 font-mono text-[10px] text-rose-100 shadow-lg backdrop-blur-sm"
            >
              <div className="font-bold uppercase tracking-wider text-rose-300">
                ⚠ {bgpHijack.correlation_risk_alert.title}
              </div>
              <div className="mt-0.5 text-[9px] text-rose-100/90">
                {bgpHijack.correlation_risk_alert.detail} (+{bgpHijack.detour_added_rtt_ms} ms)
              </div>
            </div>
          )}
        </div>

        {/* Right Controls: Theme Switcher + Layer Toggles + Orbital Shell Quick Toggles */}
        {!compactHud && (
        <div className="pointer-events-auto flex flex-col items-end gap-1.5">
          <div className="flex flex-wrap items-center justify-end gap-1">
            {onThemeChange && (
              <label className="inline-flex items-center gap-1 rounded border border-onyx-border bg-onyx-panel/90 px-1.5 py-0.5 font-mono text-[10px] text-slate-200 backdrop-blur-sm">
                <Palette className="h-3 w-3 text-cyan-300" />
                <select
                  aria-label="Globe Visual Theme"
                  data-testid="globe-theme-select"
                  value={themeId}
                  onChange={(e) => onThemeChange(e.target.value as GlobeThemeId)}
                  className="bg-transparent font-mono text-[10px] text-slate-100 focus:outline-none"
                >
                  {GLOBE_THEME_LIST.map((t) => (
                    <option key={t.id} value={t.id} className="bg-slate-950 text-slate-100">
                      {t.label}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <button
              type="button"
              title="Reset camera view"
              onClick={handleResetView}
              className="inline-flex items-center gap-1 rounded border border-onyx-border bg-onyx-panel/90 px-2 py-1 font-mono text-[10px] text-slate-200 backdrop-blur-sm hover:border-cyan-500/70 hover:text-cyan-200"
            >
              <RotateCcw className="h-3 w-3" />
              Reset
            </button>
            <button
              type="button"
              title="Focus camera on selected node"
              disabled={!selectedNodeId}
              onClick={handleFocusSelected}
              className="inline-flex items-center gap-1 rounded border border-onyx-border bg-onyx-panel/90 px-2 py-1 font-mono text-[10px] text-slate-200 backdrop-blur-sm hover:border-cyan-500/70 hover:text-cyan-200 disabled:opacity-40"
            >
              <Crosshair className="h-3 w-3" />
              Focus
            </button>
            <button
              type="button"
              title="Click anywhere on the Earth surface to reposition the selected node"
              disabled={!selectedNodeId}
              onClick={onToggleRepositionMode}
              className={`inline-flex items-center gap-1 rounded border px-2 py-1 font-mono text-[10px] backdrop-blur-sm disabled:opacity-40 ${
                repositionMode
                  ? "border-emerald-400 bg-emerald-950/85 text-emerald-200"
                  : "border-onyx-border bg-onyx-panel/90 text-slate-200 hover:border-cyan-500/70"
              }`}
            >
              <MapPin className="h-3 w-3" />
              Place
            </button>
            <button
              type="button"
              title="Toggle deployable link arcs"
              onClick={() => setShowArcs((v) => !v)}
              className={`inline-flex items-center gap-1 rounded border px-2 py-1 font-mono text-[10px] backdrop-blur-sm ${
                showArcs
                  ? "border-cyan-600/70 bg-cyan-950/60 text-cyan-200"
                  : "border-onyx-border bg-onyx-panel/90 text-slate-400"
              }`}
            >
              <GitBranch className="h-3 w-3" />
              Arcs
            </button>
            <button
              type="button"
              title="Toggle logical (non-deployed) link arcs"
              onClick={() => setShowLogicalArcs((v) => !v)}
              className={`inline-flex items-center gap-1 rounded border px-2 py-1 font-mono text-[10px] backdrop-blur-sm ${
                showLogicalArcs
                  ? "border-violet-500/70 bg-violet-950/60 text-violet-200"
                  : "border-onyx-border bg-onyx-panel/90 text-slate-400"
              }`}
            >
              Logical
            </button>
            <button
              type="button"
              title="Toggle node labels (auto-LOD when > 24 nodes)"
              onClick={() => setShowLabels((v) => !v)}
              className={`inline-flex items-center gap-1 rounded border px-2 py-1 font-mono text-[10px] backdrop-blur-sm ${
                showLabels
                  ? "border-cyan-600/70 bg-cyan-950/60 text-cyan-200"
                  : "border-onyx-border bg-onyx-panel/90 text-slate-400"
              }`}
            >
              <Tag className="h-3 w-3" />
              Labels
            </button>
            <button
              type="button"
              title="Toggle gentle globe auto-rotation"
              onClick={() => setAutoRotate((v) => !v)}
              className={`inline-flex items-center gap-1 rounded border px-2 py-1 font-mono text-[10px] backdrop-blur-sm ${
                autoRotate
                  ? "border-cyan-600/70 bg-cyan-950/60 text-cyan-200"
                  : "border-onyx-border bg-onyx-panel/90 text-slate-400"
              }`}
            >
              <Eye className="h-3 w-3" />
              Spin
            </button>
          </div>

          {/* Phase 14 Geo-Infrastructure Layer & Orbital Shell Bar */}
          {(onToggleSubseaCables || onToggleSatellites || onToggleSatelliteShell) && (
            <div className="flex flex-wrap items-center justify-end gap-1">
              {onToggleSubseaCables && (
                <button
                  type="button"
                  onClick={onToggleSubseaCables}
                  className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 font-mono text-[10px] backdrop-blur-sm ${
                    showSubseaCables
                      ? "border-sky-500/70 bg-sky-950/70 text-sky-200"
                      : "border-onyx-border bg-onyx-panel/90 text-slate-400"
                  }`}
                >
                  <Cable className="h-3 w-3" />
                  Cables{severedCablesCount > 0 ? ` (${severedCablesCount} cut)` : ""}
                </button>
              )}
              {onToggleSatellites && (
                <button
                  type="button"
                  onClick={onToggleSatellites}
                  className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 font-mono text-[10px] backdrop-blur-sm ${
                    showSatellites
                      ? "border-indigo-500/70 bg-indigo-950/70 text-indigo-200"
                      : "border-onyx-border bg-onyx-panel/90 text-slate-400"
                  }`}
                >
                  <Radio className="h-3 w-3" />
                  Satellites
                </button>
              )}
              {onToggleJurisdictionOverlay && (
                <button
                  type="button"
                  onClick={onToggleJurisdictionOverlay}
                  className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 font-mono text-[10px] backdrop-blur-sm ${
                    showJurisdictionOverlay
                      ? "border-amber-500/70 bg-amber-950/70 text-amber-200"
                      : "border-onyx-border bg-onyx-panel/90 text-slate-400"
                  }`}
                >
                  <ShieldAlert className="h-3 w-3" />
                  5/9/14-Eyes
                </button>
              )}
              {onToggleConfluxOverlay && (
                <button
                  type="button"
                  onClick={onToggleConfluxOverlay}
                  className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 font-mono text-[10px] backdrop-blur-sm ${
                    showConfluxOverlay
                      ? "border-fuchsia-500/70 bg-fuchsia-950/70 text-fuchsia-200"
                      : "border-onyx-border bg-onyx-panel/90 text-slate-400"
                  }`}
                >
                  <Split className="h-3 w-3" />
                  Conflux
                </button>
              )}
              {onToggleSatelliteShell &&
                satelliteShells &&
                (["LEO", "MEO", "GEO"] as OrbitalShell[]).map((shell) => {
                  const sInfo = satelliteShells[shell];
                  const isOn = sInfo?.status === "operational";
                  return (
                    <button
                      key={shell}
                      type="button"
                      disabled={mutatingGeo}
                      data-testid={`globe-shell-toggle-${shell}`}
                      title={`Toggle ${shell} orbital shell ON/OFF mid-simulation`}
                      onClick={() => onToggleSatelliteShell(shell)}
                      className={`rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold backdrop-blur-sm disabled:opacity-50 ${
                        isOn
                          ? "border-emerald-500/70 bg-emerald-950/70 text-emerald-200 hover:bg-emerald-900/70"
                          : "border-rose-600/70 bg-rose-950/70 text-rose-300 hover:bg-rose-900/70"
                      }`}
                    >
                      {shell}:{isOn ? "ON" : "OFF"}
                    </button>
                  );
                })}
            </div>
          )}
        </div>
        )}
      </div>

      {/* Live Telemetry & Onion-Peel Popover (when user clicks any arc, cable, or satellite) */}
      {activeInspected && (
        <ArcInspectorPopover
          entity={activeInspected}
          mutating={mutatingGeo}
          onClose={() => setInspected(null)}
          onFocus={handleFocusCoords}
          onToggleCable={(cableId, nextStatus) => {
            onToggleCable?.(cableId, nextStatus);
            setInspected(null);
          }}
          onToggleSatellite={(satId, nextStatus) => {
            onToggleSatellite?.(satId, nextStatus);
            setInspected(null);
          }}
        />
      )}

      {/* Bottom-Left Real Renderer Telemetry Strip */}
      <div
        data-testid="globe-telemetry-hud"
        className="pointer-events-none absolute bottom-3 left-3 flex flex-wrap items-center gap-2 rounded border border-onyx-border bg-onyx-panel/85 px-2.5 py-1 font-mono text-[10px] text-slate-300 backdrop-blur-sm"
      >
        <span data-testid="globe-node-count">Nodes: {nodes.length}</span>
        <span className="text-slate-600">·</span>
        <span data-testid="globe-link-count">Links: {links.length}</span>
        <span className="text-slate-600">·</span>
        <span data-testid="globe-circuit-count">Circuits: {activeCircuitCount}</span>
        <span className="text-slate-600">·</span>
        <span data-testid="globe-traffic-arcs">Active Flows: {activeTrafficArcCount}</span>
        {cables.length > 0 && (
          <>
            <span className="text-slate-600">·</span>
            <span data-testid="globe-cable-count">
              Cables: {cables.length - severedCablesCount}/{cables.length}
            </span>
          </>
        )}
        {activeCensoredCount > 0 && (
          <>
            <span className="text-slate-600">·</span>
            <span className="text-rose-300">DPI: {activeCensoredCount}</span>
          </>
        )}
        {liveWorld?.enabled && (
          <>
            <span className="text-slate-600">·</span>
            <span data-testid="globe-hud-live-world" className="text-emerald-300">
              Onionoo: {liveWorld.total_relays.toLocaleString()} relays
            </span>
          </>
        )}
        {agencyTradecraft && agencyTradecraft.active_attack_count > 0 && (
          <>
            <span className="text-slate-600">·</span>
            <span data-testid="globe-hud-agency-alert" className="text-rose-300">
              {agencyTradecraft.profile_short_label}: {agencyTradecraft.active_attack_count} active
            </span>
          </>
        )}
        {perf && (
          <>
            <span className="text-slate-600">·</span>
            <span data-testid="globe-fps" className="text-cyan-300">
              {perf.fps} FPS ({perf.frameTimeMs} ms)
            </span>
            <span className="text-slate-600">·</span>
            <span data-testid="globe-draw-calls">Draws: {perf.drawCalls}</span>
            <span className="text-slate-600">·</span>
            <span className="uppercase text-slate-400">LOD: {perf.lodTier}</span>
          </>
        )}
      </div>

      {/* Bottom-Right Collapsible Visual Legend */}
      {!compactHud && (
      <div className="absolute bottom-3 right-3 flex flex-col items-end gap-1.5">
        {legendOpen && (
          <div className="w-80 rounded-lg border border-onyx-border bg-onyx-panel/95 p-3 font-mono text-[10px] text-slate-300 shadow-xl backdrop-blur-md">
            <div className="mb-1.5 font-semibold uppercase tracking-wider text-cyan-300">
              Glyph, Transport & Jurisdiction Legend
            </div>
            <div className="grid grid-cols-2 gap-1 text-[10px]">
              <span>● Sphere: Tor Client</span>
              <span>◆ Octahedron: G/M/E Relay</span>
              <span>◈ Octa+Ring: Bridge</span>
              <span>■ Cube: Dir Authority</span>
              <span>◎ Torus: Onion Service</span>
              <span>□ Box: Router/Server/Obs</span>
              <span className="text-rose-300">◉ Red Halo: Adversary</span>
              <span className="text-sky-300">━ Cyan: Subsea Cable</span>
              <span className="text-rose-400">━ Red: Severed / DPI Block</span>
              <span className="text-emerald-300">━ Green: WebTunnel Bypass</span>
              <span className="text-fuchsia-300">═ Dual Arc: Conflux 2×</span>
              <span className="text-amber-300">✦ Orbit: LEO/MEO/GEO Sat</span>
              <span className="text-rose-400">⤹ Crimson: BGP Hijack</span>
              <span className="text-amber-400">⤸ Amber: RAPTOR ACK</span>
              <span className="text-emerald-300">⬡ Shield: RPKI / Evac</span>
              <span className="text-red-400">✦ Red Swarm: Intro Flood</span>
              <span className="text-cyan-300">⬢ Cyan Shield: Equi-X PoW</span>
            </div>
            <div className="mt-2 border-t border-slate-800 pt-1.5">
              <div className="mb-1 text-[9px] uppercase text-slate-400">Shared Runtime Status</div>
              <div className="flex flex-wrap gap-1.5">
                {(
                  ["defined", "starting", "running", "degraded", "isolated", "failed"] as const
                ).map((st) => {
                  const vis = NODE_STATUS_VISUALS[st];
                  return (
                    <span key={st} className="inline-flex items-center gap-1">
                      <span
                        className="h-2 w-2 rounded-full"
                        style={{ backgroundColor: vis.hex }}
                      />
                      <span>{st}</span>
                    </span>
                  );
                })}
              </div>
            </div>
          </div>
        )}
        <button
          type="button"
          onClick={() => setLegendOpen((v) => !v)}
          className="inline-flex items-center gap-1 rounded border border-onyx-border bg-onyx-panel/90 px-2 py-1 font-mono text-[10px] text-slate-300 backdrop-blur-sm hover:border-cyan-500/70 hover:text-cyan-200"
        >
          <Info className="h-3 w-3" />
          Legend
        </button>
      </div>
      )}

      {countryContextMenu && (
        <CountryContextMenu
          menu={countryContextMenu}
          onClose={() => setCountryContextMenu(null)}
          onNotify={(msg) => {
            setCountryActionToast(msg);
            window.setTimeout(() => setCountryActionToast(null), 5000);
          }}
        />
      )}
    </div>
  );
}
