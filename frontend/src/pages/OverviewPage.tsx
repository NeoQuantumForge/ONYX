import { ProvenanceBadge } from "../components/ProvenanceBadge";
import {
  DataTable,
  LiveTimeSeriesChart,
  MetricTile,
  Panel,
  StatusBadge,
  type DataTableColumn,
} from "../components/ui";
import { useEventStore } from "../stores/eventStore";
import { useExperimentStore } from "../stores/experimentStore";
import { useMetricsStore } from "../stores/metricsStore";
import { useRuntimeStore } from "../stores/runtimeStore";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type { FeatureCapability, ToolProbe } from "../types/api";

function formatBytes(bytes: number): string {
  const gib = bytes / 1024 ** 3;
  if (gib >= 1) return `${gib.toFixed(2)} GiB`;
  const mib = bytes / 1024 ** 2;
  return `${mib.toFixed(1)} MiB`;
}

export function OverviewPage() {
  const health = useSystemStore((s) => s.health);
  const resources = useSystemStore((s) => s.resources);
  const capabilities = useSystemStore((s) => s.capabilities);
  const diagnostics = useSystemStore((s) => s.diagnostics);

  const events = useEventStore((s) => s.events);
  const cpuSeries = useMetricsStore((s) => s.cpuSeries);
  const ramAvailableMibSeries = useMetricsStore((s) => s.ramAvailableMibSeries);

  const activeTopologyName = useTopologyStore((s) => s.activeTopologyName);
  const topologyNodes = useTopologyStore((s) => s.nodes);
  const topologyLinks = useTopologyStore((s) => s.links);
  const topologyVersion = useTopologyStore((s) => s.version);

  const activeDeployment = useTorStore((s) => s.activeDeployment);
  const circuits = useTorStore((s) => s.circuits);
  const runtimeActiveCircuitCount = useRuntimeStore((s) => s.activeCircuitCount);
  const activeExperimentName = useExperimentStore((s) => s.activeExperimentName);

  const runningTorNodes = activeDeployment
    ? (activeDeployment.nodes ?? []).filter(
        (n) => n.status === "running" || n.status === "bootstrapping"
      ).length
    : 0;
  const liveCircuitsCount = circuits.filter(
    (c) => c.status === "BUILT" || c.status === "EXTENDED"
  ).length;
  const activeCircuitsCount =
    liveCircuitsCount > 0
      ? liveCircuitsCount
      : (activeDeployment?.active_circuit_count ?? runtimeActiveCircuitCount ?? 0);
  const labdReady = Boolean(capabilities?.labd_reachable);
  const liveCapReady = Boolean(capabilities?.features.live_capture?.available);
  const offlinePcapReady = Boolean(capabilities?.features.offline_pcap_analysis?.available);
  const activeJobsCount = diagnostics?.jobs.active_jobs ?? 0;

  const wsStatus = useUiStore((s) => s.wsStatus);
  const setActiveSection = useUiStore((s) => s.setActiveSection);
  const selectInspection = useUiStore((s) => s.selectInspection);
  const selectedInspection = useUiStore((s) => s.selectedInspection);

  const isDisconnected = wsStatus === "disconnected" || wsStatus === "reconnecting";
  const recentEvents = events.slice(-8).reverse();
  const featureRows = capabilities ? Object.values(capabilities.features) : [];
  const toolRows = capabilities ? Object.values(capabilities.tools) : [];

  const featureColumns: DataTableColumn<FeatureCapability>[] = [
    {
      key: "capability",
      header: "Capability",
      sortValue: (f) => f.capability,
      render: (f) => (
        <div>
          <div className="font-mono font-medium text-slate-200">{f.capability}</div>
          <div className="mt-0.5 text-[11px] text-slate-400">{f.reason}</div>
          {f.remedy && <div className="mt-0.5 font-mono text-[10px] text-cyan-300/90">{f.remedy}</div>}
        </div>
      ),
    },
    {
      key: "mode",
      header: "Mode",
      align: "center",
      sortValue: (f) => f.mode_scope,
      render: (f) => <ProvenanceBadge mode={f.mode_scope} />,
    },
    {
      key: "available",
      header: "Status",
      align: "right",
      sortValue: (f) => f.available,
      render: (f) => (
        <StatusBadge
          variant={f.available ? "available" : "unavailable"}
          label={f.available ? "AVAILABLE" : "UNAVAILABLE"}
        />
      ),
    },
  ];

  const toolColumns: DataTableColumn<ToolProbe>[] = [
    {
      key: "name",
      header: "Tool",
      sortValue: (t) => t.name,
      render: (t) => (
        <div>
          <div className="font-mono font-medium text-slate-200">{t.name}</div>
          {t.path && <div className="font-mono text-[10px] text-slate-500">{t.path}</div>}
        </div>
      ),
    },
    {
      key: "version",
      header: "Version",
      render: (t) => (
        <span className="block max-w-[200px] truncate font-mono text-[11px] text-slate-400">
          {t.version ?? "—"}
        </span>
      ),
    },
    {
      key: "found",
      header: "State",
      align: "right",
      sortValue: (t) => t.found,
      render: (t) => (
        <StatusBadge variant={t.found ? "found" : "missing"} label={t.found ? "FOUND" : "MISSING"} />
      ),
    },
  ];

  return (
    <div className="space-y-6">
      {/* Primary live telemetry cards bound directly to /api/v1/system/* */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricTile
          label="Control Plane & DB"
          value={health ? health.status.toUpperCase() : null}
          subtitle={
            health
              ? `${health.database.dialect} (${health.database.journal_mode ?? "native"}) · ${health.database.latency_ms} ms`
              : "Awaiting backend"
          }
          source="api:/system/health"
          mode="real"
          accent={health?.status === "ok" ? "emerald" : "amber"}
        />

        <MetricTile
          label="Host CPU Utilization"
          value={resources ? `${resources.cpu_percent.toFixed(1)}%` : null}
          subtitle={
            resources
              ? `${resources.cpu_logical_cores} logical threads · load1m ${resources.load_avg_1m ?? "n/a"}`
              : "monitor:psutil"
          }
          source={resources?.source ?? "monitor:psutil"}
          mode={resources?.mode ?? "real"}
          accent="cyan"
        />

        <MetricTile
          label="Host Available RAM"
          value={resources ? formatBytes(resources.ram_available_bytes) : null}
          subtitle={
            resources
              ? `of ${formatBytes(resources.ram_total_bytes)} (${resources.ram_percent.toFixed(1)}% used)`
              : "monitor:psutil"
          }
          source={resources?.source ?? "monitor:psutil"}
          mode={resources?.mode ?? "real"}
        />

        <MetricTile
          label="Dynamic Tor Budget"
          value={resources ? `${resources.admission.effective_tor_process_ceiling} daemons` : null}
          subtitle={
            resources
              ? `Profile: ${resources.admission.profile} · reserve ${formatBytes(resources.admission.min_free_ram_reserve_bytes)}`
              : "monitor:admission"
          }
          source="monitor:admission"
          mode="real"
          accent="emerald"
        />
      </div>

      {/* Live infrastructure, emulation, capture, and experiment readiness row */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-3 2xl:grid-cols-6">
        <MetricTile
          label="Topology Nodes"
          value={
            activeTopologyName
              ? `${Object.keys(topologyNodes).length} nodes`
              : "None loaded"
          }
          subtitle={
            activeTopologyName
              ? `${activeTopologyName} (v${topologyVersion ?? 1}) · ${Object.keys(topologyLinks).length} links`
              : "api:/topologies"
          }
          source="api:/topologies"
          mode="real"
          accent={activeTopologyName ? "cyan" : "default"}
        />
        <MetricTile
          label="Tor Processes"
          value={activeDeployment ? `${runningTorNodes} running` : "Idle"}
          subtitle={
            activeDeployment
              ? `${activeDeployment.tor_backend} · ${activeDeployment.status}`
              : "No active deployment"
          }
          source="tor.control:status"
          mode="real"
          accent={runningTorNodes > 0 ? "emerald" : "default"}
        />
        <MetricTile
          label="Active Circuits"
          value={activeDeployment ? `${activeCircuitsCount} built` : "—"}
          subtitle={
            activeDeployment
              ? `${circuits.length} total observed`
              : "Deploy Tor network to observe"
          }
          source="tor.control:CIRC"
          mode="real"
          accent={activeCircuitsCount > 0 ? "cyan" : "default"}
        />
        <MetricTile
          label="Kernel Emulation"
          value={capabilities ? (labdReady ? "READY" : "UNAVAILABLE") : null}
          subtitle={labdReady ? "onyx-labd tc/netem/nft active" : "Start onyx-labd for netem"}
          source="api:/system/capabilities"
          mode="real"
          accent={labdReady ? "emerald" : "amber"}
        />
        <MetricTile
          label="Packet Intelligence"
          value={
            capabilities
              ? liveCapReady
                ? "LIVE + PCAP"
                : offlinePcapReady
                  ? "OFFLINE PCAP"
                  : "UNAVAILABLE"
              : null
          }
          subtitle={
            liveCapReady
              ? "dumpcap + TShark ready"
              : offlinePcapReady
                ? "TShark offline import ready"
                : "Install TShark"
          }
          source="labd.cap:dumpcap"
          mode="real"
          accent={liveCapReady ? "emerald" : offlinePcapReady ? "cyan" : "amber"}
        />
        <MetricTile
          label="Experiments & Jobs"
          value={activeExperimentName ? "ACTIVE" : `${activeJobsCount} active`}
          subtitle={
            activeExperimentName
              ? activeExperimentName
              : `${diagnostics?.event_bus.stored_events ?? events.length} recorded events`
          }
          source="api:/system/diagnostics"
          mode="real"
          accent={activeJobsCount > 0 || activeExperimentName ? "cyan" : "default"}
        />
      </div>

      {/* Live Recharts telemetry panels fed by 2 s WebSocket psutil metrics */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <LiveTimeSeriesChart
          title="Host CPU Utilization"
          source={resources?.source ?? "monitor:psutil"}
          unit="%"
          mode={resources?.mode ?? "real"}
          points={cpuSeries}
          strokeColor="#22d3ee"
          yDomain={[0, 100]}
          formatValue={(v) => `${v.toFixed(1)}%`}
          disconnected={isDisconnected}
        />

        <LiveTimeSeriesChart
          title="Host Available RAM"
          source={resources?.source ?? "monitor:psutil"}
          unit="MiB"
          mode={resources?.mode ?? "real"}
          points={ramAvailableMibSeries}
          strokeColor="#34d399"
          formatValue={(v) => `${(v / 1024).toFixed(2)} GiB`}
          disconnected={isDisconnected}
        />
      </div>

      {resources && resources.admission.notes.length > 0 && (
        <Panel
          title="Dynamic Admission Advisories"
          mode="real"
          source="monitor:admission"
          className="border-amber-800/60"
        >
          <ul className="space-y-1 font-mono text-xs text-amber-300">
            {resources.admission.notes.map((note) => (
              <li key={note}>• {note}</li>
            ))}
          </ul>
        </Panel>
      )}

      {/* Filesystem Isolation & Storage Quotas + Recent Ordered Events */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Panel
          title="Filesystem Isolation & Storage Quotas"
          subtitle="ADR-010 POSIX runtime validation and capture disk reserve"
          mode="real"
          source="api:/system/capabilities + api:/system/resources"
        >
          <div className="space-y-2 text-xs">
            <div className="flex items-center justify-between gap-2 rounded border border-slate-800 bg-onyx-bg px-3 py-2">
              <span className="text-slate-300">Runtime Socket/Tor Dir</span>
              <span className="font-mono text-emerald-300">
                {capabilities
                  ? `${capabilities.runtime_fstype} (${capabilities.runtime_posix_ok ? "POSIX OK" : "UNSAFE"})`
                  : "—"}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2 rounded border border-slate-800 bg-onyx-bg px-3 py-2">
              <span className="text-slate-300">Database Storage</span>
              <span className="truncate font-mono text-slate-200">
                {capabilities ? `${capabilities.data_fstype} · ${capabilities.data_dir}` : "—"}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2 rounded border border-slate-800 bg-onyx-bg px-3 py-2">
              <span className="text-slate-300">Dynamic Capture Disk Ceiling</span>
              <span className="font-mono text-cyan-300">
                {resources
                  ? `${formatBytes(resources.admission.effective_capture_quota_bytes)} (free: ${formatBytes(resources.disks.captures.free_bytes)})`
                  : "—"}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2 rounded border border-slate-800 bg-onyx-bg px-3 py-2">
              <span className="text-slate-300">Backend Footprint</span>
              <span className="font-mono text-slate-200">
                {resources
                  ? `${formatBytes(resources.backend_rss_bytes)} RSS · ${resources.backend_open_fds} open FDs`
                  : "—"}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2 rounded border border-slate-800 bg-onyx-bg px-3 py-2">
              <span className="text-slate-300">Event Store / Avg DB Write</span>
              <span className="font-mono text-slate-200">
                {diagnostics
                  ? `${diagnostics.event_bus.stored_events} events · ${diagnostics.database.avg_write_ms} ms`
                  : "—"}
              </span>
            </div>
          </div>
        </Panel>

        <Panel
          title="Recent Ordered Events"
          subtitle="Click any event to inspect its envelope in the shared Inspector"
          mode="real"
          source="ws:/ws (events topic)"
          actions={
            <button
              type="button"
              onClick={() => setActiveSection("event-timeline")}
              className="font-mono text-xs text-cyan-300 hover:underline"
            >
              Open Timeline →
            </button>
          }
        >
          <div className="divide-y divide-slate-800/80 text-xs">
            {recentEvents.length === 0 ? (
              <p className="py-4 text-center font-mono text-slate-500">No events recorded yet.</p>
            ) : (
              recentEvents.map((ev) => (
                <button
                  key={ev.seq}
                  type="button"
                  onClick={() => selectInspection({ kind: "event", event: ev })}
                  className="flex w-full items-center justify-between gap-2 px-1 py-2 text-left transition hover:bg-onyx-surface/60"
                >
                  <div className="flex min-w-0 items-center gap-2">
                    <span className="font-mono text-slate-500">#{ev.seq}</span>
                    <span className="truncate font-mono text-slate-200">{ev.event_type}</span>
                  </div>
                  <ProvenanceBadge mode={ev.mode} />
                </button>
              ))
            )}
          </div>
        </Panel>
      </div>

      {/* Host Feature & Binary Capability Tables */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Panel
          title="Subsystem Capability Readiness"
          subtitle="Click a row to inspect readiness criteria and remedy"
          source="api:/system/capabilities"
        >
          <DataTable
            rows={featureRows}
            columns={featureColumns}
            rowKey={(f) => f.capability}
            selectedKey={
              selectedInspection?.kind === "capability"
                ? selectedInspection.feature.capability
                : null
            }
            onRowClick={(feature) => selectInspection({ kind: "capability", feature })}
            searchPlaceholder="Filter capabilities…"
            searchFilter={(f, q) =>
              f.capability.toLowerCase().includes(q) || f.reason.toLowerCase().includes(q)
            }
            emptyMessage={
              capabilities ? "No capabilities match filter." : "Loading capability report…"
            }
            defaultSortKey="capability"
          />
        </Panel>

        <Panel
          title="Detected Host Binaries"
          subtitle="Click a binary to view resolved host path and probed version"
          mode="real"
          source="api:/system/capabilities"
        >
          <DataTable
            rows={toolRows}
            columns={toolColumns}
            rowKey={(t) => t.name}
            selectedKey={selectedInspection?.kind === "tool" ? selectedInspection.tool.name : null}
            onRowClick={(tool) => selectInspection({ kind: "tool", tool })}
            searchPlaceholder="Filter host binaries…"
            searchFilter={(t, q) =>
              t.name.toLowerCase().includes(q) ||
              (t.path ?? "").toLowerCase().includes(q) ||
              (t.version ?? "").toLowerCase().includes(q)
            }
            emptyMessage={capabilities ? "No binaries match filter." : "Loading tool probes…"}
            defaultSortKey="name"
          />
        </Panel>
      </div>
    </div>
  );
}
