import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowUpRight,
  Compass,
  MapPin,
  RefreshCw,
  Save,
  Search,
} from "lucide-react";
import { ProvenanceBadge } from "../components/ProvenanceBadge";
import { NODE_KIND_META } from "../features/topology-editor/palette";
import {
  GLOBE_KIND_VISUALS,
  GlobeViewport,
  NODE_STATUS_VISUALS,
  resolveNodeGlobeGeo,
} from "../network-visualization";
import { useRuntimeStore } from "../stores/runtimeStore";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useUiStore } from "../stores/uiStore";
import type { NodeModel, NodeRuntimeStatus } from "../types/api";

interface GlobeCoordEditorProps {
  node: NodeModel;
  topologyVersion: number;
  disabled: boolean;
  repositionMode: boolean;
  onToggleRepositionMode: () => void;
  onSaveGeo: (
    nodeId: string,
    lat: number,
    lon: number,
    basis: "illustrative" | "declared",
    baseVersion: number
  ) => Promise<void>;
  onOpenInArchitect: () => void;
}

function GlobeCoordEditor({
  node,
  topologyVersion,
  disabled,
  repositionMode,
  onToggleRepositionMode,
  onSaveGeo,
  onOpenInArchitect,
}: GlobeCoordEditorProps) {
  const { geo, isFallback } = resolveNodeGlobeGeo(node);
  const [latInput, setLatInput] = useState(String(geo.lat));
  const [lonInput, setLonInput] = useState(String(geo.lon));
  const [basis, setBasis] = useState<"illustrative" | "declared">(geo.basis);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const parsedLat = Number(latInput);
    const parsedLon = Number(lonInput);
    if (
      Number.isNaN(parsedLat) ||
      Number.isNaN(parsedLon) ||
      parsedLat < -90 ||
      parsedLat > 90 ||
      parsedLon < -180 ||
      parsedLon > 180
    ) {
      setError("Latitude must be in [-90, 90] and longitude in [-180, 180].");
      return;
    }
    try {
      await onSaveGeo(node.id, parsedLat, parsedLon, basis, topologyVersion);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save globe coordinates");
    }
  };

  return (
    <form onSubmit={(e) => void handleSubmit(e)} className="space-y-2.5 text-xs">
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-[10px] font-semibold uppercase tracking-wider text-cyan-300">
          Globe Placement
        </span>
        {isFallback && (
          <span className="rounded border border-amber-600/60 bg-amber-950/50 px-1.5 py-0.5 font-mono text-[9px] text-amber-200">
            AUTO-ILLUSTRATIVE
          </span>
        )}
      </div>

      <div className="grid grid-cols-2 gap-2">
        <label className="block">
          <span className="font-mono text-[10px] text-slate-400">Latitude</span>
          <input
            aria-label="Globe Latitude"
            type="number"
            step="0.01"
            min={-90}
            max={90}
            value={latInput}
            onChange={(e) => setLatInput(e.target.value)}
            className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
          />
        </label>
        <label className="block">
          <span className="font-mono text-[10px] text-slate-400">Longitude</span>
          <input
            aria-label="Globe Longitude"
            type="number"
            step="0.01"
            min={-180}
            max={180}
            value={lonInput}
            onChange={(e) => setLonInput(e.target.value)}
            className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
          />
        </label>
      </div>

      <label className="block">
        <span className="font-mono text-[10px] text-slate-400">Coordinate Basis</span>
        <select
          aria-label="Coordinate Basis"
          value={basis}
          onChange={(e) => setBasis(e.target.value as "illustrative" | "declared")}
          className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
        >
          <option value="illustrative">illustrative (lab placement)</option>
          <option value="declared">declared (explicit coordinates)</option>
        </select>
      </label>

      {error && (
        <div className="rounded border border-rose-700/70 bg-rose-950/60 p-2 font-mono text-[10px] text-rose-200">
          {error}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="submit"
          disabled={disabled}
          className="inline-flex flex-1 items-center justify-center gap-1 rounded border border-cyan-600 bg-cyan-950/70 px-2.5 py-1.5 font-mono text-[11px] font-medium text-cyan-200 hover:bg-cyan-900 disabled:opacity-50"
        >
          <Save className="h-3.5 w-3.5" />
          Save Position
        </button>
        <button
          type="button"
          disabled={disabled}
          onClick={onToggleRepositionMode}
          className={`inline-flex items-center gap-1 rounded border px-2 py-1.5 font-mono text-[11px] disabled:opacity-50 ${
            repositionMode
              ? "border-emerald-400 bg-emerald-950/80 text-emerald-200"
              : "border-onyx-border bg-onyx-bg text-slate-200 hover:border-cyan-500/60"
          }`}
        >
          <MapPin className="h-3.5 w-3.5" />
          {repositionMode ? "Placing…" : "Pick on Globe"}
        </button>
      </div>

      <button
        type="button"
        onClick={onOpenInArchitect}
        className="inline-flex w-full items-center justify-center gap-1 rounded border border-slate-700 bg-onyx-bg px-2.5 py-1.5 font-mono text-[11px] text-slate-200 hover:border-cyan-500/60 hover:text-cyan-200"
      >
        Open Selected in Architect
        <ArrowUpRight className="h-3.5 w-3.5" />
      </button>
    </form>
  );
}

export function GlobeModePage() {
  const auth = useSystemStore((s) => s.auth);
  const health = useSystemStore((s) => s.health);
  const resources = useSystemStore((s) => s.resources);

  const selectedNodeId = useUiStore((s) => s.selectedNodeId);
  const setSelectedNodeId = useUiStore((s) => s.setSelectedNodeId);
  const setActiveSection = useUiStore((s) => s.setActiveSection);
  const setAuthModalOpen = useUiStore((s) => s.setAuthModalOpen);

  const topologies = useTopologyStore((s) => s.topologies);
  const activeTopology = useTopologyStore((s) => s.activeTopology);
  const activeTopologyId = useTopologyStore((s) => s.activeTopologyId);
  const version = useTopologyStore((s) => s.version);
  const nodesMap = useTopologyStore((s) => s.nodes);
  const linksMap = useTopologyStore((s) => s.links);
  const selectedLinkId = useTopologyStore((s) => s.selectedLinkId);
  const mutating = useTopologyStore((s) => s.mutating);
  const conflictNotice = useTopologyStore((s) => s.conflictNotice);
  const lastError = useTopologyStore((s) => s.lastError);
  const loadTopologyList = useTopologyStore((s) => s.loadTopologyList);
  const loadTopology = useTopologyStore((s) => s.loadTopology);
  const updateNode = useTopologyStore((s) => s.updateNode);
  const clearConflictNotice = useTopologyStore((s) => s.clearConflictNotice);
  const clearError = useTopologyStore((s) => s.clearError);

  const nodeRuntime = useRuntimeStore((s) => s.nodeRuntime);
  const circuits = useRuntimeStore((s) => s.circuits);
  const partitions = useRuntimeStore((s) => s.partitions);
  const linkThroughputBps = useRuntimeStore((s) => s.linkThroughputBps);

  const [nodeSearch, setNodeSearch] = useState("");
  const [repositionMode, setRepositionMode] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  useEffect(() => {
    void loadTopologyList(true);
  }, [loadTopologyList]);

  const nodesList = useMemo(() => Object.values(nodesMap), [nodesMap]);
  const linksList = useMemo(() => Object.values(linksMap), [linksMap]);
  const selectedNode = selectedNodeId ? nodesMap[selectedNodeId] ?? null : null;
  const selectedRuntime = selectedNode ? nodeRuntime[selectedNode.id] : undefined;
  const selectedStatus: NodeRuntimeStatus = selectedRuntime?.status ?? "defined";
  const selectedStatusVisual = NODE_STATUS_VISUALS[selectedStatus];
  const authenticated = Boolean(auth?.authenticated);

  const activeProfile =
    resources?.admission.profile ?? health?.active_profile ?? "lightweight";
  const lightweightMode = activeProfile === "lightweight";

  const filteredNodes = useMemo(() => {
    const q = nodeSearch.trim().toLowerCase();
    if (!q) return nodesList;
    return nodesList.filter(
      (n) =>
        n.name.toLowerCase().includes(q) ||
        n.kind.toLowerCase().includes(q) ||
        n.id.toLowerCase().includes(q)
    );
  }, [nodesList, nodeSearch]);

  const handleSaveGlobePosition = async (
    nodeId: string,
    lat: number,
    lon: number,
    basis: "illustrative" | "declared",
    baseVersion?: number
  ) => {
    if (!authenticated) {
      setAuthModalOpen(true);
      return;
    }
    const existing = nodesMap[nodeId];
    if (!existing) return;
    const updated = await updateNode(
      nodeId,
      {
        layout: {
          architect: existing.layout?.architect ?? null,
          globe: { lat, lon, basis },
        },
      },
      baseVersion
    );
    if (updated) {
      setRepositionMode(false);
      setStatusMessage(
        `Updated globe position for '${updated.name}' to (${lat}, ${lon}) [${basis}].`
      );
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      {/* Top Globe Mode Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-onyx-border bg-onyx-panel px-3 py-2">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5 font-mono text-xs font-semibold text-cyan-300">
            <Compass className="h-4 w-4" />
            <span>Globe Mode</span>
          </div>

          <select
            aria-label="Active Topology"
            value={activeTopologyId ?? ""}
            onChange={(e) => {
              if (e.target.value) void loadTopology(e.target.value);
            }}
            className="rounded border border-onyx-border bg-onyx-bg px-2.5 py-1 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
          >
            {topologies.length === 0 && <option value="">No topologies</option>}
            {topologies.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name} (v{t.version} · {t.node_count}n/{t.link_count}l)
              </option>
            ))}
          </select>

          {activeTopology && (
            <span className="rounded border border-slate-700 bg-onyx-bg px-2 py-0.5 font-mono text-[10px] uppercase text-slate-300">
              {activeTopology.tor_backend}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setActiveSection("network-architect")}
            className="inline-flex items-center gap-1 rounded border border-cyan-700/70 bg-cyan-950/40 px-2.5 py-1 font-mono text-[11px] text-cyan-200 hover:bg-cyan-900/50"
          >
            Network Architect
            <ArrowUpRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* 409 Conflict Banner */}
      {conflictNotice && (
        <div
          role="alert"
          data-testid="globe-conflict-banner"
          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-600/80 bg-amber-950/75 px-3 py-2 font-mono text-xs text-amber-100"
        >
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0 text-amber-300" />
            <span>
              <strong>409 {conflictNotice.code}:</strong> {conflictNotice.detail} Refetched latest
              authoritative state.
            </span>
          </div>
          <div className="flex items-center gap-2">
            {activeTopologyId && (
              <button
                type="button"
                onClick={() => void loadTopology(activeTopologyId)}
                className="inline-flex items-center gap-1 rounded border border-amber-500/70 bg-amber-900/50 px-2 py-0.5 text-[11px] hover:bg-amber-900"
              >
                <RefreshCw className="h-3 w-3" />
                Refetch
              </button>
            )}
            <button
              type="button"
              onClick={clearConflictNotice}
              className="text-amber-300 hover:underline"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      {lastError && (
        <div className="flex items-center justify-between rounded-lg border border-rose-700/70 bg-rose-950/60 px-3 py-2 font-mono text-xs text-rose-200">
          <span>{lastError}</span>
          <button type="button" onClick={clearError} className="text-rose-300 hover:underline">
            Dismiss
          </button>
        </div>
      )}

      {statusMessage && (
        <div
          data-testid="globe-status-banner"
          className="flex items-center justify-between rounded border border-cyan-900/70 bg-cyan-950/30 px-3 py-1.5 font-mono text-[11px] text-cyan-200"
        >
          <span>{statusMessage}</span>
          <button
            type="button"
            onClick={() => setStatusMessage(null)}
            className="text-cyan-400 hover:underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {!activeTopology ? (
        <div className="flex flex-1 flex-col items-center justify-center rounded-lg border border-dashed border-onyx-border bg-onyx-panel/60 p-8 text-center">
          <h2 className="font-mono text-sm font-semibold text-slate-100">
            Globe Mode — No Topology Loaded
          </h2>
          <p className="mt-1.5 max-w-lg text-xs text-slate-400">
            Create or select a topology in Network Architect to visualize its relays, bridges,
            clients, link arcs, and live runtime events on the 3D Earth.
          </p>
          <button
            type="button"
            onClick={() => setActiveSection("network-architect")}
            className="mt-4 inline-flex items-center gap-1.5 rounded border border-cyan-600 bg-cyan-950/70 px-3 py-1.5 font-mono text-xs text-cyan-200 hover:bg-cyan-900"
          >
            Open Network Architect
            <ArrowUpRight className="h-3.5 w-3.5" />
          </button>
        </div>
      ) : (
        <div className="grid min-h-[460px] flex-1 grid-cols-1 gap-3 lg:grid-cols-[minmax(0,1fr)_320px]">
          {/* Center 3D React Three Fiber Globe Viewport */}
          <GlobeViewport
            topologyName={activeTopology.name}
            topologyVersion={version}
            nodes={nodesList}
            links={linksList}
            nodeRuntime={nodeRuntime}
            circuits={circuits}
            partitions={partitions}
            linkThroughputBps={linkThroughputBps}
            selectedNodeId={selectedNodeId}
            selectedLinkId={selectedLinkId}
            lightweightMode={lightweightMode}
            repositionMode={repositionMode}
            onToggleRepositionMode={() => setRepositionMode((v) => !v)}
            onSelectNode={(id) => {
              setSelectedNodeId(id);
              if (!id) setRepositionMode(false);
            }}
            onRepositionNode={(nodeId, lat, lon) => {
              const existing = nodesMap[nodeId];
              const basis = existing?.layout?.globe?.basis ?? "illustrative";
              void handleSaveGlobePosition(nodeId, lat, lon, basis);
            }}
          />

          {/* Right Panel: Selected Node Runtime & Globe Coordinates + Live Node Directory */}
          <aside
            aria-label="Globe Node Inspector"
            className="flex min-h-0 flex-col gap-3 overflow-y-auto rounded-lg border border-onyx-border bg-onyx-panel p-3"
          >
            {selectedNode && version !== null ? (
              <div className="space-y-3 border-b border-onyx-border pb-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div
                      data-testid="globe-selected-node-name"
                      className="truncate font-mono text-sm font-semibold text-slate-100"
                    >
                      {selectedNode.name}
                    </div>
                    <div className="font-mono text-[10px] text-slate-400">
                      {NODE_KIND_META[selectedNode.kind].label} ·{" "}
                      {GLOBE_KIND_VISUALS[selectedNode.kind].legendLabel}
                    </div>
                  </div>
                  <ProvenanceBadge
                    mode={selectedNode.execution === "simulated" ? "simulated" : "real"}
                  />
                </div>

                {/* Shared Runtime Status Badges */}
                <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px]">
                  <span
                    data-testid="globe-selected-status"
                    data-runtime-status={selectedStatus}
                    data-status-color={selectedStatusVisual.hex}
                    className={`rounded border px-1.5 py-0.5 font-semibold ${selectedStatusVisual.badgeClass}`}
                  >
                    {selectedStatusVisual.label}
                  </span>
                  {selectedNode.kind === "adversary" && (
                    <span className="rounded border border-rose-500/70 bg-rose-950 px-1.5 py-0.5 text-rose-200">
                      SIMULATED INTENT
                    </span>
                  )}
                  {selectedRuntime?.simulatedCompromise && (
                    <span className="rounded border border-rose-500 bg-rose-950 px-1.5 py-0.5 text-rose-200">
                      SIMULATED COMPROMISE
                    </span>
                  )}
                  {selectedRuntime?.introRole && (
                    <span className="rounded border border-dashed border-fuchsia-400 bg-fuchsia-950/70 px-1.5 py-0.5 text-fuchsia-200">
                      INTRO
                    </span>
                  )}
                  {selectedRuntime?.rendRole && (
                    <span className="rounded border border-dashed border-pink-400 bg-pink-950/70 px-1.5 py-0.5 text-pink-200">
                      REND
                    </span>
                  )}
                </div>

                {selectedRuntime && selectedRuntime.torFlags.length > 0 && (
                  <div className="font-mono text-[10px] text-slate-400">
                    Consensus flags:{" "}
                    <span className="text-cyan-300">{selectedRuntime.torFlags.join(", ")}</span>
                  </div>
                )}

                <GlobeCoordEditor
                  key={`${selectedNode.id}:${selectedNode.layout?.globe?.lat ?? "auto"}:${selectedNode.layout?.globe?.lon ?? "auto"}:${selectedNode.layout?.globe?.basis ?? "illustrative"}`}
                  node={selectedNode}
                  topologyVersion={version}
                  disabled={mutating}
                  repositionMode={repositionMode}
                  onToggleRepositionMode={() => setRepositionMode((v) => !v)}
                  onSaveGeo={async (nodeId, lat, lon, basis, baseVer) => {
                    await handleSaveGlobePosition(nodeId, lat, lon, basis, baseVer);
                  }}
                  onOpenInArchitect={() => setActiveSection("network-architect")}
                />
              </div>
            ) : (
              <div className="rounded border border-dashed border-onyx-border bg-onyx-bg/60 p-3 font-mono text-[11px] text-slate-400">
                Click any glyph on the 3D globe or select a node below to inspect runtime status,
                edit coordinates, or carry selection into Network Architect.
              </div>
            )}

            {/* Live Synchronized Node & Runtime Directory */}
            <div className="flex min-h-0 flex-1 flex-col gap-2">
              <div className="flex items-center justify-between font-mono text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                <span>Synchronized Nodes ({nodesList.length})</span>
                <span className="text-slate-500">v{version ?? 0}</span>
              </div>

              <div className="relative">
                <Search className="pointer-events-none absolute left-2 top-2 h-3.5 w-3.5 text-slate-500" />
                <input
                  aria-label="Filter globe nodes"
                  type="text"
                  placeholder="Filter nodes by name or kind…"
                  value={nodeSearch}
                  onChange={(e) => setNodeSearch(e.target.value)}
                  className="w-full rounded border border-onyx-border bg-onyx-bg py-1 pl-7 pr-2 font-mono text-xs text-slate-100 placeholder:text-slate-600 focus:border-cyan-500 focus:outline-none"
                />
              </div>

              <div
                data-testid="globe-node-list"
                className="min-h-0 flex-1 space-y-1 overflow-y-auto pr-0.5"
              >
                {filteredNodes.map((node) => {
                  const rt = nodeRuntime[node.id];
                  const st: NodeRuntimeStatus = rt?.status ?? "defined";
                  const stVis = NODE_STATUS_VISUALS[st];
                  const meta = NODE_KIND_META[node.kind];
                  const isSelected = node.id === selectedNodeId;
                  const { geo } = resolveNodeGlobeGeo(node);
                  return (
                    <button
                      key={node.id}
                      type="button"
                      data-testid={`globe-node-item-${node.name}`}
                      data-runtime-status={st}
                      data-status-color={stVis.hex}
                      onClick={() => setSelectedNodeId(node.id)}
                      className={`flex w-full items-center justify-between gap-2 rounded border px-2 py-1.5 text-left font-mono text-[11px] transition ${
                        isSelected
                          ? "border-cyan-400 bg-cyan-950/50 text-cyan-100"
                          : "border-slate-800 bg-onyx-bg/80 text-slate-200 hover:border-slate-600"
                      }`}
                    >
                      <div className="flex min-w-0 items-center gap-2">
                        <span
                          className="h-2.5 w-2.5 shrink-0 rounded-full"
                          style={{ backgroundColor: stVis.hex }}
                          title={`Status: ${stVis.label}`}
                        />
                        <div className="min-w-0">
                          <div className="truncate font-semibold">{node.name}</div>
                          <div className="truncate text-[9px] text-slate-400">
                            {meta.shortBadge} · {geo.lat.toFixed(1)}°, {geo.lon.toFixed(1)}°
                            {node.execution === "simulated" ? " · SIM" : ""}
                          </div>
                        </div>
                      </div>

                      <div className="flex shrink-0 items-center gap-1">
                        {rt?.simulatedCompromise && (
                          <span className="rounded bg-rose-950 px-1 py-0.5 text-[8px] text-rose-200">
                            COMP
                          </span>
                        )}
                        <span
                          className={`rounded border px-1 py-0.5 text-[9px] font-semibold ${stVis.badgeClass}`}
                        >
                          {stVis.label}
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}
