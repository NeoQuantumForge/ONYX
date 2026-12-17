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
import { TunnelAttackSuitePanel } from "../features/geo-lab";
import { useOperatorAuth } from "../hooks/useOperatorAuth";
import { onyxApi } from "../services/api";
import { useTopologyStore } from "../stores/topologyStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type { CaptureRecordResponse, TunnelComparisonRow } from "../types/api";

function orconnVariant(status: string): StatusVariant {
  switch (status.toUpperCase()) {
    case "CONNECTED":
      return "connected";
    case "LAUNCHED":
    case "NEW":
      return "connecting";
    case "FAILED":
      return "failed";
    default:
      return "stopped";
  }
}

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KiB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MiB`;
}

export function TunnelObservatoryPage() {
  const { ensureAuthorized } = useOperatorAuth();
  const setSelectedNodeId = useUiStore((s) => s.setSelectedNodeId);
  const navigateWithContext = useUiStore((s) => s.navigateWithContext);

  const activeTopology = useTopologyStore((s) => s.activeTopology);
  const activeDeployment = useTorStore((s) => s.activeDeployment);
  const tunnels = useTorStore((s) => s.tunnels);
  const tunnelLab = useTorStore((s) => s.tunnelLab);
  const busyAction = useTorStore((s) => s.busyAction);
  const error = useTorStore((s) => s.error);
  const refreshLiveTorState = useTorStore((s) => s.refreshLiveTorState);
  const loadTunnelLabState = useTorStore((s) => s.loadTunnelLabState);
  const runTunnelAction = useTorStore((s) => s.runTunnelAction);
  const deployTopology = useTorStore((s) => s.deployTopology);
  const runSocksProbe = useTorStore((s) => s.runSocksProbe);
  const clearError = useTorStore((s) => s.clearError);

  const [probeClientId, setProbeClientId] = useState("");
  const [probeTargetKind, setProbeTargetKind] = useState<"exit_http" | "onion_service">("exit_http");
  const [captures, setCaptures] = useState<CaptureRecordResponse[]>([]);

  useEffect(() => {
    void refreshLiveTorState();
    void loadTunnelLabState();
    void onyxApi
      .listCaptures()
      .then((res) => setCaptures(res.captures ?? []))
      .catch(() => undefined);
  }, [refreshLiveTorState, loadTunnelLabState]);

  useEffect(() => {
    if (!activeDeployment || activeDeployment.status === "stopped" || activeDeployment.status === "failed") {
      return;
    }
    const timer = window.setInterval(() => {
      void refreshLiveTorState();
    }, 3000);
    return () => window.clearInterval(timer);
  }, [activeDeployment, refreshLiveTorState]);

  const clients = useMemo(
    () => (activeDeployment?.nodes ?? []).filter((n) => n.kind === "tor_client" && n.socks_port),
    [activeDeployment]
  );

  const effectiveProbeClientId = probeClientId || clients[0]?.node_id || "";

  const connectedOrconns = useMemo(
    () => (tunnels?.orconn_channels ?? []).filter((c) => c.status.toUpperCase() === "CONNECTED").length,
    [tunnels]
  );

  const handleRunProbe = async () => {
    if (!ensureAuthorized()) return;
    if (!activeDeployment || !effectiveProbeClientId) return;
    clearError();
    try {
      await runSocksProbe({
        deployment_id: activeDeployment.id,
        client_node_id: effectiveProbeClientId,
        target_kind: probeTargetKind,
        path: "/payload",
      });
    } catch {
      // handled in store
    }
  };

  const handleDeployActiveTopology = async () => {
    if (!activeTopology || !ensureAuthorized()) return;
    clearError();
    try {
      await deployTopology(activeTopology.id);
      await refreshLiveTorState();
    } catch {
      // handled in store
    }
  };

  const topologyBridges = useMemo(
    () => (activeTopology?.nodes ?? []).filter((n) => n.kind === "bridge"),
    [activeTopology]
  );
  const topologyClients = useMemo(
    () => (activeTopology?.nodes ?? []).filter((n) => n.kind === "tor_client"),
    [activeTopology]
  );

  const probeLatencyChartData = useMemo(
    () =>
      (tunnels?.recent_probes ?? [])
        .slice(-16)
        .map((p, idx) => ({
          probe: `${String(p.client_node_name ?? "client")} #${idx + 1}`,
          latencyMs: typeof p.latency_ms === "number" ? Number(p.latency_ms) : 0,
        })),
    [tunnels]
  );

  const bwChartData = useMemo(
    () =>
      (tunnels?.daemon_bandwidth ?? []).map((bw) => ({
        daemon: bw.node_name,
        rxKiB: Math.round((bw.bytes_read / 1024) * 10) / 10,
        txKiB: Math.round((bw.bytes_written / 1024) * 10) / 10,
      })),
    [tunnels]
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">Tunnel Observatory</h2>
          <p className="mt-0.5 text-xs text-slate-400">
            Transport-layer visibility into private Tor bridges, pluggable-transport channels (obfs4),
            multiplexed ORCONN TLS links, per-daemon Tor bandwidth, and live SOCKS5h probe latency.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {!activeDeployment && activeTopology && (
            <button
              type="button"
              disabled={Boolean(busyAction)}
              data-testid="tunnel-deploy-topology-btn"
              onClick={() => void handleDeployActiveTopology()}
              className="rounded border border-emerald-500/80 bg-emerald-950/60 px-3 py-1.5 text-xs font-semibold text-emerald-200 hover:bg-emerald-900/70 disabled:opacity-50"
            >
              {busyAction === "deploy" ? "Deploying…" : `Deploy '${activeTopology.name}'`}
            </button>
          )}
          <button
            type="button"
            onClick={() => navigateWithContext("packet-intelligence")}
            className="rounded border border-indigo-600/70 bg-indigo-950/50 px-2.5 py-1.5 text-xs text-indigo-200 hover:bg-indigo-900/60"
          >
            Open Packet Intelligence
          </button>
          <button
            type="button"
            onClick={() => void refreshLiveTorState()}
            className="rounded border border-onyx-border bg-onyx-surface px-2.5 py-1.5 text-xs text-slate-300 hover:border-slate-500"
          >
            Refresh
          </button>
        </div>
      </div>

      {tunnels?.honesty_notice && (
        <div className="rounded-md border border-amber-700/60 bg-amber-950/35 px-3.5 py-2.5 text-xs text-amber-200">
          <strong className="uppercase tracking-wider text-amber-300">
            Observability & Obfuscation Notice:{" "}
          </strong>
          {tunnels.honesty_notice}
        </div>
      )}

      {error && (
        <div className="flex items-center justify-between rounded-md border border-rose-700/70 bg-rose-950/60 px-3 py-2 text-xs text-rose-200">
          <span>{error}</span>
          <button type="button" onClick={clearError} className="underline">
            Dismiss
          </button>
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <MetricTile
          label="Active Bridges"
          value={String((tunnels?.bridges ?? []).length)}
          subtitle="BridgeRelay 1 daemons"
          mode="real"
          source="/api/v1/tor/tunnels"
        />
        <MetricTile
          label="Bridge-Using Clients"
          value={String((tunnels?.bridge_clients ?? []).length)}
          subtitle="UseBridges 1 clients"
          mode="real"
          source="/api/v1/tor/tunnels"
        />
        <MetricTile
          label="Connected ORCONN Channels"
          value={`${connectedOrconns} / ${(tunnels?.orconn_channels ?? []).length}`}
          subtitle="Multiplexed TLS relay links"
          mode="real"
          source="tor.control:ORCONN"
        />
        <MetricTile
          label="Recorded SOCKS Probes"
          value={String((tunnels?.recent_probes ?? []).length)}
          subtitle="Real HTTP over SOCKS5h"
          mode="real"
          source="probe:socks5h_http"
        />
      </div>

      {/* Interactive Cross-Transport Tunnel Diagnostics & Resilience Matrix */}
      {tunnelLab && tunnelLab.comparison_matrix.length > 0 && (
        <Panel
          title="Interactive Pluggable Transport Telemetry & Resilience Matrix"
          subtitle="Live session status, RTT/goodput, DPI detectability, WF Top-1 accuracy, and end-to-end correlation r across Plain Tor, obfs4, WebTunnel, Snowflake, and meek."
          mode="real"
          source="/api/v1/protocols/tunnels/state"
          actions={
            <button
              type="button"
              onClick={() => void loadTunnelLabState()}
              className="rounded border border-slate-700 bg-onyx-bg px-2 py-0.5 font-mono text-[10px] text-slate-300 hover:border-cyan-500"
            >
              Sync Tunnels
            </button>
          }
        >
          <div className="space-y-3">
            <DataTable
              rows={tunnelLab.comparison_matrix}
              rowKey={(r) => r.transport}
              maxHeightClassName="max-h-60"
              columns={
                [
                  {
                    key: "name",
                    header: "Transport",
                    sortValue: (r) => r.name,
                    render: (r) => (
                      <div className="font-mono">
                        <span className="font-semibold text-cyan-200">{r.transport}</span>
                        <span className="ml-1.5 text-[10px] text-slate-400">
                          ({r.execution_mode === "real" ? "LIVE" : "SIM"})
                        </span>
                      </div>
                    ),
                  },
                  {
                    key: "status",
                    header: "Status",
                    sortValue: (r) => r.status,
                    render: (r) => (
                      <StatusBadge
                        variant={
                          r.status === "running"
                            ? "ok"
                            : r.status === "degraded"
                              ? "warning"
                              : r.status === "blocked"
                                ? "failed"
                                : "stopped"
                        }
                        label={r.status.toUpperCase()}
                      />
                    ),
                  },
                  {
                    key: "rtt",
                    header: "RTT / Goodput",
                    align: "right",
                    sortValue: (r) => r.rtt_ms,
                    render: (r) => (
                      <span className="font-mono text-slate-200">
                        {r.rtt_ms} ms · {r.goodput_mbps} Mb/s
                      </span>
                    ),
                  },
                  {
                    key: "dpi",
                    header: "DPI / WF / Corr r",
                    align: "right",
                    sortValue: (r) => r.dpi_detectability_pct,
                    render: (r) => (
                      <span className="font-mono text-[11px] text-amber-200">
                        {r.dpi_detectability_pct}% / {r.wf_accuracy_pct}% / r={r.correlation_r}
                      </span>
                    ),
                  },
                  {
                    key: "iat",
                    header: "IAT / Defence",
                    render: (r) => (
                      <span className="font-mono text-[10px] text-emerald-300">
                        iat={r.iat_mode} ({r.iat_resilience_pct}%) · {r.countermeasure}
                      </span>
                    ),
                  },
                  {
                    key: "ctrl",
                    header: "Controls",
                    render: (r) => (
                      <div className="flex gap-1 font-mono text-[10px]">
                        <button
                          type="button"
                          onClick={() => {
                            if (!ensureAuthorized()) return;
                            void runTunnelAction({
                              transport: r.transport,
                              action: "probe",
                              topology_id: activeTopology?.id ?? null,
                            });
                          }}
                          className="rounded border border-cyan-700/70 bg-cyan-950/60 px-1.5 py-0.5 text-cyan-200 hover:bg-cyan-900"
                        >
                          Probe
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            if (!ensureAuthorized()) return;
                            void runTunnelAction({
                              transport: r.transport,
                              action: r.status === "stopped" ? "start" : "stop",
                              topology_id: activeTopology?.id ?? null,
                            });
                          }}
                          className="rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-slate-300 hover:bg-slate-800"
                        >
                          {r.status === "stopped" ? "Start" : "Stop"}
                        </button>
                      </div>
                    ),
                  },
                ] as Column<TunnelComparisonRow>[]
              }
            />

            <div className="h-52 w-full rounded border border-onyx-border bg-onyx-bg/80 p-2">
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <BarChart data={tunnelLab.comparison_matrix}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="transport" stroke="#94a3b8" tick={{ fontSize: 10 }} />
                  <YAxis yAxisId="ms" stroke="#38bdf8" tick={{ fontSize: 10 }} />
                  <YAxis yAxisId="mbps" orientation="right" stroke="#10b981" tick={{ fontSize: 10 }} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#020617",
                      borderColor: "#334155",
                      color: "#e2e8f0",
                      fontSize: "11px",
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: "10px" }} />
                  <Bar yAxisId="ms" dataKey="rtt_ms" name="RTT (ms)" fill="#38bdf8" />
                  <Bar yAxisId="ms" dataKey="jitter_ms" name="Jitter (ms)" fill="#a78bfa" />
                  <Bar yAxisId="mbps" dataKey="goodput_mbps" name="Goodput (Mbit/s)" fill="#10b981" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </Panel>
      )}

      {/* Full Tunnel Attack & Compromise Diagnostics */}
      <TunnelAttackSuitePanel />

      {/* Bridges & Bridge Clients */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Panel
          title="Deployed Bridges & Pluggable Transport Listeners"
          subtitle="Real bridge daemons and obfs4proxy PT listeners (certs redacted)."
          mode="real"
          source="/api/v1/tor/tunnels"
        >
          {!tunnels || (tunnels.bridges ?? []).length === 0 ? (
            <p className="text-xs text-slate-400">
              No bridge nodes deployed. Use the{" "}
              <span className="font-mono text-slate-200">lab-small (loopback)</span> preset (which
              includes an <span className="font-mono">obfs4</span> bridge and bridge-using client)
              to observe live pluggable-transport tunnels.
            </p>
          ) : (
            <div className="space-y-2.5 text-xs">
              {(tunnels.bridges ?? []).map((b) => (
                <div
                  key={b.node_id}
                  className="rounded border border-onyx-border bg-onyx-surface/70 p-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => setSelectedNodeId(b.node_id)}
                      className="font-semibold text-onyx-accent hover:underline"
                    >
                      {b.node_name}
                    </button>
                    <div className="flex items-center gap-1.5">
                      <StatusBadge variant="info" label={`PT: ${b.transport}`} />
                      {b.iat_mode && <StatusBadge variant="warning" label={`iat-mode=${b.iat_mode}`} />}
                      <StatusBadge variant={b.status === "running" ? "running" : "bootstrapping"} label={b.status} />
                    </div>
                  </div>
                  <div className="mt-1.5 font-mono text-[11px] text-slate-300">
                    ORPort: {b.or_port ?? "—"} · PT Port: {b.pt_port ?? "—"} · RX:{" "}
                    {formatBytes(b.bytes_read ?? 0)} · TX: {formatBytes(b.bytes_written ?? 0)}
                  </div>
                  {b.bridge_line_redacted && (
                    <pre className="mt-1.5 overflow-x-auto rounded bg-slate-950/80 p-2 font-mono text-[10px] text-slate-300">
                      {b.bridge_line_redacted}
                    </pre>
                  )}
                </div>
              ))}
            </div>
          )}
        </Panel>

        <Panel
          title="Live SOCKS5h Tunnel Comparison Probe"
          subtitle="Measure real end-to-end HTTP latency and payload transfer through plain vs obfs4 bridge clients."
          mode="real"
          source="POST /api/v1/tor/probes/socks"
        >
          <div className="flex flex-wrap items-end gap-2 text-xs">
            <div className="min-w-[160px] flex-1">
              <label className="block text-[10px] uppercase tracking-wider text-slate-400">
                Client Node
              </label>
              <select
                value={effectiveProbeClientId}
                onChange={(e) => setProbeClientId(e.target.value)}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-surface px-2 py-1.5 text-xs text-slate-100"
              >
                {clients.length === 0 && <option value="">No active Tor clients</option>}
                {clients.map((c) => (
                  <option key={c.node_id} value={c.node_id}>
                    {c.node_name} (SOCKS:{c.socks_port})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[10px] uppercase tracking-wider text-slate-400">
                Target Path
              </label>
              <select
                value={probeTargetKind}
                onChange={(e) =>
                  setProbeTargetKind(e.target.value as "exit_http" | "onion_service")
                }
                className="mt-1 rounded border border-onyx-border bg-onyx-surface px-2 py-1.5 text-xs text-slate-100"
              >
                <option value="exit_http">Exit → Lab HTTP (/payload)</option>
                <option value="onion_service">Rendezvous → .onion (/payload)</option>
              </select>
            </div>
            <button
              type="button"
              disabled={!activeDeployment || !effectiveProbeClientId || busyAction !== null}
              onClick={() => void handleRunProbe()}
              className="rounded bg-onyx-accent px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-300 disabled:opacity-40"
            >
              {busyAction?.startsWith("probe:") ? "Probing…" : "Run Tunnel Probe"}
            </button>
          </div>

          {probeLatencyChartData.length > 0 && (
            <div className="mt-3 h-40 w-full rounded border border-slate-800 bg-onyx-bg p-2">
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <BarChart data={probeLatencyChartData} margin={{ top: 4, right: 12, left: 0, bottom: 4 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="probe" stroke="#94a3b8" tick={{ fontSize: 9 }} />
                  <YAxis stroke="#94a3b8" tick={{ fontSize: 9 }} unit=" ms" />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0b1120",
                      borderColor: "#334155",
                      color: "#e2e8f0",
                      fontSize: "10px",
                      fontFamily: "monospace",
                    }}
                  />
                  <Bar dataKey="latencyMs" name="SOCKS5h Latency (ms)" fill="#22d3ee" radius={[3, 3, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}

          <div className="mt-3 max-h-52 overflow-auto">
            {!tunnels || (tunnels.recent_probes ?? []).length === 0 ? (
              <p className="text-xs text-slate-400">No tunnel probes executed in this deployment yet.</p>
            ) : (
              <table className="w-full text-left text-xs">
                <thead className="border-b border-onyx-border text-[10px] uppercase tracking-wider text-slate-400">
                  <tr>
                    <th className="py-1.5 pr-2">Client</th>
                    <th className="py-1.5 pr-2">Path</th>
                    <th className="py-1.5 pr-2">Result</th>
                    <th className="py-1.5 pr-2">Latency</th>
                    <th className="py-1.5">Bytes</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-onyx-border/40 font-mono text-[11px]">
                  {(tunnels.recent_probes ?? []).slice().reverse().map((p, idx) => (
                    <tr key={`${String(p.timestamp)}-${idx}`}>
                      <td className="py-1.5 pr-2 text-slate-200">{String(p.client_node_name ?? "")}</td>
                      <td className="py-1.5 pr-2 text-slate-300">{String(p.target_kind ?? "")}</td>
                      <td className="py-1.5 pr-2">
                        <StatusBadge
                          variant={p.ok ? "ok" : "failed"}
                          label={p.ok ? `HTTP ${String(p.http_status ?? "")}` : "FAIL"}
                        />
                      </td>
                      <td className="py-1.5 pr-2 text-cyan-200">{String(p.latency_ms ?? "—")} ms</td>
                      <td className="py-1.5 text-slate-300">{String(p.bytes_received ?? 0)} B</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </Panel>
      </div>

      {/* ORCONN TLS Channels + Daemon Bandwidth */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <Panel
          title={`Live ORCONN TLS Channels (${(tunnels?.orconn_channels ?? []).length})`}
          subtitle="Multiple circuits multiplex over one ORCONN TLS channel; packet views link at the channel level, never per-circuit."
          mode="real"
          source="tor.control:ORCONN"
          className="xl:col-span-7"
        >
          {!tunnels || (tunnels.orconn_channels ?? []).length === 0 ? (
            <p className="text-xs text-slate-400">No active ORCONN channels reported.</p>
          ) : (
            <div className="max-h-80 overflow-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-onyx-border text-[11px] uppercase tracking-wider text-slate-400">
                  <tr>
                    <th className="py-1.5 pr-2">Local Node</th>
                    <th className="py-1.5 pr-2">Peer Node / Target</th>
                    <th className="py-1.5 pr-2">Status</th>
                    <th className="py-1.5">Circuits (NCIRCS)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-onyx-border/40">
                  {(tunnels.orconn_channels ?? []).map((ch, idx) => (
                    <tr key={`${ch.node_id}-${ch.target}-${idx}`}>
                      <td className="py-1.5 pr-2 font-medium text-slate-200">{ch.node_name}</td>
                      <td className="py-1.5 pr-2 font-mono text-[11px] text-cyan-200">
                        {ch.peer_node_name ?? ch.target}
                      </td>
                      <td className="py-1.5 pr-2">
                        <StatusBadge variant={orconnVariant(ch.status)} label={ch.status} />
                      </td>
                      <td className="py-1.5 font-mono text-[11px] text-slate-300">
                        {ch.ncircs ?? "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>

        <Panel
          title="Per-Daemon Tor BW Counters"
          subtitle="Cumulative bytes read/written reported by Tor BW control events."
          mode="real"
          source="tor.control:BW"
          className="xl:col-span-5"
        >
          {!tunnels || (tunnels.daemon_bandwidth ?? []).length === 0 ? (
            <p className="text-xs text-slate-400">No active Tor daemons reporting BW events.</p>
          ) : (
            <div className="max-h-80 overflow-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-onyx-border text-[11px] uppercase tracking-wider text-slate-400">
                  <tr>
                    <th className="py-1.5 pr-2">Daemon</th>
                    <th className="py-1.5 pr-2">Total RX</th>
                    <th className="py-1.5">Total TX</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-onyx-border/40 font-mono text-[11px]">
                  {(tunnels.daemon_bandwidth ?? []).map((bw) => (
                    <tr key={bw.node_id}>
                      <td className="py-1.5 pr-2 font-sans text-slate-200">{bw.node_name}</td>
                      <td className="py-1.5 pr-2 text-emerald-300">{formatBytes(bw.bytes_read)}</td>
                      <td className="py-1.5 text-sky-300">{formatBytes(bw.bytes_written)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>

      {/* Active Topology Bridge/Client Blueprint + Live Bandwidth Chart + Packet Capture Integration */}
      {bwChartData.length > 0 && (
        <Panel
          title="Per-Daemon Tor Tunnel Bandwidth Comparison (KiB)"
          subtitle="Live cumulative RX/TX volume across active Tor daemons and bridges."
          mode="real"
          source="tor.control:BW"
        >
          <div className="h-52 w-full">
            <ResponsiveContainer width="100%" height="100%" minWidth={0}>
              <BarChart data={bwChartData} margin={{ top: 8, right: 16, left: 0, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="daemon" stroke="#94a3b8" tick={{ fontSize: 10 }} />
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

      {!activeDeployment && activeTopology && (
        <Panel
          title={`Configured Tunnel Blueprint — ${activeTopology.name}`}
          subtitle="Active topology bridges and clients ready to deploy into live Tor/obfs4 daemons."
          mode="real"
          source="network.topology"
        >
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2 font-mono text-xs">
            <div className="rounded border border-slate-800 bg-onyx-bg p-2.5">
              <div className="mb-1.5 text-[10px] font-semibold uppercase text-cyan-300">
                Bridges Defined ({topologyBridges.length})
              </div>
              {topologyBridges.length === 0 ? (
                <div className="text-slate-500">No bridge nodes in active topology.</div>
              ) : (
                <div className="space-y-1">
                  {topologyBridges.map((b) => (
                    <div key={b.id} className="flex justify-between text-[11px]">
                      <span className="text-slate-200">{b.name}</span>
                      <span className="text-cyan-300">
                        transport: {String(b.config?.transport ?? "obfs4")}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
            <div className="rounded border border-slate-800 bg-onyx-bg p-2.5">
              <div className="mb-1.5 text-[10px] font-semibold uppercase text-emerald-300">
                Tor Clients Defined ({topologyClients.length})
              </div>
              {topologyClients.length === 0 ? (
                <div className="text-slate-500">No client nodes in active topology.</div>
              ) : (
                <div className="space-y-1">
                  {topologyClients.map((c) => (
                    <div key={c.id} className="flex justify-between text-[11px]">
                      <span className="text-slate-200">{c.name}</span>
                      <span className="text-emerald-300">
                        bridges: {c.config?.use_bridges ? String(c.config?.bridge_transport ?? "obfs4") : "direct"}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </Panel>
      )}

      {/* Live Wire-Level Capture Intelligence Integration */}
      <Panel
        title="Wire-Level Handshake & Size/Timing Captures (Packet Intelligence)"
        subtitle="Phase 8 Capture Engine — live wire-level TLS/obfs4 captures indexed from Packet Intelligence."
        mode="real"
        source="capture.service:tshark"
        actions={
          <div className="flex items-center gap-2">
            <StatusBadge
              variant={tunnels?.packet_capture_available || captures.length > 0 ? "available" : "unavailable"}
              label={
                tunnels?.packet_capture_available || captures.length > 0
                  ? `${captures.length} CAPTURE(S) READY`
                  : "CAPTURE STANDBY"
              }
            />
            <button
              type="button"
              onClick={() => navigateWithContext("packet-intelligence")}
              className="rounded border border-cyan-600/70 bg-cyan-950/60 px-2 py-0.5 font-mono text-[10px] text-cyan-200 hover:bg-cyan-900"
            >
              Inspect Wire Histograms →
            </button>
          </div>
        }
      >
        <div className="space-y-3">
          <div className="flex items-start gap-2.5 text-xs text-slate-300">
            <ProvenanceBadge mode="real" />
            <p>{tunnels?.packet_capture_note ?? "Packet Intelligence captures are indexed below for wire-level TLS/obfs4 inspection."}</p>
          </div>
          {captures.length > 0 && (
            <DataTable
              rows={captures.slice(0, 15)}
              rowKey={(r) => r.id}
              onRowClick={() => navigateWithContext("packet-intelligence")}
              maxHeightClass="max-h-52"
              columns={
                [
                  {
                    key: "node_name",
                    header: "Vantage / Node",
                    sortValue: (r) => r.node_name ?? r.vantage,
                    render: (r) => (
                      <span className="font-mono text-cyan-200">
                        {r.node_name ?? r.id} ({r.vantage})
                      </span>
                    ),
                  },
                  {
                    key: "packets",
                    header: "Packets",
                    align: "right",
                    sortValue: (r) => r.packets,
                    render: (r) => <span className="font-mono">{r.packets.toLocaleString()}</span>,
                  },
                  {
                    key: "wire_bytes",
                    header: "Wire Bytes",
                    align: "right",
                    sortValue: (r) => r.wire_bytes,
                    render: (r) => <span className="font-mono">{formatBytes(r.wire_bytes)}</span>,
                  },
                  {
                    key: "status",
                    header: "Status",
                    sortValue: (r) => r.status,
                    render: (r) => <StatusBadge variant="ok" label={r.status.toUpperCase()} />,
                  },
                ] as Column<CaptureRecordResponse>[]
              }
            />
          )}
        </div>
      </Panel>
    </div>
  );
}
