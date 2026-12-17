import { useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ProvenanceBadge } from "../components/ProvenanceBadge";
import { DataTable, MetricTile, Panel, StatusBadge, type Column, type StatusVariant } from "../components/ui";
import { onyxApi } from "../services/api";
import { useGeoStore } from "../stores/geoStore";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type { NodeModel, SocksProbeResponse, TorNodeTorrcResponse } from "../types/api";

function toStatusVariant(status: string): StatusVariant {
  switch (status) {
    case "running":
      return "running";
    case "bootstrapping":
      return "bootstrapping";
    case "starting":
      return "starting";
    case "deploying":
      return "deploying";
    case "degraded":
      return "degraded";
    case "isolated":
      return "isolated";
    case "failed":
      return "failed";
    case "stopped":
      return "stopped";
    default:
      return "defined";
  }
}

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KiB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MiB`;
}

export function TorInfrastructurePage() {
  const auth = useSystemStore((s) => s.auth);
  const capabilities = useSystemStore((s) => s.capabilities);
  const setAuthModalOpen = useUiStore((s) => s.setAuthModalOpen);
  const setSelectedNodeId = useUiStore((s) => s.setSelectedNodeId);
  const setActiveSection = useUiStore((s) => s.setActiveSection);

  const topologies = useTopologyStore((s) => s.topologies);
  const activeTopology = useTopologyStore((s) => s.activeTopology);
  const loadTopologyList = useTopologyStore((s) => s.loadTopologyList);
  const loadTopology = useTopologyStore((s) => s.loadTopology);
  const geoNodes = useGeoStore((s) => s.nodes);
  const navigateWithContext = useUiStore((s) => s.navigateWithContext);

  const installation = useTorStore((s) => s.installation);
  const deployments = useTorStore((s) => s.deployments);
  const activeDeployment = useTorStore((s) => s.activeDeployment);
  const consensus = useTorStore((s) => s.consensus);
  const busyAction = useTorStore((s) => s.busyAction);
  const error = useTorStore((s) => s.error);
  const loadInstallation = useTorStore((s) => s.loadInstallation);
  const refreshLiveTorState = useTorStore((s) => s.refreshLiveTorState);
  const deployTopology = useTorStore((s) => s.deployTopology);
  const stopDeployment = useTorStore((s) => s.stopDeployment);
  const restartNode = useTorStore((s) => s.restartNode);
  const sendNewnym = useTorStore((s) => s.sendNewnym);
  const runSocksProbe = useTorStore((s) => s.runSocksProbe);
  const clearError = useTorStore((s) => s.clearError);

  const deployableTopologies = useMemo(
    () =>
      topologies.filter(
        (t) =>
          t.tor_backend === "loopback" ||
          (t.tor_backend === "namespaced" && Boolean(capabilities?.features?.namespaced_tor?.available))
      ),
    [topologies, capabilities]
  );

  const [selectedTopoId, setSelectedTopoId] = useState<string>("");
  const [lowerTab, setLowerTab] = useState<"consensus" | "torrc" | "warnings">("consensus");
  const [torrcDetail, setTorrcDetail] = useState<TorNodeTorrcResponse | null>(null);
  const [torrcLoading, setTorrcLoading] = useState(false);
  const [probeResult, setProbeResult] = useState<SocksProbeResponse | null>(null);
  const [presetBusy, setPresetBusy] = useState<string | null>(null);
  const [localBanner, setLocalBanner] = useState<string | null>(null);

  useEffect(() => {
    void loadInstallation();
    void refreshLiveTorState();
    void loadTopologyList(false);
  }, [loadInstallation, refreshLiveTorState, loadTopologyList]);

  useEffect(() => {
    if (activeTopology?.id && deployableTopologies.some((t) => t.id === activeTopology.id)) {
      setSelectedTopoId(activeTopology.id);
    }
  }, [activeTopology?.id, deployableTopologies]);

  const daemonBwChartData = useMemo(
    () =>
      (activeDeployment?.nodes ?? [])
        .filter((n) => n.execution === "tor_process")
        .map((n) => ({
          node: n.node_name,
          rxKiB: Math.round(((n.bytes_read ?? 0) / 1024) * 10) / 10,
          txKiB: Math.round(((n.bytes_written ?? 0) / 1024) * 10) / 10,
        })),
    [activeDeployment]
  );

  const effectiveSelectedTopoId =
    selectedTopoId ||
    (activeTopology && deployableTopologies.some((t) => t.id === activeTopology.id)
      ? activeTopology.id
      : deployableTopologies[0]?.id ?? "");

  const selectedTopoMeta = useMemo(
    () => deployableTopologies.find((t) => t.id === effectiveSelectedTopoId) ?? null,
    [deployableTopologies, effectiveSelectedTopoId]
  );

  // Live poll while a deployment is active
  useEffect(() => {
    if (!activeDeployment || activeDeployment.status === "stopped" || activeDeployment.status === "failed") {
      return;
    }
    const timer = window.setInterval(() => {
      void refreshLiveTorState();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [activeDeployment, refreshLiveTorState]);

  const requireAuth = (): boolean => {
    if (!auth?.authenticated && auth?.auth_mode !== "local") {
      setAuthModalOpen(true);
      return false;
    }
    return true;
  };

  const handleCreatePreset = async (presetId: "lab-min" | "lab-small" | "lab-min-ns" | "lab-small-ns") => {
    if (!requireAuth()) return;
    setPresetBusy(presetId);
    setLocalBanner(null);
    clearError();
    try {
      const created = await onyxApi.createLoopbackPreset(presetId);
      await loadTopologyList(false);
      await loadTopology(created.topology.id);
      setSelectedTopoId(created.topology.id);
      setLocalBanner(
        `Created ${created.topology.tor_backend} topology '${created.topology.name}' (${(created.topology.nodes ?? []).length} nodes).`
      );
    } catch (err) {
      setLocalBanner(err instanceof Error ? err.message : "Failed to create preset");
    } finally {
      setPresetBusy(null);
    }
  };

  const handleDeploy = async () => {
    if (!requireAuth() || !effectiveSelectedTopoId) return;
    setLocalBanner(null);
    setProbeResult(null);
    clearError();
    try {
      const dep = await deployTopology(effectiveSelectedTopoId);
      setLocalBanner(
        `Deployment ${dep.id} started (${dep.tor_backend}, ${dep.isolation_level} isolation).`
      );
    } catch {
      // error is surfaced in torStore.error
    }
  };

  const handleStop = async () => {
    if (!requireAuth() || !activeDeployment) return;
    setLocalBanner(null);
    clearError();
    try {
      await stopDeployment(activeDeployment.id);
      setTorrcDetail(null);
      setLocalBanner(`Deployment ${activeDeployment.id} stopped cleanly (zero orphan PIDs).`);
    } catch {
      // handled in store
    }
  };

  const handleInspectTorrc = async (nodeId: string) => {
    if (!activeDeployment) return;
    setLowerTab("torrc");
    setTorrcLoading(true);
    try {
      const detail = await onyxApi.getTorNodeTorrc(nodeId, activeDeployment.id);
      setTorrcDetail(detail);
    } catch (err) {
      setLocalBanner(err instanceof Error ? err.message : "Failed to load torrc");
    } finally {
      setTorrcLoading(false);
    }
  };

  const handleQuickProbe = async (targetKind: "exit_http" | "onion_service") => {
    if (!requireAuth() || !activeDeployment) return;
    const clientNode = (activeDeployment.nodes ?? []).find((n) => n.kind === "tor_client" && n.socks_port);
    if (!clientNode) {
      setLocalBanner("No active Tor client with SocksPort found in this deployment.");
      return;
    }
    setLocalBanner(null);
    try {
      const res = await runSocksProbe({
        deployment_id: activeDeployment.id,
        client_node_id: clientNode.node_id,
        target_kind: targetKind,
        path: "/",
      });
      setProbeResult(res);
    } catch {
      // handled in store
    }
  };

  const activeClients = useMemo(
    () => (activeDeployment?.nodes ?? []).filter((n) => n.kind === "tor_client"),
    [activeDeployment]
  );
  const activeOnionNodes = useMemo(
    () => (activeDeployment?.nodes ?? []).filter((n) => n.kind === "onion_service"),
    [activeDeployment]
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">Tor Infrastructure</h2>
          <p className="mt-0.5 text-xs text-slate-400">
            Private TestingTorNetwork loopback deployment, live consensus inspection, daemon health,
            and strict torrc security auditing.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={presetBusy !== null}
            onClick={() => void handleCreatePreset("lab-min")}
            className="rounded border border-onyx-border bg-onyx-surface px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:border-onyx-accent disabled:opacity-50"
          >
            {presetBusy === "lab-min" ? "Creating…" : "+ Preset: lab-min (Lightweight)"}
          </button>
          <button
            type="button"
            disabled={presetBusy !== null}
            onClick={() => void handleCreatePreset("lab-small")}
            className="rounded border border-onyx-border bg-onyx-surface px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:border-onyx-accent disabled:opacity-50"
          >
            {presetBusy === "lab-small" ? "Creating…" : "+ Preset: lab-small (Loopback)"}
          </button>
          <button
            type="button"
            disabled={presetBusy !== null || !capabilities?.features?.namespaced_tor?.available}
            title={
              capabilities?.features?.namespaced_tor?.available
                ? "Create Linux netns lab-min topology"
                : capabilities?.features?.namespaced_tor?.remedy ?? "Requires onyx-labd"
            }
            onClick={() => void handleCreatePreset("lab-min-ns")}
            className="rounded border border-cyan-700/70 bg-cyan-950/40 px-2.5 py-1.5 text-xs font-medium text-cyan-200 hover:border-cyan-400 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {presetBusy === "lab-min-ns" ? "Creating…" : "+ Preset: lab-min (Namespaced)"}
          </button>
          <button
            type="button"
            disabled={presetBusy !== null || !capabilities?.features?.namespaced_tor?.available}
            title={
              capabilities?.features?.namespaced_tor?.available
                ? "Create Linux netns lab-small topology"
                : capabilities?.features?.namespaced_tor?.remedy ?? "Requires onyx-labd"
            }
            onClick={() => void handleCreatePreset("lab-small-ns")}
            className="rounded border border-cyan-700/70 bg-cyan-950/40 px-2.5 py-1.5 text-xs font-medium text-cyan-200 hover:border-cyan-400 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {presetBusy === "lab-small-ns" ? "Creating…" : "+ Preset: lab-small (Namespaced)"}
          </button>
          <button
            type="button"
            onClick={() => void refreshLiveTorState()}
            className="rounded border border-onyx-border bg-onyx-surface px-2.5 py-1.5 text-xs font-medium text-slate-300 hover:border-slate-500"
          >
            Refresh
          </button>
        </div>
      </div>

      {(error || localBanner) && (
        <div
          className={`flex items-center justify-between rounded-md border px-3 py-2 text-xs ${
            error
              ? "border-rose-700/70 bg-rose-950/60 text-rose-200"
              : "border-cyan-700/60 bg-cyan-950/50 text-cyan-200"
          }`}
        >
          <span>{error ?? localBanner}</span>
          <button
            type="button"
            onClick={() => {
              clearError();
              setLocalBanner(null);
            }}
            className="ml-3 text-[11px] underline opacity-80 hover:opacity-100"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Deployment Controls + Active Summary */}
      <Panel
        title="Tor Network Deployment Control"
        subtitle="Deploy private TestingTorNetwork topologies on loopback (process-only) or Linux namespaces via onyx-labd (full tc/netem & egress lockdown)."
        mode="real"
        source="/api/v1/deployments"
        actions={
          <StatusBadge
            variant={activeDeployment ? toStatusVariant(activeDeployment.status) : "stopped"}
            label={activeDeployment ? activeDeployment.status : "no active deployment"}
          />
        }
      >
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-[260px] flex-1">
            <label
              htmlFor="tor-deploy-topo-select"
              className="block text-[11px] font-medium text-slate-400"
            >
              Target Topology ({capabilities?.labd_reachable ? "Loopback & Namespaced" : "Loopback — start onyx-labd for Namespaced"})
            </label>
            <select
              id="tor-deploy-topo-select"
              value={effectiveSelectedTopoId}
              onChange={(e) => {
                const nextId = e.target.value;
                setSelectedTopoId(nextId);
                if (nextId) void loadTopology(nextId);
              }}
              className="mt-1 w-full rounded border border-onyx-border bg-onyx-surface px-2.5 py-1.5 text-xs text-slate-100"
            >
              {deployableTopologies.length === 0 && (
                <option value="">No deployable topologies — create a preset above</option>
              )}
              {deployableTopologies.map((topo) => (
                <option key={topo.id} value={topo.id}>
                  [{topo.tor_backend.toUpperCase()}] {topo.name} (v{topo.version} · {topo.node_count} nodes · {topo.lab_cidr})
                </option>
              ))}
            </select>
          </div>

          <button
            type="button"
            disabled={!effectiveSelectedTopoId || busyAction !== null || Boolean(activeDeployment && activeDeployment.status !== "stopped" && activeDeployment.status !== "failed")}
            onClick={() => void handleDeploy()}
            className="rounded bg-onyx-accent px-3.5 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-300 disabled:opacity-40"
          >
            {busyAction === "deploy"
              ? "Deploying…"
              : selectedTopoMeta?.tor_backend === "namespaced"
                ? "Deploy Namespaced Tor"
                : "Deploy Loopback Tor"}
          </button>

          {activeDeployment &&
            activeDeployment.status !== "stopped" &&
            activeDeployment.status !== "failed" && (
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={() => void handleStop()}
                className="rounded border border-rose-600/80 bg-rose-950/70 px-3.5 py-1.5 text-xs font-semibold text-rose-200 hover:bg-rose-900/70 disabled:opacity-40"
              >
                {busyAction === "stop" ? "Stopping…" : "Stop Deployment"}
              </button>
            )}
        </div>

        {activeDeployment && (
          <div className="mt-4 space-y-3">
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
              <MetricTile
                label="Deployment Status"
                value={activeDeployment.status.toUpperCase()}
                subtitle={
                  activeDeployment.isolation_level === "namespaced"
                    ? "Isolation: namespaced (netns + nftables)"
                    : `Isolation: ${activeDeployment.isolation_level} (process-level)`
                }
                mode="real"
                source="/api/v1/deployments/{id}"
              />
              <MetricTile
                label="Consensus"
                value={activeDeployment.consensus_ready ? "READY" : "VOTING"}
                subtitle={
                  activeDeployment.consensus_ready_elapsed_s !== null &&
                  activeDeployment.consensus_ready_elapsed_s !== undefined
                    ? `Ready in ${activeDeployment.consensus_ready_elapsed_s}s`
                    : "Waiting for authority vote"
                }
                mode="real"
                source="tor.control:NEWCONSENSUS"
              />
              <MetricTile
                label="Aggregate Bootstrap"
                value={`${activeDeployment.bootstrap_progress_pct}%`}
                subtitle={`${(activeDeployment.nodes ?? []).filter((n) => n.execution === "tor_process").length} Tor daemons`}
                mode="real"
                source="tor.control:STATUS_CLIENT"
              />
              <MetricTile
                label="Active / Total Circuits"
                value={`${activeDeployment.active_circuit_count ?? 0} / ${activeDeployment.total_circuit_count ?? 0}`}
                subtitle="Observed across connected controllers"
                mode="real"
                source="tor.control:CIRC"
              />
              <MetricTile
                label="Tor Log Warnings"
                value={String(activeDeployment.warnings_count ?? 0)}
                subtitle="Captured WARN/ERR lines"
                mode="real"
                source="tor.control:WARN"
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-onyx-border/70 bg-onyx-surface/70 px-3 py-2 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                {activeDeployment.isolation_level === "namespaced" ? (
                  <StatusBadge variant="ok" label="LINUX NETNS ISOLATION (NFTABLES LOCKED)" />
                ) : (
                  <StatusBadge variant="warning" label="PROCESS-LEVEL ISOLATION ONLY (LOOPBACK)" />
                )}
                {activeOnionNodes.map((hs) => (
                  <span key={hs.node_id} className="font-mono text-[11px] text-purple-300">
                    {hs.node_name}: {hs.onion_address ?? "generating .onion…"}
                  </span>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={activeClients.length === 0 || busyAction !== null}
                  onClick={() => void handleQuickProbe("exit_http")}
                  className="rounded border border-emerald-700/70 bg-emerald-950/60 px-2.5 py-1 text-[11px] font-medium text-emerald-200 hover:bg-emerald-900/60 disabled:opacity-40"
                >
                  {busyAction === "probe:exit_http" ? "Probing…" : "Probe Exit → Lab HTTP"}
                </button>
                <button
                  type="button"
                  disabled={
                    activeClients.length === 0 ||
                    !activeOnionNodes.some((n) => Boolean(n.onion_address)) ||
                    busyAction !== null
                  }
                  onClick={() => void handleQuickProbe("onion_service")}
                  className="rounded border border-purple-700/70 bg-purple-950/60 px-2.5 py-1 text-[11px] font-medium text-purple-200 hover:bg-purple-900/60 disabled:opacity-40"
                >
                  {busyAction === "probe:onion_service" ? "Probing…" : "Probe Client → .onion"}
                </button>
                <button
                  type="button"
                  onClick={() => setActiveSection("circuit-explorer")}
                  className="rounded border border-cyan-700/70 bg-cyan-950/60 px-2.5 py-1 text-[11px] font-medium text-cyan-200 hover:bg-cyan-900/60"
                >
                  Open Circuit Explorer →
                </button>
              </div>
            </div>

            {probeResult && (
              <div
                className={`rounded border px-3 py-2 text-xs ${
                  probeResult.ok
                    ? "border-emerald-700/70 bg-emerald-950/40 text-emerald-200"
                    : "border-rose-700/70 bg-rose-950/40 text-rose-200"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <ProvenanceBadge mode="real" />
                    <span className="font-semibold">
                      SOCKS5h {probeResult.target_kind === "onion_service" ? ".onion" : "Exit"} Probe:{" "}
                      {probeResult.ok ? `HTTP ${probeResult.http_status}` : "FAILED"}
                    </span>
                    <span className="font-mono text-[11px] text-slate-300">
                      {probeResult.client_node_name} → {probeResult.target_host}:{probeResult.target_port}
                    </span>
                  </div>
                  <span className="font-mono text-[11px]">
                    {probeResult.latency_ms} ms · {probeResult.bytes_received} B
                  </span>
                </div>
                {probeResult.error && <p className="mt-1 text-rose-300">{probeResult.error}</p>}
                {probeResult.body_preview && (
                  <pre className="mt-1.5 overflow-x-auto rounded bg-slate-950/70 p-2 font-mono text-[11px] text-slate-300">
                    {probeResult.body_preview}
                  </pre>
                )}
              </div>
            )}
          </div>
        )}
      </Panel>

      {/* Per-Daemon Bandwidth Comparison Chart (when live) + Active Topology Blueprint Table */}
      {daemonBwChartData.length > 0 && (
        <Panel
          title="Live Tor Daemon Throughput (RX / TX KiB)"
          subtitle="Synchronized with active deployment BW counters."
          mode="real"
          source="/api/v1/deployments/{id}/nodes"
        >
          <div className="h-48 w-full">
            <ResponsiveContainer width="100%" height="100%" minWidth={0}>
              <BarChart data={daemonBwChartData} margin={{ top: 8, right: 16, left: 0, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="node" stroke="#94a3b8" tick={{ fontSize: 10 }} />
                <YAxis stroke="#94a3b8" tick={{ fontSize: 10 }} unit=" KiB" />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0b1120",
                    borderColor: "#334155",
                    color: "#e2e8f0",
                    fontSize: "11px",
                    fontFamily: "monospace",
                  }}
                />
                <Legend wrapperStyle={{ fontSize: "10px" }} />
                <Bar dataKey="rxKiB" name="RX (KiB)" fill="#10b981" radius={[3, 3, 0, 0]} />
                <Bar dataKey="txKiB" name="TX (KiB)" fill="#38bdf8" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>
      )}

      {!activeDeployment && activeTopology && (activeTopology.nodes ?? []).length > 0 && (
        <Panel
          title={`Synced Active Topology Roster — ${activeTopology.name} (${(activeTopology.nodes ?? []).length} nodes)`}
          subtitle="Live node roles, countries, ASNs, and transports synchronized from Globe Mode / Network Architect."
          mode="real"
          source="network.topology"
        >
          <DataTable
            rows={activeTopology.nodes ?? []}
            rowKey={(n) => n.id}
            searchPlaceholder="Filter node, role, country, or ASN…"
            searchFilter={(n, q) => {
              const g = geoNodes[n.id];
              return `${n.name} ${n.kind} ${g?.country_code ?? ""} ${g?.country_name ?? ""} ${g?.as_number ?? ""}`
                .toLowerCase()
                .includes(q);
            }}
            maxHeightClassName="max-h-64"
            columns={
              [
                {
                  key: "name",
                  header: "Node",
                  sortValue: (n) => n.name,
                  render: (n) => (
                    <button
                      type="button"
                      onClick={() => navigateWithContext("network-architect", { nodeId: n.id })}
                      className="font-mono font-semibold text-cyan-300 hover:underline"
                    >
                      {n.name}
                    </button>
                  ),
                },
                {
                  key: "kind",
                  header: "Role",
                  sortValue: (n) => n.kind,
                  render: (n) => <span className="font-mono text-slate-300">{n.kind}</span>,
                },
                {
                  key: "country",
                  header: "Country / ASN",
                  sortValue: (n) => geoNodes[n.id]?.country_code ?? "",
                  render: (n) => {
                    const g = geoNodes[n.id];
                    return g ? (
                      <span className="font-mono text-slate-200">
                        {g.country_code} · {g.hub_city} ({g.as_number})
                      </span>
                    ) : (
                      <span className="text-slate-500">—</span>
                    );
                  },
                },
                {
                  key: "transport",
                  header: "Transport / Medium",
                  sortValue: (n) => geoNodes[n.id]?.transport_preference ?? "auto",
                  render: (n) => (
                    <span className="font-mono text-emerald-300">
                      {String(n.config?.transport ?? n.config?.bridge_transport ?? geoNodes[n.id]?.transport_preference ?? "auto")}
                    </span>
                  ),
                },
              ] as Column<NodeModel>[]
            }
          />
        </Panel>
      )}

      {/* Per-Daemon Runtime Table */}
      <Panel
        title="Deployed Daemons & Lab Services"
        subtitle="Click any node name to focus it in the shared Inspector / Architect / Globe selection."
        mode="real"
        source="/api/v1/deployments/{id}/nodes"
      >
        {!activeDeployment || (activeDeployment.nodes ?? []).length === 0 ? (
          <p className="text-xs text-slate-400">
            No active deployment. Select a loopback topology above (or create the{" "}
            <span className="font-mono text-slate-200">lab-min</span> /{" "}
            <span className="font-mono text-slate-200">lab-small</span> preset) and click{" "}
            <span className="font-semibold text-slate-200">Deploy Loopback Tor</span>.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-onyx-border text-[11px] uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="py-2 pr-3">Node</th>
                  <th className="py-2 pr-3">Kind</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Bootstrap</th>
                  <th className="py-2 pr-3">PID / RSS</th>
                  <th className="py-2 pr-3">Ports</th>
                  <th className="py-2 pr-3">Fingerprint / Flags</th>
                  <th className="py-2 pr-3">Traffic (RX / TX)</th>
                  <th className="py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-onyx-border/50">
                {(activeDeployment.nodes ?? []).map((node) => (
                  <tr key={node.node_id} className="hover:bg-slate-800/30">
                    <td className="py-2 pr-3 font-medium">
                      <button
                        type="button"
                        onClick={() => setSelectedNodeId(node.node_id)}
                        className="text-left text-onyx-accent hover:underline"
                      >
                        {node.node_name}
                      </button>
                      <div className="mt-0.5 flex flex-wrap gap-1">
                        {node.intro_role && <StatusBadge variant="info" label="INTRO" />}
                        {node.rend_role && <StatusBadge variant="isolated" label="REND" />}
                      </div>
                    </td>
                    <td className="py-2 pr-3 font-mono text-[11px] text-slate-300">{node.kind}</td>
                    <td className="py-2 pr-3">
                      <StatusBadge variant={toStatusVariant(node.status)} label={node.status} />
                    </td>
                    <td className="py-2 pr-3 font-mono text-[11px] text-slate-200">
                      {node.execution === "tor_process" ? `${node.bootstrap_pct}%` : "—"}
                    </td>
                    <td className="py-2 pr-3 font-mono text-[11px] text-slate-300">
                      {node.pid ?? "—"}
                      {node.rss_mb !== null && node.rss_mb !== undefined ? ` · ${node.rss_mb} MiB` : ""}
                    </td>
                    <td className="py-2 pr-3 font-mono text-[11px] text-slate-300">
                      {[
                        node.or_port ? `OR:${node.or_port}` : null,
                        node.dir_port ? `Dir:${node.dir_port}` : null,
                        node.socks_port ? `SOCKS:${node.socks_port}` : null,
                        node.pt_port ? `PT:${node.pt_port}` : null,
                        node.http_port ? `HTTP:${node.http_port}` : null,
                      ]
                        .filter(Boolean)
                        .join(" ") || "—"}
                    </td>
                    <td className="py-2 pr-3">
                      {node.tor_fingerprint ? (
                        <div className="space-y-1">
                          <div
                            title={node.tor_fingerprint}
                            className="font-mono text-[10px] text-slate-300"
                          >
                            {node.tor_fingerprint.slice(0, 12)}…
                          </div>
                          <div className="flex flex-wrap gap-1">
                            {(node.tor_flags ?? []).map((f) => (
                              <span
                                key={f}
                                className="rounded bg-slate-800 px-1 py-0.5 font-mono text-[10px] text-cyan-300"
                              >
                                {f}
                              </span>
                            ))}
                          </div>
                        </div>
                      ) : node.onion_address ? (
                        <span className="font-mono text-[10px] text-purple-300">
                          {node.onion_address.slice(0, 22)}….onion
                        </span>
                      ) : (
                        <span className="text-slate-500">—</span>
                      )}
                    </td>
                    <td className="py-2 pr-3 font-mono text-[11px] text-slate-300">
                      {node.execution === "tor_process"
                        ? `${formatBytes(node.bytes_read ?? 0)} / ${formatBytes(node.bytes_written ?? 0)}`
                        : "—"}
                    </td>
                    <td className="py-2 text-right">
                      {node.execution === "tor_process" && (
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => void handleInspectTorrc(node.node_id)}
                            className="rounded border border-onyx-border bg-onyx-surface px-2 py-0.5 text-[11px] text-slate-200 hover:border-onyx-accent"
                          >
                            torrc
                          </button>
                          {node.kind === "tor_client" && (
                            <button
                              type="button"
                              disabled={busyAction !== null}
                              onClick={() => {
                                if (!requireAuth()) return;
                                void sendNewnym(node.node_id, activeDeployment.id);
                              }}
                              className="rounded border border-cyan-700/70 bg-cyan-950/60 px-2 py-0.5 text-[11px] text-cyan-200 hover:bg-cyan-900/60 disabled:opacity-40"
                            >
                              NEWNYM
                            </button>
                          )}
                          <button
                            type="button"
                            disabled={busyAction !== null}
                            onClick={() => {
                              if (!requireAuth()) return;
                              void restartNode(activeDeployment.id, node.node_id);
                            }}
                            className="rounded border border-amber-700/70 bg-amber-950/50 px-2 py-0.5 text-[11px] text-amber-200 hover:bg-amber-900/50 disabled:opacity-40"
                          >
                            Restart
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      {/* Consensus / Torrc Audit / Warnings */}
      <Panel
        title="Consensus, Torrc Audit & Daemon Warnings"
        mode="real"
        source="/api/v1/tor/consensus"
        actions={
          <div className="flex items-center gap-1 rounded border border-onyx-border bg-onyx-surface p-0.5 text-[11px]">
            {(["consensus", "torrc", "warnings"] as const).map((tab) => (
              <button
                key={tab}
                type="button"
                onClick={() => setLowerTab(tab)}
                className={`rounded px-2.5 py-1 font-medium capitalize ${
                  lowerTab === tab
                    ? "bg-onyx-accent/20 text-onyx-accent"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {tab === "torrc" ? "Generated torrc" : tab}
              </button>
            ))}
          </div>
        }
      >
        {lowerTab === "consensus" && (
          <div>
            {!consensus || (consensus.routers ?? []).length === 0 ? (
              <p className="text-xs text-slate-400">
                No consensus entries available yet. Consensus populates automatically from authority{" "}
                <span className="font-mono">GETINFO ns/all</span> once authorities complete voting.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-onyx-border text-[11px] uppercase tracking-wider text-slate-400">
                    <tr>
                      <th className="py-2 pr-3">Nickname</th>
                      <th className="py-2 pr-3">Mapped Node</th>
                      <th className="py-2 pr-3">Configured Role</th>
                      <th className="py-2 pr-3">Assigned Consensus Flags</th>
                      <th className="py-2 pr-3">Endpoint</th>
                      <th className="py-2">Fingerprint</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-onyx-border/50">
                    {(consensus.routers ?? []).map((r) => (
                      <tr key={r.fingerprint} className="hover:bg-slate-800/30">
                        <td className="py-2 pr-3 font-mono text-slate-100">{r.nickname}</td>
                        <td className="py-2 pr-3">
                          {r.node_id ? (
                            <button
                              type="button"
                              onClick={() => setSelectedNodeId(r.node_id ?? null)}
                              className="text-onyx-accent hover:underline"
                            >
                              {r.node_name}
                            </button>
                          ) : (
                            <span className="text-amber-300">unknown relay</span>
                          )}
                        </td>
                        <td className="py-2 pr-3 font-mono text-[11px] text-slate-300">
                          {r.configured_role ?? "—"}
                        </td>
                        <td className="py-2 pr-3">
                          <div className="flex flex-wrap gap-1">
                            {(r.flags ?? []).map((flag) => (
                              <span
                                key={flag}
                                className="rounded border border-cyan-800/60 bg-cyan-950/60 px-1.5 py-0.5 font-mono text-[10px] text-cyan-200"
                              >
                                {flag}
                              </span>
                            ))}
                          </div>
                        </td>
                        <td className="py-2 pr-3 font-mono text-[11px] text-slate-300">
                          {r.address}:{r.or_port}
                          {r.dir_port > 0 ? ` / Dir:${r.dir_port}` : ""}
                        </td>
                        <td className="py-2 font-mono text-[10px] text-slate-400">{r.fingerprint}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {lowerTab === "torrc" && (
          <div className="space-y-3">
            {torrcLoading ? (
              <p className="text-xs text-slate-400">Loading audited torrc…</p>
            ) : !torrcDetail ? (
              <p className="text-xs text-slate-400">
                Click <span className="font-mono text-slate-200">torrc</span> on any Tor daemon row
                above to inspect its redacted configuration, security audit verdict, and
                public-network deviations.
              </p>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-xs text-slate-200">
                    <span className="font-semibold">{torrcDetail.node_name}</span>{" "}
                    <span className="font-mono text-slate-400">({torrcDetail.kind})</span>
                  </div>
                  <StatusBadge
                    variant={torrcDetail.audit.passed ? "ok" : "failed"}
                    label={torrcDetail.audit.passed ? "AUDIT PASSED" : "AUDIT FAILED"}
                  />
                </div>
                {torrcDetail.audit.deviations && torrcDetail.audit.deviations.length > 0 && (
                  <div className="rounded border border-amber-700/50 bg-amber-950/30 p-3">
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-amber-300">
                      Deviations from Public Tor Defaults (Lab-Only)
                    </div>
                    <ul className="mt-1.5 space-y-1 text-xs text-amber-100/90">
                      {torrcDetail.audit.deviations.map((dev) => (
                        <li key={dev.directive}>
                          <span className="font-mono text-amber-200">
                            {dev.directive} {dev.value}
                          </span>{" "}
                          — {dev.reason}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                <pre className="max-h-80 overflow-auto rounded border border-onyx-border bg-slate-950/80 p-3 font-mono text-[11px] leading-relaxed text-slate-200">
                  {torrcDetail.torrc_redacted}
                </pre>
              </>
            )}
          </div>
        )}

        {lowerTab === "warnings" && (
          <div>
            {!activeDeployment || (activeDeployment.recent_warnings ?? []).length === 0 ? (
              <p className="text-xs text-slate-400">No Tor WARN/ERR log messages recorded.</p>
            ) : (
              <div className="max-h-72 space-y-1.5 overflow-auto font-mono text-[11px]">
                {(activeDeployment.recent_warnings ?? []).map((w, idx) => (
                  <div
                    key={`${w.timestamp}-${idx}`}
                    className="rounded border border-amber-800/40 bg-amber-950/20 px-2.5 py-1.5 text-amber-200"
                  >
                    <span className="text-slate-400">[{w.timestamp.slice(11, 19)}]</span>{" "}
                    <span className="font-semibold text-amber-300">{w.node_name}</span>:{" "}
                    {w.message}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </Panel>

      {/* Installation & Recent Deployment History */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Panel
          title="Tor & Pluggable Transport Installation"
          mode="real"
          source="/api/v1/tor/installation"
        >
          {!installation ? (
            <p className="text-xs text-slate-400">Probing local Tor toolchain…</p>
          ) : (
            <div className="space-y-2 text-xs">
              {[
                installation.tor,
                installation.tor_gencert,
                installation.obfs4proxy,
                installation.lyrebird,
                installation.webtunnel,
                installation.snowflake_client,
              ].map((tool) => (
                <div
                  key={tool.name}
                  className="flex flex-wrap items-center justify-between gap-2 rounded border border-onyx-border/60 bg-onyx-surface/50 px-2.5 py-1.5"
                >
                  <div>
                    <span className="font-mono font-medium text-slate-100">{tool.name}</span>
                    {tool.path && (
                      <span className="ml-2 font-mono text-[10px] text-slate-400">{tool.path}</span>
                    )}
                    {tool.version && (
                      <div className="text-[11px] text-slate-400">{tool.version}</div>
                    )}
                  </div>
                  <StatusBadge variant={tool.found ? "found" : "missing"} />
                </div>
              ))}
              <div className="rounded border border-onyx-border/60 bg-onyx-surface/50 px-2.5 py-2">
                <div className="flex items-center justify-between">
                  <span className="font-medium text-slate-200">Chutney / Generator Mode</span>
                  <StatusBadge
                    variant="info"
                    label={installation.chutney.mode.replaceAll("_", " ")}
                  />
                </div>
                <p className="mt-1 text-[11px] text-slate-400">{installation.chutney.note}</p>
                <p className="mt-1 font-mono text-[10px] text-slate-500">
                  Pinned Chutney commit: {installation.chutney.pinned_commit} · Control client:{" "}
                  {installation.control_client}
                </p>
              </div>
            </div>
          )}
        </Panel>

        <Panel
          title="Deployment History"
          subtitle="Persisted loopback deployments recorded in SQLite."
          mode="real"
          source="/api/v1/deployments"
        >
          {deployments.length === 0 ? (
            <p className="text-xs text-slate-400">No deployments recorded yet.</p>
          ) : (
            <div className="max-h-72 overflow-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-onyx-border text-[11px] uppercase tracking-wider text-slate-400">
                  <tr>
                    <th className="py-1.5 pr-2">ID</th>
                    <th className="py-1.5 pr-2">Topology</th>
                    <th className="py-1.5 pr-2">Status</th>
                    <th className="py-1.5">Bootstrap</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-onyx-border/40">
                  {deployments.map((dep) => (
                    <tr key={dep.id}>
                      <td className="py-1.5 pr-2 font-mono text-[11px] text-slate-300">{dep.id}</td>
                      <td className="py-1.5 pr-2 text-slate-200">{dep.topology_name}</td>
                      <td className="py-1.5 pr-2">
                        <StatusBadge variant={toStatusVariant(dep.status)} label={dep.status} />
                      </td>
                      <td className="py-1.5 font-mono text-[11px] text-slate-300">
                        {dep.bootstrap_progress_pct}%
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}
