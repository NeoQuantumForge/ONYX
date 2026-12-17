import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  FlaskConical,
  Globe2,
  Link2,
  Play,
  Plus,
  RefreshCw,
  Square,
  Zap,
} from "lucide-react";
import {
  FailureImpactPanel,
  LiveCommandDock,
  LiveWorldToggle,
  MultiCountryBuilderPanel,
  NodeGeoControls,
  ProtocolQuickManager,
  TunnelAttackSuitePanel,
  UnifiedScenarioRunner,
} from "../features/geo-lab";
import {
  LinkConfigForm,
  NODE_KIND_META,
  NodeConfigForm,
  PALETTE_GROUPS,
  PALETTE_ITEMS,
  TopologyCanvas,
  TopologyToolbar,
  ValidationPanel,
  nextUniqueNodeName,
} from "../features/topology-editor";
import { useOperatorAuth } from "../hooks/useOperatorAuth";
import { useGeoStore } from "../stores/geoStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type { LinkKind, NodeKind, ValidationIssue } from "../types/api";

function triggerFileDownload(filename: string, content: string, mimeType: string): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export function NetworkArchitectPage() {
  const { isAuthenticated: authenticated, ensureAuthorized: ensureAuth } = useOperatorAuth();
  const setAuthModalOpen = useUiStore((s) => s.setAuthModalOpen);
  const selectedNodeId = useUiStore((s) => s.selectedNodeId);
  const setSelectedNodeId = useUiStore((s) => s.setSelectedNodeId);
  const navigateWithContext = useUiStore((s) => s.navigateWithContext);

  const activeDeploymentId = useTorStore((s) => s.activeDeploymentId);
  const torBusyAction = useTorStore((s) => s.busyAction);
  const deployTopology = useTorStore((s) => s.deployTopology);
  const stopDeployment = useTorStore((s) => s.stopDeployment);

  const topologies = useTopologyStore((s) => s.topologies);
  const includeVerificationTopologies = useTopologyStore((s) => s.includeVerificationTopologies);
  const setIncludeVerificationTopologies = useTopologyStore(
    (s) => s.setIncludeVerificationTopologies
  );
  const activeTopology = useTopologyStore((s) => s.activeTopology);
  const activeTopologyId = useTopologyStore((s) => s.activeTopologyId);
  const version = useTopologyStore((s) => s.version);
  const documentSha256 = useTopologyStore((s) => s.documentSha256);
  const nodesMap = useTopologyStore((s) => s.nodes);
  const linksMap = useTopologyStore((s) => s.links);
  const revisions = useTopologyStore((s) => s.revisions);
  const validation = useTopologyStore((s) => s.validation);
  const selectedLinkId = useTopologyStore((s) => s.selectedLinkId);
  const mutating = useTopologyStore((s) => s.mutating);
  const conflictNotice = useTopologyStore((s) => s.conflictNotice);
  const lastError = useTopologyStore((s) => s.lastError);

  const loadTopologyList = useTopologyStore((s) => s.loadTopologyList);
  const loadTopology = useTopologyStore((s) => s.loadTopology);
  const createTopology = useTopologyStore((s) => s.createTopology);
  const updateTopology = useTopologyStore((s) => s.updateTopology);
  const deleteActiveTopology = useTopologyStore((s) => s.deleteActiveTopology);
  const addNode = useTopologyStore((s) => s.addNode);
  const updateNode = useTopologyStore((s) => s.updateNode);
  const deleteNode = useTopologyStore((s) => s.deleteNode);
  const addLink = useTopologyStore((s) => s.addLink);
  const updateLink = useTopologyStore((s) => s.updateLink);
  const deleteLink = useTopologyStore((s) => s.deleteLink);
  const validateActiveTopology = useTopologyStore((s) => s.validateActiveTopology);
  const saveRevision = useTopologyStore((s) => s.saveRevision);
  const duplicateActiveTopology = useTopologyStore((s) => s.duplicateActiveTopology);
  const exportActiveTopology = useTopologyStore((s) => s.exportActiveTopology);
  const importTopology = useTopologyStore((s) => s.importTopology);
  const setSelectedLinkId = useTopologyStore((s) => s.setSelectedLinkId);
  const clearConflictNotice = useTopologyStore((s) => s.clearConflictNotice);
  const clearError = useTopologyStore((s) => s.clearError);

  const [connectA, setConnectA] = useState("");
  const [connectB, setConnectB] = useState("");
  const [connectKind, setConnectKind] = useState<LinkKind>("wan");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [geoBuilderOpen, setGeoBuilderOpen] = useState(false);

  const geoCountries = useGeoStore((s) => s.countries);
  const geoNodes = useGeoStore((s) => s.nodes);
  const geoCommands = useGeoStore((s) => s.activeCommands);
  const geoMutating = useGeoStore((s) => s.mutating);
  const loadGeoState = useGeoStore((s) => s.loadGeoState);
  const buildMultiCountryTopology = useGeoStore((s) => s.buildMultiCountryTopology);
  const pinNodeCountry = useGeoStore((s) => s.pinNodeCountry);
  const setNodeTransport = useGeoStore((s) => s.setNodeTransport);
  const applyDistancePhysics = useGeoStore((s) => s.applyDistancePhysics);
  const executeCommand = useGeoStore((s) => s.executeCommand);
  const clearCommand = useGeoStore((s) => s.clearCommand);

  useEffect(() => {
    void loadTopologyList(true);
  }, [loadTopologyList]);

  useEffect(() => {
    void loadGeoState(activeTopologyId);
  }, [activeTopologyId, version, loadGeoState]);

  const nodesList = useMemo(() => Object.values(nodesMap), [nodesMap]);
  const linksList = useMemo(() => Object.values(linksMap), [linksMap]);
  const selectedNode = selectedNodeId ? nodesMap[selectedNodeId] ?? null : null;
  const selectedLink = selectedLinkId ? linksMap[selectedLinkId] ?? null : null;

  const handleAddNodeKind = async (kind: NodeKind, position?: [number, number]) => {
    if (!activeTopology || !ensureAuth()) return;
    const existingNames = nodesList.map((n) => n.name);
    const name = nextUniqueNodeName(kind, existingNames);
    const idx = nodesList.length;
    const coords: [number, number] = position ?? [
      90 + (idx % 5) * 210,
      70 + Math.floor(idx / 5) * 130,
    ];
    const created = await addNode({
      name,
      kind,
      execution: NODE_KIND_META[kind].defaultExecution,
      layout: { architect: coords },
    });
    if (created) {
      setStatusMessage(`Added ${created.name} (${NODE_KIND_META[kind].label}).`);
    }
  };

  const handleMoveNode = async (nodeId: string, position: [number, number]) => {
    if (!authenticated) return;
    const existing = nodesMap[nodeId];
    if (!existing) return;
    const prev = existing.layout?.architect;
    if (prev && Math.round(prev[0]) === position[0] && Math.round(prev[1]) === position[1]) {
      return;
    }
    await updateNode(nodeId, {
      layout: {
        architect: position,
        globe: existing.layout?.globe ?? null,
      },
    });
  };

  const handleConnectNodes = async (sourceId: string, targetId: string, kind: LinkKind = "wan") => {
    if (!activeTopology || !ensureAuth()) return;
    if (!sourceId || !targetId || sourceId === targetId) return;
    const created = await addLink({ a: sourceId, b: targetId, kind });
    if (created) {
      setStatusMessage(`Connected ${nodesMap[sourceId]?.name ?? sourceId} ↔ ${nodesMap[targetId]?.name ?? targetId}.`);
    }
  };

  const handleExport = async (format: "json" | "yaml") => {
    const res = await exportActiveTopology(format);
    if (!res) return;
    triggerFileDownload(
      res.filename,
      res.content,
      format === "yaml" ? "application/x-yaml" : "application/json"
    );
    setStatusMessage(
      `Exported ${res.filename} (SHA-256: ${res.sha256 ? res.sha256.slice(0, 16) : "n/a"}…).`
    );
  };

  const handleSelectValidationIssue = (issue: ValidationIssue) => {
    if (issue.node_id && nodesMap[issue.node_id]) {
      setSelectedLinkId(null);
      setSelectedNodeId(issue.node_id);
    } else if (issue.link_id && linksMap[issue.link_id]) {
      setSelectedNodeId(null);
      setSelectedLinkId(issue.link_id);
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      {/* Top topology management toolbar */}
      <TopologyToolbar
        topologies={topologies}
        activeTopology={activeTopology}
        revisions={revisions}
        documentSha256={documentSha256}
        mutating={mutating}
        authenticated={authenticated}
        includeVerification={includeVerificationTopologies}
        onToggleIncludeVerification={(inc) => void setIncludeVerificationTopologies(inc)}
        onPromptAuth={() => setAuthModalOpen(true)}
        onSelectTopology={(id) => void loadTopology(id)}
        onCreateTopology={async (payload) => {
          const topo = await createTopology(payload);
          setStatusMessage(`Created topology '${topo.name}' (v${topo.version}).`);
        }}
        onUpdateTopologyMeta={async (payload, baseVersion) => {
          const updated = await updateTopology(payload, baseVersion);
          if (updated) {
            setStatusMessage(`Updated topology settings to v${updated.version}.`);
          }
        }}
        onDeleteTopology={async () => {
          const ok = await deleteActiveTopology();
          if (ok) setStatusMessage("Deleted active topology.");
        }}
        onDuplicateTopology={async () => {
          const copy = await duplicateActiveTopology();
          if (copy) setStatusMessage(`Duplicated topology as '${copy.name}'.`);
        }}
        onSaveRevision={async (label) => {
          const rev = await saveRevision(label);
          if (rev !== null) setStatusMessage(`Saved immutable revision #${rev}.`);
        }}
        onValidate={async () => {
          const report = await validateActiveTopology();
          if (report) {
            setStatusMessage(
              report.valid
                ? `Validation passed (${report.warning_count} warnings).`
                : `Validation flagged ${report.error_count} error(s) and ${report.warning_count} warning(s).`
            );
          }
        }}
        onExport={handleExport}
        onImport={async (format, content, name) => {
          const topo = await importTopology(format, content, name);
          setStatusMessage(
            `Imported '${topo.name}' (${(topo.nodes ?? []).length} nodes, ${(topo.links ?? []).length} links).`
          );
        }}
      />

      {/* Phase 14/18 Geo-Physics, Live World Switch & Multi-Country Builder Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-onyx-border bg-onyx-panel/80 px-3 py-1.5 font-mono text-[11px]">
        <LiveWorldToggle />
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            data-testid="architect-open-builder-btn"
            onClick={() => setGeoBuilderOpen((v) => !v)}
            className={`inline-flex items-center gap-1 rounded border px-2.5 py-1 text-[11px] ${
              geoBuilderOpen
                ? "border-cyan-400 bg-cyan-950/80 text-cyan-100"
                : "border-cyan-700/70 bg-cyan-950/35 text-cyan-200 hover:bg-cyan-900/50"
            }`}
          >
            <Globe2 className="h-3.5 w-3.5" />
            Multi-Country Builder
          </button>
          {activeTopologyId && (
            <>
              <button
                type="button"
                disabled={geoMutating}
                data-testid="architect-apply-physics-btn"
                onClick={() => {
                  if (!ensureAuth()) return;
                  void applyDistancePhysics(activeTopologyId).then(() =>
                    setStatusMessage("Applied great-circle & subsea fiber propagation RTT physics.")
                  );
                }}
                className="inline-flex items-center gap-1 rounded border border-emerald-700/70 bg-emerald-950/40 px-2.5 py-1 text-[11px] text-emerald-200 hover:bg-emerald-900/50 disabled:opacity-50"
              >
                <Zap className="h-3.5 w-3.5" />
                Apply Distance Physics
              </button>
              {activeDeploymentId ? (
                <button
                  type="button"
                  disabled={Boolean(torBusyAction)}
                  data-testid="architect-stop-deployment-btn"
                  onClick={() => {
                    if (!ensureAuth()) return;
                    void stopDeployment(activeDeploymentId)
                      .then(() => setStatusMessage("Stopped active Tor deployment."))
                      .catch((err) =>
                        setStatusMessage(
                          err instanceof Error ? err.message : "Failed to stop deployment"
                        )
                      );
                  }}
                  className="inline-flex items-center gap-1 rounded border border-rose-700/70 bg-rose-950/50 px-2.5 py-1 text-[11px] text-rose-200 hover:bg-rose-900/60 disabled:opacity-50"
                >
                  <Square className="h-3 w-3" />
                  Stop Deployment
                </button>
              ) : (
                <button
                  type="button"
                  disabled={Boolean(torBusyAction)}
                  data-testid="architect-deploy-topology-btn"
                  onClick={() => {
                    if (!ensureAuth()) return;
                    void deployTopology(activeTopologyId)
                      .then((dep) =>
                        setStatusMessage(`Deployed '${activeTopology?.name}' (${dep.id}).`)
                      )
                      .catch((err) =>
                        setStatusMessage(err instanceof Error ? err.message : "Deployment failed")
                      );
                  }}
                  className="inline-flex items-center gap-1 rounded border border-emerald-500/80 bg-emerald-950/60 px-2.5 py-1 text-[11px] font-semibold text-emerald-200 hover:bg-emerald-900/60 disabled:opacity-50"
                >
                  <Play className="h-3 w-3" />
                  Deploy Live
                </button>
              )}
              <button
                type="button"
                onClick={() =>
                  navigateWithContext("globe-mode", { nodeId: selectedNodeId ?? null })
                }
                className="inline-flex items-center gap-1 rounded border border-sky-700/70 bg-sky-950/40 px-2.5 py-1 text-[11px] text-sky-200 hover:bg-sky-900/50"
              >
                <Globe2 className="h-3.5 w-3.5" />
                3D Globe
              </button>
              <button
                type="button"
                onClick={() =>
                  navigateWithContext("experiment-builder", { experimentTab: "comparisons" })
                }
                className="inline-flex items-center gap-1 rounded border border-indigo-700/70 bg-indigo-950/40 px-2.5 py-1 text-[11px] text-indigo-200 hover:bg-indigo-900/50"
              >
                <FlaskConical className="h-3.5 w-3.5" />
                Run Comparisons
              </button>
            </>
          )}
        </div>
      </div>

      {geoBuilderOpen && (
        <MultiCountryBuilderPanel
          countries={geoCountries}
          mutating={geoMutating}
          onBuild={async (payload) => {
            if (!ensureAuth()) return;
            const createdId = await buildMultiCountryTopology(payload);
            if (createdId) {
              await loadTopologyList(false);
              await loadTopology(createdId);
              setGeoBuilderOpen(false);
              setStatusMessage(`Built multi-country topology '${payload.name}'.`);
            }
          }}
          onClose={() => setGeoBuilderOpen(false)}
        />
      )}

      {/* 409 Optimistic Concurrency Conflict Banner */}
      {conflictNotice && (
        <div
          role="alert"
          data-testid="topology-conflict-banner"
          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-600/80 bg-amber-950/75 px-3 py-2 font-mono text-xs text-amber-100"
        >
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0 text-amber-300" />
            <span>
              <strong>409 {conflictNotice.code}:</strong> {conflictNotice.detail} Refetched latest
              authoritative state from backend.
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

      {/* Error & Feedback Banners */}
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
          data-testid="architect-status-banner"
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
            Network Architect — No Topology Loaded
          </h2>
          <p className="mt-1.5 max-w-lg text-xs text-slate-400">
            Create a new private Tor laboratory topology or import an existing JSON/YAML document
            to start placing authorities, relays, bridges, clients, onion services, and lab hosts.
          </p>
          {!authenticated && (
            <p className="mt-3 font-mono text-[11px] text-amber-300">
              Authenticate your local operator session (Unlock in header) to create or edit
              topologies.
            </p>
          )}
        </div>
      ) : (
        <div className="flex min-h-0 flex-1 flex-col gap-3">
          {/* 3-pane editor: Palette | React Flow Canvas | Selected Node/Link Editor */}
          <div className="grid min-h-[440px] flex-1 grid-cols-1 gap-3 lg:grid-cols-[220px_minmax(0,1fr)_310px]">
            {/* Left Palette */}
            <aside
              aria-label="Node Palette"
              className="flex flex-col overflow-y-auto rounded-lg border border-onyx-border bg-onyx-panel p-2.5"
            >
              <div className="mb-2 border-b border-onyx-border pb-1.5 font-mono text-[10px] font-semibold uppercase tracking-widest text-slate-400">
                Node Palette (Drag or Click)
              </div>
              <div className="space-y-3">
                {PALETTE_GROUPS.map((groupName) => (
                  <div key={groupName}>
                    <div className="mb-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                      {groupName}
                    </div>
                    <div className="space-y-1">
                      {PALETTE_ITEMS.filter((item) => item.group === groupName).map((item) => (
                        <button
                          key={item.kind}
                          type="button"
                          draggable
                          data-testid={`palette-add-${item.kind}`}
                          title={item.description}
                          onDragStart={(e) => {
                            e.dataTransfer.setData("application/onyx-node-kind", item.kind);
                            e.dataTransfer.effectAllowed = "move";
                          }}
                          onClick={() => void handleAddNodeKind(item.kind)}
                          className="flex w-full items-center justify-between gap-1.5 rounded border border-slate-800 bg-onyx-bg px-2 py-1.5 text-left font-mono text-[11px] text-slate-200 transition hover:border-cyan-600/60 hover:bg-onyx-surface"
                        >
                          <span className="flex min-w-0 items-center gap-1.5">
                            <Plus className="h-3 w-3 shrink-0 text-cyan-400" />
                            <span className="truncate">{item.label}</span>
                          </span>
                          <span
                            className={`shrink-0 rounded px-1 py-0.5 text-[9px] font-bold ${item.accentBg} ${item.accentText}`}
                          >
                            {item.shortBadge}
                          </span>
                        </button>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </aside>

            {/* Center React Flow 2D Canvas */}
            <TopologyCanvas
              nodes={nodesList}
              links={linksList}
              selectedNodeId={selectedNodeId}
              selectedLinkId={selectedLinkId}
              validation={validation}
              onSelectNode={(id) => {
                if (id) setSelectedLinkId(null);
                setSelectedNodeId(id);
              }}
              onSelectLink={(id) => {
                if (id) setSelectedNodeId(null);
                setSelectedLinkId(id);
              }}
              onDropNodeKind={(kind, pos) => void handleAddNodeKind(kind, pos)}
              onMoveNode={(id, pos) => void handleMoveNode(id, pos)}
              onConnectNodes={(src, dst) => void handleConnectNodes(src, dst)}
            />

            {/* Right Config Panel (Node / Link / Quick Connect) */}
            <aside
              aria-label="Topology Properties"
              className="flex flex-col overflow-y-auto rounded-lg border border-onyx-border bg-onyx-panel p-3"
            >
              {selectedNode && version !== null ? (
                <div className="space-y-3">
                  {activeTopologyId && geoCountries.length > 0 && (
                    <NodeGeoControls
                      nodeId={selectedNode.id}
                      geoMeta={geoNodes[selectedNode.id]}
                      countries={geoCountries}
                      mutating={geoMutating || mutating}
                      onPinCountry={(cc) => {
                        if (!ensureAuth()) return;
                        void pinNodeCountry(activeTopologyId, selectedNode.id, cc).then(() => {
                          void loadTopology(activeTopologyId);
                          setStatusMessage(`Pinned '${selectedNode.name}' to country ${cc}.`);
                        });
                      }}
                      onChangeTransport={(transport) => {
                        if (!ensureAuth()) return;
                        void setNodeTransport(selectedNode.id, transport, activeTopologyId).then(
                          () =>
                            setStatusMessage(
                              `Updated transport for '${selectedNode.name}' to ${transport}.`
                            )
                        );
                      }}
                    />
                  )}
          <NodeConfigForm
            key={`${selectedNode.id}:v${version}:${conflictNotice?.at ?? "ok"}`}
            node={selectedNode}
                    topologyVersion={version}
                    disabled={mutating || !authenticated}
                    onSave={async (nodeId, body, baseVersion) => {
                      const updated = await updateNode(nodeId, body, baseVersion);
                      if (updated) setStatusMessage(`Saved node '${updated.name}'.`);
                    }}
                    onDelete={async (nodeId, baseVersion) => {
                      const ok = await deleteNode(nodeId, baseVersion);
                      if (ok) setStatusMessage("Deleted node and incident links.");
                    }}
                  />
                </div>
              ) : selectedLink && version !== null ? (
                <LinkConfigForm
                  key={`${selectedLink.id}:v${version}:${conflictNotice?.at ?? "ok"}`}
                  link={selectedLink}
                  nodeNameA={nodesMap[selectedLink.a]?.name ?? selectedLink.a}
                  nodeNameB={nodesMap[selectedLink.b]?.name ?? selectedLink.b}
                  torBackend={activeTopology.tor_backend ?? "namespaced"}
                  topologyVersion={version}
                  disabled={mutating || !authenticated}
                  onSave={async (linkId, body, baseVersion) => {
                    const updated = await updateLink(linkId, body, baseVersion);
                    if (updated) setStatusMessage(`Saved link '${updated.id}'.`);
                  }}
                  onDelete={async (linkId, baseVersion) => {
                    const ok = await deleteLink(linkId, baseVersion);
                    if (ok) setStatusMessage("Deleted link.");
                  }}
                />
              ) : (
                <div className="space-y-4 text-xs">
                  <div>
                    <div className="font-mono text-xs font-semibold text-slate-100">
                      {activeTopology.name}
                    </div>
                    <p className="mt-1 text-[11px] text-slate-400">
                      Select any node or link on the canvas to configure its parameters, or connect
                      two nodes below.
                    </p>
                  </div>

                  <dl className="space-y-1.5 rounded border border-slate-800 bg-onyx-bg p-2.5 font-mono text-[11px]">
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Version</dt>
                      <dd className="text-cyan-300">v{activeTopology.version}</dd>
                    </div>
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Backend</dt>
                      <dd className="uppercase text-slate-200">{activeTopology.tor_backend}</dd>
                    </div>
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Lab CIDR</dt>
                      <dd className="text-slate-200">{activeTopology.lab_cidr}</dd>
                    </div>
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Nodes / Links</dt>
                      <dd className="text-slate-200">
                        {nodesList.length} / {linksList.length}
                      </dd>
                    </div>
                  </dl>

                  {/* Accessible Quick-Connect Link Form */}
                  <div className="space-y-2 rounded border border-slate-800 bg-onyx-bg/70 p-2.5">
                    <div className="flex items-center gap-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-cyan-300">
                      <Link2 className="h-3.5 w-3.5" />
                      Connect Nodes
                    </div>
                    <select
                      aria-label="Link Endpoint A"
                      value={connectA}
                      onChange={(e) => setConnectA(e.target.value)}
                      className="w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
                    >
                      <option value="">Select endpoint A…</option>
                      {nodesList.map((n) => (
                        <option key={n.id} value={n.id}>
                          {n.name} ({NODE_KIND_META[n.kind].shortBadge})
                        </option>
                      ))}
                    </select>
                    <select
                      aria-label="Link Endpoint B"
                      value={connectB}
                      onChange={(e) => setConnectB(e.target.value)}
                      className="w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
                    >
                      <option value="">Select endpoint B…</option>
                      {nodesList.map((n) => (
                        <option key={n.id} value={n.id}>
                          {n.name} ({NODE_KIND_META[n.kind].shortBadge})
                        </option>
                      ))}
                    </select>
                    <select
                      aria-label="New Link Kind"
                      value={connectKind}
                      onChange={(e) => setConnectKind(e.target.value as LinkKind)}
                      className="w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
                    >
                      <option value="wan">wan</option>
                      <option value="lan">lan</option>
                      <option value="logical">logical</option>
                    </select>
                    <button
                      type="button"
                      disabled={mutating || !connectA || !connectB || connectA === connectB}
                      onClick={() => void handleConnectNodes(connectA, connectB, connectKind)}
                      className="w-full rounded border border-cyan-600 bg-cyan-950/70 px-2.5 py-1.5 font-mono text-xs font-medium text-cyan-200 hover:bg-cyan-900 disabled:opacity-50"
                    >
                      Create Link
                    </button>
                  </div>
                </div>
              )}
            </aside>
          </div>

          {/* Unified Phase 14 Live Attack & Defence Command Dock inside Network Architect */}
          <LiveCommandDock
            activeCommands={geoCommands}
            mutating={geoMutating}
            compact
            selectedNodeId={selectedNodeId}
            selectedNodeName={selectedNode?.name ?? null}
            onTrigger={(commandId) => {
              if (!ensureAuth()) return;
              void executeCommand(commandId, activeTopologyId, selectedNodeId);
            }}
            onClear={(commandId) => {
              if (!ensureAuth()) return;
              void clearCommand(commandId);
            }}
          />

          {/* Direct Protocol & Pluggable Transport Manager */}
          <ProtocolQuickManager />
          <TunnelAttackSuitePanel compact />

          {/* One-Click Curated Scenarios & Unified Runner */}
          <UnifiedScenarioRunner
            compact
            onScenarioExecuted={(res) =>
              setStatusMessage(`Scenario '${res.scenario.title}' executed & synced across ONYX.`)
            }
          />

          {/* Live Infrastructure Failure Impact Modeling */}
          <FailureImpactPanel />

          {/* Bottom Validation Panel */}
          <ValidationPanel
            validation={validation}
            running={mutating}
            onRunValidation={() => {
              if (!ensureAuth()) return;
              void validateActiveTopology();
            }}
            onSelectIssue={handleSelectValidationIssue}
          />
        </div>
      )}
    </div>
  );
}
