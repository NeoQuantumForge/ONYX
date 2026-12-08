import { Component, useCallback, useMemo, useState, type ReactNode } from "react";
import { Canvas } from "@react-three/fiber";
import {
  Crosshair,
  Eye,
  GitBranch,
  Globe2,
  Info,
  MapPin,
  RotateCcw,
  Tag,
} from "lucide-react";
import type {
  NodeRuntimeRecord,
  RuntimeCircuitRecord,
  RuntimePartitionRecord,
} from "../stores/runtimeStore";
import type { LinkModel, NodeModel } from "../types/api";
import { GlobeScene, type GlobePerfTelemetry } from "./GlobeScene";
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
}: GlobeViewportProps) {
  const webglAvailable = useMemo(() => detectWebGLSupport(), []);
  const [showArcs, setShowArcs] = useState(true);
  const [showLogicalArcs, setShowLogicalArcs] = useState(false);
  const [showLabels, setShowLabels] = useState(true);
  const [autoRotate, setAutoRotate] = useState(false);
  const [legendOpen, setLegendOpen] = useState(false);
  const [perf, setPerf] = useState<GlobePerfTelemetry | null>(null);
  const [cameraCommand, setCameraCommand] = useState<{
    type: "reset" | "focus";
    target?: [number, number, number];
    nonce: number;
  } | null>(null);

  const hasIllustrative = useMemo(() => hasAnyIllustrativeGeo(nodes), [nodes]);
  const activeCircuitCount = useMemo(
    () =>
      Object.values(circuits).filter((c) => c.status !== "closed" && c.status !== "failed").length,
    [circuits]
  );
  const activeTrafficArcCount = useMemo(
    () =>
      links.filter(
        (l) => l.kind !== "logical" && (linkThroughputBps[l.id] ?? 0) > 0
      ).length,
    [links, linkThroughputBps]
  );

  const handleResetView = useCallback(() => {
    setCameraCommand({ type: "reset", nonce: Date.now() });
  }, []);

  const handleFocusSelected = useCallback(() => {
    if (!selectedNodeId) return;
    const node = nodes.find((n) => n.id === selectedNodeId);
    if (!node) return;
    const { geo } = resolveNodeGlobeGeo(node);
    const target = latLonToCartesian(geo.lat, geo.lon, GLOBE_RADIUS);
    setCameraCommand({ type: "focus", target, nonce: Date.now() });
  }, [selectedNodeId, nodes]);

  return (
    <div
      data-testid="globe-viewport"
      className="relative h-full min-h-[460px] w-full overflow-hidden rounded-lg border border-onyx-border bg-[#050912]"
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
              cameraCommand={cameraCommand}
              onSelectNode={onSelectNode}
              onRepositionNode={onRepositionNode}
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
            Globe Mode topology projection, illustrative-geography checks, runtime status encoding,
            and shared node selection remain active.
          </div>
        </div>
      )}

      {/* Top HUD Bar: Illustrative Geography Watermark & Camera Controls (non-overlapping flex layout) */}
      <div className="pointer-events-none absolute inset-x-3 top-3 flex flex-wrap items-start justify-between gap-2">
        <div className="flex flex-col items-start gap-1.5">
          {hasIllustrative && (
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
            {topologyName && (
              <span className="rounded border border-onyx-border bg-onyx-panel/85 px-2 py-0.5 font-mono text-[10px] text-slate-200 backdrop-blur-sm">
                {topologyName} {topologyVersion !== null ? `(v${topologyVersion})` : ""}
              </span>
            )}
            {lightweightMode && (
              <span
                data-testid="globe-lightweight-badge"
                className="rounded border border-cyan-700/60 bg-cyan-950/75 px-2 py-0.5 font-mono text-[10px] text-cyan-200 backdrop-blur-sm"
              >
                LIGHTWEIGHT FX
              </span>
            )}
            {repositionMode && selectedNodeId && (
              <span
                data-testid="globe-reposition-banner"
                className="rounded border border-emerald-500/80 bg-emerald-950/85 px-2 py-0.5 font-mono text-[10px] text-emerald-200 backdrop-blur-sm"
              >
                CLICK GLOBE SURFACE TO PLACE SELECTED NODE
              </span>
            )}
          </div>
        </div>

        <div className="pointer-events-auto flex flex-wrap items-center justify-end gap-1.5">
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
      </div>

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
      <div className="absolute bottom-3 right-3 flex flex-col items-end gap-1.5">
        {legendOpen && (
          <div className="w-72 rounded-lg border border-onyx-border bg-onyx-panel/95 p-3 font-mono text-[10px] text-slate-300 shadow-xl backdrop-blur-md">
            <div className="mb-1.5 font-semibold uppercase tracking-wider text-cyan-300">
              Glyph & Status Legend (NETWORK_MODEL §1.2)
            </div>
            <div className="grid grid-cols-2 gap-1 text-[10px]">
              <span>● Sphere: Tor Client</span>
              <span>◆ Octahedron: G/M/E Relay</span>
              <span>◈ Octa+Ring: Bridge</span>
              <span>■ Cube: Dir Authority</span>
              <span>◎ Torus: Onion Service</span>
              <span>□ Box: Router/Server/Obs</span>
              <span className="text-rose-300">◉ Red Halo: Adversary</span>
              <span className="text-amber-300">◌ Translucent: SIM</span>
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
    </div>
  );
}
