import { useMemo, useRef, useState } from "react";
import {
  Columns2,
  Compass,
  GripHorizontal,
  Maximize2,
  Minimize2,
  PanelBottom,
  X,
} from "lucide-react";
import { GlobeViewport } from "../../network-visualization";
import { useGeoStore } from "../../stores/geoStore";
import { useRuntimeStore } from "../../stores/runtimeStore";
import { useSystemStore } from "../../stores/systemStore";
import { useTopologyStore } from "../../stores/topologyStore";
import { useUiStore, type MiniGlobeDock } from "../../stores/uiStore";
import { AgencyTradecraftControls } from "./AgencyTradecraftControls";
import { BgpRaptorControls } from "./BgpRaptorControls";
import { CircuitPaddingControls } from "./CircuitPaddingControls";
import { OnionPowControls } from "./OnionPowControls";
import { ResearchBundleExportButton } from "./ResearchBundleExportButton";

const DOCK_CYCLE: MiniGlobeDock[] = ["bottom-right", "bottom-left", "top-right"];

function dockClasses(dock: MiniGlobeDock): string {
  switch (dock) {
    case "bottom-left":
      return "bottom-11 left-64";
    case "top-right":
      return "top-16 right-4";
    case "bottom-right":
    default:
      return "bottom-11 right-4";
  }
}

function useSharedGlobeCanvasProps() {
  const health = useSystemStore((s) => s.health);
  const resources = useSystemStore((s) => s.resources);
  const activeTopology = useTopologyStore((s) => s.activeTopology);
  const version = useTopologyStore((s) => s.version);
  const nodesMap = useTopologyStore((s) => s.nodes);
  const linksMap = useTopologyStore((s) => s.links);
  const selectedLinkId = useTopologyStore((s) => s.selectedLinkId);

  const selectedNodeId = useUiStore((s) => s.selectedNodeId);
  const setSelectedNodeId = useUiStore((s) => s.setSelectedNodeId);

  const nodeRuntime = useRuntimeStore((s) => s.nodeRuntime);
  const circuits = useRuntimeStore((s) => s.circuits);
  const partitions = useRuntimeStore((s) => s.partitions);
  const linkThroughputBps = useRuntimeStore((s) => s.linkThroughputBps);

  const themeId = useGeoStore((s) => s.theme);
  const showSubseaCables = useGeoStore((s) => s.showSubseaCables);
  const showSatellites = useGeoStore((s) => s.showSatellites);
  const showJurisdictionOverlay = useGeoStore((s) => s.showJurisdictionOverlay);
  const showConfluxOverlay = useGeoStore((s) => s.showConfluxOverlay);
  const cables = useGeoStore((s) => s.cables);
  const satellites = useGeoStore((s) => s.satellites);
  const satelliteShells = useGeoStore((s) => s.satelliteShells);
  const censorship = useGeoStore((s) => s.censorship);
  const geoNodes = useGeoStore((s) => s.nodes);
  const linkPhysics = useGeoStore((s) => s.linkPhysics);
  const conflux = useGeoStore((s) => s.conflux);
  const activeCommands = useGeoStore((s) => s.activeCommands);
  const bgpHijack = useGeoStore((s) => s.bgpHijack);
  const rpkiDefense = useGeoStore((s) => s.rpkiDefense);
  const onionPow = useGeoStore((s) => s.onionPow);
  const circuitPadding = useGeoStore((s) => s.circuitPadding);
  const circuitXrays = useGeoStore((s) => s.circuitXrays);
  const liveWorld = useGeoStore((s) => s.liveWorld);
  const agencyTradecraft = useGeoStore((s) => s.agencyTradecraft);
  const lastCameraFocus = useGeoStore((s) => s.lastCameraFocus);
  const mutatingGeo = useGeoStore((s) => s.mutating);
  const setTheme = useGeoStore((s) => s.setTheme);
  const toggleCable = useGeoStore((s) => s.toggleCable);
  const toggleSatellite = useGeoStore((s) => s.toggleSatellite);
  const toggleSatelliteShell = useGeoStore((s) => s.toggleSatelliteShell);

  const nodes = useMemo(() => Object.values(nodesMap), [nodesMap]);
  const links = useMemo(() => Object.values(linksMap), [linksMap]);

  const activeProfile =
    resources?.admission.profile ?? health?.active_profile ?? "lightweight";
  const lightweightMode = activeProfile === "lightweight";

  return {
    topologyName: activeTopology?.name ?? null,
    topologyVersion: version,
    nodes,
    links,
    nodeRuntime,
    circuits,
    partitions,
    linkThroughputBps,
    selectedNodeId,
    selectedLinkId,
    lightweightMode,
    repositionMode: false,
    onToggleRepositionMode: () => undefined,
    onSelectNode: setSelectedNodeId,
    onRepositionNode: () => undefined,
    themeId,
    showSubseaCables,
    showSatellites,
    showJurisdictionOverlay,
    showConfluxOverlay,
    cables,
    satellites,
    satelliteShells,
    censorship,
    geoNodes,
    linkPhysics,
    conflux,
    activeCommands,
    bgpHijack,
    rpkiDefense,
    onionPow,
    circuitPadding,
    circuitXrays,
    liveWorld,
    agencyTradecraft,
    externalCameraFocus: lastCameraFocus,
    mutatingGeo,
    onThemeChange: setTheme,
    onToggleCable: (cableId: string, nextStatus: "operational" | "severed") => {
      void toggleCable(cableId, nextStatus, activeTopology?.id ?? null);
    },
    onToggleSatellite: (satId: string, nextStatus: "operational" | "offline") => {
      void toggleSatellite(satId, nextStatus, activeTopology?.id ?? null);
    },
    onToggleSatelliteShell: (shell: "LEO" | "MEO" | "GEO") => {
      const current = satelliteShells[shell];
      const nextStatus = current?.status === "offline" ? "operational" : "offline";
      void toggleSatelliteShell(shell, nextStatus, activeTopology?.id ?? null);
    },
  };
}

/**
 * Floating, draggable & dockable Picture-in-Picture Mini-Globe Overlay.
 * Automatically unmounts / pauses its 3D Canvas when toggled OFF, when Split-View is ON,
 * or when already on #globe-mode so there is zero duplicate rendering cost.
 */
export function MiniGlobeOverlay() {
  const activeSection = useUiStore((s) => s.activeSection);
  const miniGlobeOpen = useUiStore((s) => s.miniGlobeOpen);
  const globeSplitView = useUiStore((s) => s.globeSplitView);
  const miniGlobeDock = useUiStore((s) => s.miniGlobeDock);
  const miniGlobePosition = useUiStore((s) => s.miniGlobePosition);
  const miniGlobeSize = useUiStore((s) => s.miniGlobeSize);
  const setMiniGlobeOpen = useUiStore((s) => s.setMiniGlobeOpen);
  const setGlobeSplitView = useUiStore((s) => s.setGlobeSplitView);
  const setMiniGlobeDock = useUiStore((s) => s.setMiniGlobeDock);
  const setMiniGlobePosition = useUiStore((s) => s.setMiniGlobePosition);
  const setMiniGlobeSize = useUiStore((s) => s.setMiniGlobeSize);
  const setActiveSection = useUiStore((s) => s.setActiveSection);
  const navigateWithContext = useUiStore((s) => s.navigateWithContext);
  const selectedCountryCode = useUiStore((s) => s.selectedCountryCode);

  const globeProps = useSharedGlobeCanvasProps();
  const dragRef = useRef<{ startX: number; startY: number; origX: number; origY: number } | null>(
    null
  );
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [dragging, setDragging] = useState(false);

  // Zero duplicate rendering cost: unmount completely when off, in Split-View, or on #globe-mode
  if (!miniGlobeOpen || globeSplitView || activeSection === "globe-mode") {
    return null;
  }

  const cycleDock = () => {
    const idx = DOCK_CYCLE.indexOf(miniGlobeDock);
    const next = DOCK_CYCLE[(idx + 1) % DOCK_CYCLE.length];
    setMiniGlobeDock(next);
  };

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest("button")) return;
    const rect = containerRef.current?.getBoundingClientRect();
    if (!rect) return;
    dragRef.current = {
      startX: e.clientX,
      startY: e.clientY,
      origX: rect.left,
      origY: rect.top,
    };
    setDragging(true);
    e.currentTarget.setPointerCapture(e.pointerId);
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!dragRef.current) return;
    const dx = e.clientX - dragRef.current.startX;
    const dy = e.clientY - dragRef.current.startY;
    const maxX = Math.max(16, window.innerWidth - 360);
    const maxY = Math.max(56, window.innerHeight - 240);
    const nextX = Math.min(maxX, Math.max(8, dragRef.current.origX + dx));
    const nextY = Math.min(maxY, Math.max(56, dragRef.current.origY + dy));
    setMiniGlobePosition({ x: nextX, y: nextY });
  };

  const handlePointerUp = () => {
    dragRef.current = null;
    setDragging(false);
  };

  const sizeClass = miniGlobeSize === "expanded" ? "w-[560px]" : "w-[420px]";
  const canvasHeightClass = miniGlobeSize === "expanded" ? "h-[310px]" : "h-[230px]";

  const positionStyle =
    miniGlobeDock === "floating" && miniGlobePosition
      ? { left: `${miniGlobePosition.x}px`, top: `${miniGlobePosition.y}px` }
      : undefined;

  return (
    <div
      ref={containerRef}
      data-testid="mini-globe-overlay"
      data-dock={miniGlobeDock}
      style={positionStyle}
      className={`fixed z-40 flex flex-col overflow-hidden rounded-lg border border-cyan-700/70 bg-onyx-panel/95 shadow-2xl shadow-black/80 backdrop-blur-md ${sizeClass} ${
        miniGlobeDock === "floating" ? "" : dockClasses(miniGlobeDock)
      }`}
    >
      {/* Draggable Title Bar */}
      <div
        data-testid="mini-globe-drag-handle"
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        className={`flex items-center justify-between gap-2 border-b border-onyx-border bg-slate-950/90 px-2.5 py-1.5 font-mono text-[10px] select-none ${
          dragging ? "cursor-grabbing" : "cursor-grab"
        }`}
      >
        <div className="flex min-w-0 items-center gap-1.5">
          <GripHorizontal className="h-3.5 w-3.5 shrink-0 text-slate-500" />
          <span className="truncate font-bold uppercase tracking-wider text-cyan-300">
            Live Mini-Globe PiP
          </span>
          {globeProps.bgpHijack.active && (
            <span className="rounded bg-rose-900/90 px-1 py-0.5 text-[8px] font-bold text-rose-100">
              BGP HIJACK
            </span>
          )}
          {globeProps.onionPow.flood_active && (
            <span className="rounded bg-rose-900/90 px-1 py-0.5 text-[8px] font-bold text-rose-100">
              ONION FLOOD
            </span>
          )}
          {globeProps.onionPow.pow_enabled && (
            <span className="rounded bg-cyan-900/90 px-1 py-0.5 text-[8px] font-bold text-cyan-100">
              EQUI-X PoW
            </span>
          )}
          {globeProps.circuitPadding.enabled && (
            <span className="rounded bg-violet-900/90 px-1 py-0.5 text-[8px] font-bold text-violet-100">
              CIRCPAD
            </span>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            title="Cycle dock corner"
            data-testid="mini-globe-dock-btn"
            onClick={cycleDock}
            className="rounded border border-slate-700 bg-onyx-bg p-1 text-slate-300 hover:border-cyan-500 hover:text-cyan-200"
          >
            <PanelBottom className="h-3 w-3" />
          </button>
          <button
            type="button"
            title={miniGlobeSize === "expanded" ? "Compact PiP size" : "Expand PiP size"}
            data-testid="mini-globe-size-btn"
            onClick={() =>
              setMiniGlobeSize(miniGlobeSize === "expanded" ? "compact" : "expanded")
            }
            className="rounded border border-slate-700 bg-onyx-bg p-1 text-slate-300 hover:border-cyan-500 hover:text-cyan-200"
          >
            {miniGlobeSize === "expanded" ? (
              <Minimize2 className="h-3 w-3" />
            ) : (
              <Maximize2 className="h-3 w-3" />
            )}
          </button>
          <button
            type="button"
            title="Switch to 50/50 Split-View"
            data-testid="mini-globe-split-btn"
            onClick={() => setGlobeSplitView(true)}
            className="rounded border border-slate-700 bg-onyx-bg p-1 text-slate-300 hover:border-cyan-500 hover:text-cyan-200"
          >
            <Columns2 className="h-3 w-3" />
          </button>
          <button
            type="button"
            title="Open Full Globe Mode"
            data-testid="mini-globe-full-btn"
            onClick={() => setActiveSection("globe-mode")}
            className="rounded border border-cyan-700/70 bg-cyan-950/60 px-1.5 py-0.5 text-[9px] text-cyan-200 hover:bg-cyan-900"
          >
            Full
          </button>
          <button
            type="button"
            title="Close Mini-Globe (pauses canvas)"
            data-testid="mini-globe-close-btn"
            onClick={() => setMiniGlobeOpen(false)}
            className="rounded border border-slate-700 bg-onyx-bg p-1 text-slate-400 hover:border-rose-500 hover:text-rose-200"
          >
            <X className="h-3 w-3" />
          </button>
        </div>
      </div>

      {/* Live 3D Globe Canvas */}
      <div className={`${canvasHeightClass} w-full shrink-0`}>
        <GlobeViewport
          {...globeProps}
          compactHud
          minHeightClass="min-h-0"
        />
      </div>

      {/* Compact Mini-Globe BGP/RAPTOR/RPKI, Onion Equi-X PoW, CIRCPAD & Bundle Export HUD */}
      <div className="max-h-[280px] space-y-2 overflow-y-auto border-t border-onyx-border bg-onyx-panel/95 p-2">
        {/* Deep-Link Telemetry & Experiment Strip */}
        <div className="flex flex-wrap items-center gap-1 font-mono text-[9px]">
          <span className="text-slate-400">
            Jump{selectedCountryCode ? ` (${selectedCountryCode})` : ""}:
          </span>
          <button
            type="button"
            onClick={() =>
              navigateWithContext("experiment-builder", {
                countryCode: selectedCountryCode,
                experimentTab: "comparisons",
              })
            }
            className="rounded border border-indigo-700/70 bg-indigo-950/60 px-1.5 py-0.5 text-indigo-200 hover:bg-indigo-900/60"
          >
            Run Compare
          </button>
          <button
            type="button"
            onClick={() =>
              navigateWithContext("performance-laboratory", {
                countryCode: selectedCountryCode,
                nodeId: globeProps.selectedNodeId,
              })
            }
            className="rounded border border-emerald-700/70 bg-emerald-950/60 px-1.5 py-0.5 text-emerald-200 hover:bg-emerald-900/60"
          >
            Perf Lab
          </button>
          <button
            type="button"
            onClick={() =>
              navigateWithContext("tunnel-observatory", { countryCode: selectedCountryCode })
            }
            className="rounded border border-sky-700/70 bg-sky-950/60 px-1.5 py-0.5 text-sky-200 hover:bg-sky-900/60"
          >
            Tunnels
          </button>
          <button
            type="button"
            onClick={() =>
              navigateWithContext("attack-laboratory", {
                countryCode: selectedCountryCode,
                nodeId: globeProps.selectedNodeId,
              })
            }
            className="rounded border border-rose-700/70 bg-rose-950/60 px-1.5 py-0.5 text-rose-200 hover:bg-rose-900/60"
          >
            Attacks
          </button>
          <button
            type="button"
            onClick={() =>
              navigateWithContext("traffic-research", { countryCode: selectedCountryCode })
            }
            className="rounded border border-amber-700/70 bg-amber-950/60 px-1.5 py-0.5 text-amber-200 hover:bg-amber-900/60"
          >
            Research
          </button>
          <button
            type="button"
            onClick={() =>
              navigateWithContext("circuit-explorer", {
                countryCode: selectedCountryCode,
                nodeId: globeProps.selectedNodeId,
              })
            }
            className="rounded border border-cyan-700/70 bg-cyan-950/60 px-1.5 py-0.5 text-cyan-200 hover:bg-cyan-900/60"
          >
            Circuits
          </button>
          <button
            type="button"
            onClick={() =>
              navigateWithContext("defence-laboratory", {
                countryCode: selectedCountryCode,
                nodeId: globeProps.selectedNodeId,
              })
            }
            className="rounded border border-emerald-700/70 bg-emerald-950/60 px-1.5 py-0.5 text-emerald-200 hover:bg-emerald-900/60"
          >
            Defences
          </button>
          <button
            type="button"
            onClick={() =>
              navigateWithContext("packet-intelligence", {
                countryCode: selectedCountryCode,
                nodeId: globeProps.selectedNodeId,
              })
            }
            className="rounded border border-violet-700/70 bg-violet-950/60 px-1.5 py-0.5 text-violet-200 hover:bg-violet-900/60"
          >
            Packets
          </button>
          <button
            type="button"
            onClick={() =>
              navigateWithContext("protocol-laboratory", { countryCode: selectedCountryCode })
            }
            className="rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-slate-200 hover:border-cyan-500"
          >
            Protocols
          </button>
        </div>
        <BgpRaptorControls variant="mini-hud" targetNodeId={globeProps.selectedNodeId} />
        <div className="border-t border-slate-800/80 pt-1.5">
          <OnionPowControls variant="mini-hud" targetOnionNodeId={globeProps.selectedNodeId} />
        </div>
        <div className="border-t border-slate-800/80 pt-1.5">
          <CircuitPaddingControls variant="mini-hud" />
        </div>
        <div className="border-t border-slate-800/80 pt-1.5">
          <AgencyTradecraftControls variant="mini" />
        </div>
        <div className="border-t border-slate-800/80 pt-1.5">
          <ResearchBundleExportButton variant="mini-hud" />
        </div>
      </div>
    </div>
  );
}

/**
 * 50/50 Split-Screen Live Globe Pane mounted alongside any non-Globe module.
 * Automatically pauses/unmounts when Split-View is OFF or on #globe-mode.
 */
export function SplitGlobePane() {
  const activeSection = useUiStore((s) => s.activeSection);
  const globeSplitView = useUiStore((s) => s.globeSplitView);
  const setGlobeSplitView = useUiStore((s) => s.setGlobeSplitView);
  const setMiniGlobeOpen = useUiStore((s) => s.setMiniGlobeOpen);
  const setActiveSection = useUiStore((s) => s.setActiveSection);
  const navigateWithContext = useUiStore((s) => s.navigateWithContext);
  const selectedCountryCode = useUiStore((s) => s.selectedCountryCode);

  const globeProps = useSharedGlobeCanvasProps();

  if (!globeSplitView || activeSection === "globe-mode") {
    return null;
  }

  return (
    <section
      aria-label="Live Split-View Globe"
      data-testid="split-globe-pane"
      className="flex min-h-0 flex-1 flex-col gap-2 border-r border-onyx-border bg-onyx-bg/80 p-3"
    >
      <div className="flex items-center justify-between gap-2 rounded border border-onyx-border bg-onyx-panel px-2.5 py-1.5 font-mono text-[11px]">
        <div className="flex items-center gap-1.5 text-cyan-300">
          <Compass className="h-3.5 w-3.5" />
          <span className="font-bold uppercase tracking-wider">Split-View Live Globe (50/50)</span>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() =>
              navigateWithContext("experiment-builder", {
                countryCode: selectedCountryCode,
                experimentTab: "comparisons",
              })
            }
            className="rounded border border-indigo-700/70 bg-indigo-950/60 px-2 py-0.5 text-[10px] text-indigo-200 hover:bg-indigo-900"
          >
            Run Compare
          </button>
          <button
            type="button"
            onClick={() => setMiniGlobeOpen(true)}
            className="rounded border border-slate-700 bg-onyx-bg px-2 py-0.5 text-[10px] text-slate-300 hover:border-cyan-500 hover:text-cyan-200"
          >
            Float PiP
          </button>
          <button
            type="button"
            onClick={() => setActiveSection("globe-mode")}
            className="rounded border border-cyan-700/70 bg-cyan-950/60 px-2 py-0.5 text-[10px] text-cyan-200 hover:bg-cyan-900"
          >
            Full Globe
          </button>
          <button
            type="button"
            data-testid="split-globe-close-btn"
            onClick={() => setGlobeSplitView(false)}
            className="rounded border border-slate-700 bg-onyx-bg px-2 py-0.5 text-[10px] text-slate-300 hover:border-rose-500 hover:text-rose-200"
          >
            Close Split
          </button>
        </div>
      </div>

      <div className="min-h-[300px] flex-1">
        <GlobeViewport
          {...globeProps}
          compactHud
          minHeightClass="min-h-[300px]"
        />
      </div>

      <div className="space-y-2">
        <BgpRaptorControls variant="mini-hud" targetNodeId={globeProps.selectedNodeId} />
        <OnionPowControls variant="mini-hud" targetOnionNodeId={globeProps.selectedNodeId} />
        <CircuitPaddingControls variant="mini-hud" />
        <AgencyTradecraftControls variant="mini" />
        <ResearchBundleExportButton variant="mini-hud" />
      </div>
    </section>
  );
}
