import { useEffect, useMemo, useState } from "react";
import {
  Activity,
  ExternalLink,
  Flame,
  Loader2,
  ShieldCheck,
  Square,
  Zap,
} from "lucide-react";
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
import { DataTable, StatusBadge, type Column } from "../../components/ui";
import { useOperatorAuth } from "../../hooks/useOperatorAuth";
import { useGeoStore } from "../../stores/geoStore";
import { useTopologyStore } from "../../stores/topologyStore";
import { useTorStore } from "../../stores/torStore";
import { useUiStore } from "../../stores/uiStore";
import type {
  TunnelAttackKind,
  TunnelAttackRunModel,
  TunnelCountermeasureId,
  TunnelRole,
  TunnelTimelineEntry,
  TunnelTransportId,
  TunnelWireDiagnosticRow,
} from "../../types/api";
import { resolveActiveTopologyGraph, resolveNodeCountryCode } from "./countryMatch";

interface TunnelAttackSuitePanelProps {
  compact?: boolean;
  defaultTransport?: TunnelTransportId;
}

const ATTACK_OPTIONS: Array<{ id: TunnelAttackKind; label: string }> = [
  { id: "compromised_node", label: "Compromised Proxy / Bridge / Guard / Exit Node" },
  { id: "active_probing_dpi", label: "Active Probing & DPI / Censorship Blocking" },
  { id: "mitm_replay_downgrade", label: "MITM, Replay & Downgrade Attacks" },
  { id: "tunnel_disruption_dos", label: "Tunnel Disruption & DoS (Blackout / Starvation / Drop)" },
  { id: "traffic_correlation_wf", label: "Traffic Correlation & Website Fingerprinting (IAT 0/1/2)" },
];

const TRANSPORT_OPTIONS: Array<{ id: TunnelTransportId; label: string }> = [
  { id: "none", label: "Plain Tor Bridge (ORPort)" },
  { id: "obfs4", label: "obfs4 (obfs4proxy)" },
  { id: "webtunnel", label: "WebTunnel (TLS 1.3)" },
  { id: "snowflake", label: "Snowflake (WebRTC)" },
  { id: "meek", label: "meek (CDN Fronting)" },
];

const ROLE_OPTIONS: TunnelRole[] = [
  "bridge",
  "proxy",
  "guard",
  "middle",
  "exit",
  "client",
  "onion_service",
];

const COUNTERMEASURE_OPTIONS: Array<{ id: TunnelCountermeasureId; label: string }> = [
  { id: "none", label: "No Countermeasure" },
  { id: "obfs4_iat2", label: "obfs4 iat-mode=2 Perturbation" },
  { id: "webtunnel_lab_ca", label: "WebTunnel Lab-CA TLS Pinning" },
  { id: "conflux_multipath", label: "Conflux Multi-Path Split" },
  { id: "circuit_padding", label: "Adaptive Circuit Padding (WTF-PAD)" },
  { id: "equix_pow", label: "Equi-X Proof-of-Work Throttle" },
  { id: "strict_tls_pinning", label: "Strict E2E TLS / Onion Pinning" },
];

export function TunnelAttackSuitePanel({
  compact = false,
  defaultTransport = "obfs4",
}: TunnelAttackSuitePanelProps) {
  const { ensureAuthorized } = useOperatorAuth();
  const activeTopology = useTopologyStore((s) => s.activeTopology);
  const activeTopologyId = useTopologyStore((s) => s.activeTopologyId);
  const nodesMap = useTopologyStore((s) => s.nodes);
  const linksMap = useTopologyStore((s) => s.links);
  const geoNodes = useGeoStore((s) => s.nodes);
  const linkPhysics = useGeoStore((s) => s.linkPhysics);
  const countries = useGeoStore((s) => s.countries);
  const selectedNodeId = useUiStore((s) => s.selectedNodeId);
  const selectedCountryCode = useUiStore((s) => s.selectedCountryCode);
  const navigateWithContext = useUiStore((s) => s.navigateWithContext);

  const tunnelLab = useTorStore((s) => s.tunnelLab);
  const busyAction = useTorStore((s) => s.busyAction);
  const loadTunnelLabState = useTorStore((s) => s.loadTunnelLabState);
  const launchTunnelAttack = useTorStore((s) => s.launchTunnelAttack);
  const stopTunnelAttack = useTorStore((s) => s.stopTunnelAttack);

  const [attackType, setAttackType] = useState<TunnelAttackKind>("active_probing_dpi");
  const [transport, setTransport] = useState<TunnelTransportId>(defaultTransport);
  const [role, setRole] = useState<TunnelRole>("bridge");
  const [iatMode, setIatMode] = useState<number>(1);
  const [intensity, setIntensity] = useState<number>(0.75);
  const [countermeasure, setCountermeasure] = useState<TunnelCountermeasureId>("none");
  const [targetNodeId, setTargetNodeId] = useState<string>("");
  const [feedback, setFeedback] = useState<string | null>(null);

  useEffect(() => {
    void loadTunnelLabState();
  }, [loadTunnelLabState]);

  const activeGraph = useMemo(
    () => resolveActiveTopologyGraph(activeTopology, nodesMap, linksMap, geoNodes, linkPhysics),
    [activeTopology, nodesMap, linksMap, geoNodes, linkPhysics]
  );

  const effectiveTargetNodeId = targetNodeId || selectedNodeId || activeGraph.nodes[0]?.id || "";
  const effectiveNode = effectiveTargetNodeId ? activeGraph.nodesById[effectiveTargetNodeId] : undefined;
  const effectiveCountry =
    (effectiveNode ? resolveNodeCountryCode(effectiveNode, geoNodes, countries) : "") ||
    selectedCountryCode ||
    undefined;

  const handleLaunch = async () => {
    if (!ensureAuthorized()) return;
    setFeedback(null);
    try {
      const res = await launchTunnelAttack({
        attack_type: attackType,
        transport,
        role,
        intensity,
        iat_mode: iatMode,
        countermeasure,
        topology_id: activeTopologyId,
        target_node_id: effectiveNode?.id ?? null,
        target_node_name: effectiveNode?.name ?? null,
        country_code: effectiveCountry ?? null,
      });
      setFeedback(
        `Launched ${res.attack.title} against ${res.attack.transport}/${res.attack.role} (${res.measurements_recorded} telemetry frames streamed).`
      );
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Failed to launch tunnel attack");
    }
  };

  const handleMitigate = async (attackId: string, cm: TunnelCountermeasureId) => {
    if (!ensureAuthorized()) return;
    setFeedback(null);
    try {
      const res = await stopTunnelAttack(attackId, cm, activeTopologyId);
      setFeedback(
        `${cm === "none" ? "Stopped" : `Mitigated (${cm})`} ${res.attack.title} on ${res.attack.transport}.`
      );
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Failed to mitigate attack");
    }
  };

  const activeAttacks = tunnelLab?.active_attacks ?? [];
  const comparison = tunnelLab?.comparison_matrix ?? [];
  const wireDiagnostics = tunnelLab?.wire_diagnostics ?? [];
  const timeline = tunnelLab?.timeline ?? [];

  return (
    <div
      data-testid="tunnel-attack-suite-panel"
      className="space-y-3 rounded-lg border border-rose-800/60 bg-onyx-panel/95 p-3.5 font-mono text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Flame className="h-4 w-4 text-rose-400" />
          <span className="font-semibold uppercase tracking-wider text-rose-200">
            Tunnel Attack, Compromise &amp; Resilience Suite
          </span>
          <StatusBadge
            variant={activeAttacks.length > 0 ? "failed" : "ok"}
            label={
              activeAttacks.length > 0
                ? `${activeAttacks.length} ACTIVE ATTACK(S)`
                : "ALL TUNNELS NOMINAL"
            }
          />
        </div>
        <div className="flex flex-wrap gap-1">
          <button
            type="button"
            onClick={() => navigateWithContext("tunnel-observatory")}
            className="inline-flex items-center gap-1 rounded border border-cyan-700/60 bg-cyan-950/50 px-2 py-0.5 text-[10px] text-cyan-200 hover:bg-cyan-900/60"
          >
            <ExternalLink className="h-2.5 w-2.5" />
            Tunnel Observatory
          </button>
          <button
            type="button"
            onClick={() => navigateWithContext("performance-laboratory")}
            className="inline-flex items-center gap-1 rounded border border-emerald-700/60 bg-emerald-950/50 px-2 py-0.5 text-[10px] text-emerald-200 hover:bg-emerald-900/60"
          >
            <Activity className="h-2.5 w-2.5" />
            Perf Lab
          </button>
          <button
            type="button"
            onClick={() => navigateWithContext("defence-laboratory")}
            className="inline-flex items-center gap-1 rounded border border-amber-700/60 bg-amber-950/50 px-2 py-0.5 text-[10px] text-amber-200 hover:bg-amber-900/60"
          >
            <ShieldCheck className="h-2.5 w-2.5" />
            Defence Lab
          </button>
        </div>
      </div>

      {/* Interactive Launch Matrix */}
      <div className={`grid grid-cols-1 gap-2 ${compact ? "md:grid-cols-3" : "md:grid-cols-6"}`}>
        <label className={compact ? "md:col-span-2" : "md:col-span-2"}>
          <span className="text-[10px] uppercase text-slate-400">Attack Vector</span>
          <select
            aria-label="Tunnel Attack Vector"
            value={attackType}
            onChange={(e) => setAttackType(e.target.value as TunnelAttackKind)}
            className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-[11px] text-slate-100"
          >
            {ATTACK_OPTIONS.map((o) => (
              <option key={o.id} value={o.id}>
                {o.label}
              </option>
            ))}
          </select>
        </label>

        <label>
          <span className="text-[10px] uppercase text-slate-400">Transport</span>
          <select
            aria-label="Target Transport"
            value={transport}
            onChange={(e) => setTransport(e.target.value as TunnelTransportId)}
            className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-[11px] text-slate-100"
          >
            {TRANSPORT_OPTIONS.map((o) => (
              <option key={o.id} value={o.id}>
                {o.label}
              </option>
            ))}
          </select>
        </label>

        <label>
          <span className="text-[10px] uppercase text-slate-400">Proxy / Relay Role</span>
          <select
            aria-label="Target Role"
            value={role}
            onChange={(e) => setRole(e.target.value as TunnelRole)}
            className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-[11px] text-slate-100"
          >
            {ROLE_OPTIONS.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>
        </label>

        <label>
          <span className="text-[10px] uppercase text-slate-400">Target Node</span>
          <select
            aria-label="Target Node"
            value={effectiveTargetNodeId}
            onChange={(e) => setTargetNodeId(e.target.value)}
            className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-[11px] text-slate-100"
          >
            {activeGraph.nodes.length === 0 ? (
              <option value="">Active topology default</option>
            ) : (
              activeGraph.nodes.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.name} ({resolveNodeCountryCode(n, geoNodes, countries) || n.kind})
                </option>
              ))
            )}
          </select>
        </label>

        <label>
          <span className="text-[10px] uppercase text-slate-400">
            IAT Mode / Intensity ({Math.round(intensity * 100)}%)
          </span>
          <div className="mt-1 flex items-center gap-1.5">
            <select
              aria-label="IAT Mode"
              value={iatMode}
              onChange={(e) => setIatMode(Number(e.target.value))}
              className="w-20 rounded border border-onyx-border bg-onyx-bg px-1.5 py-1.5 text-[11px] text-slate-100"
            >
              <option value={0}>IAT 0</option>
              <option value={1}>IAT 1</option>
              <option value={2}>IAT 2</option>
            </select>
            <input
              type="range"
              aria-label="Attack Intensity"
              min={0.1}
              max={1}
              step={0.05}
              value={intensity}
              onChange={(e) => setIntensity(Number(e.target.value))}
              className="w-full accent-rose-500"
            />
          </div>
        </label>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-1.5 text-[11px] text-slate-300">
            <span className="text-[10px] uppercase text-slate-400">Active Countermeasure:</span>
            <select
              aria-label="Active Countermeasure"
              value={countermeasure}
              onChange={(e) => setCountermeasure(e.target.value as TunnelCountermeasureId)}
              className="rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-[11px] text-emerald-200"
            >
              {COUNTERMEASURE_OPTIONS.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </select>
          </label>
        </div>

        <button
          type="button"
          disabled={Boolean(busyAction)}
          data-testid="launch-tunnel-attack-btn"
          onClick={() => void handleLaunch()}
          className="inline-flex items-center gap-1.5 rounded border border-rose-500/80 bg-rose-950/70 px-3 py-1.5 text-xs font-semibold text-rose-200 hover:bg-rose-900/70 disabled:opacity-50"
        >
          {busyAction?.startsWith("tunnel_attack:") ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <Zap className="h-3.5 w-3.5" />
          )}
          Execute Tunnel Attack
        </button>
      </div>

      {feedback && (
        <div className="rounded border border-cyan-700/60 bg-cyan-950/40 px-2.5 py-1.5 text-[11px] text-cyan-200">
          {feedback}
        </div>
      )}

      {/* Active Attacks with 1-Click Defence Mitigation */}
      {activeAttacks.length > 0 && (
        <div className="space-y-1.5 rounded border border-rose-800/50 bg-rose-950/25 p-2.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-rose-300">
            Active Tunnel Attacks ({activeAttacks.length})
          </div>
          {activeAttacks.map((atk: TunnelAttackRunModel) => (
            <div
              key={atk.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded border border-rose-900/60 bg-slate-950/80 px-2.5 py-1.5 text-[11px]"
            >
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-1.5">
                  <StatusBadge variant="failed" label={atk.transport.toUpperCase()} />
                  <span className="font-semibold text-slate-100">{atk.title}</span>
                  <span className="text-[10px] text-slate-400">
                    role:{atk.role} · {atk.target_node_name ?? "lab-target"}
                    {atk.country_code ? ` (${atk.country_code})` : ""} ·{" "}
                    {atk.execution_mode.toUpperCase()}
                  </span>
                </div>
                <div className="mt-1 flex flex-wrap gap-2 text-[10px] text-amber-200">
                  {Object.entries(atk.metrics).map(([k, v]) => (
                    <span key={k} className="rounded bg-slate-900 px-1.5 py-0.5">
                      {k}: <strong>{String(v)}</strong>
                    </span>
                  ))}
                </div>
              </div>
              <div className="flex shrink-0 flex-wrap gap-1">
                <button
                  type="button"
                  onClick={() =>
                    void handleMitigate(
                      atk.id,
                      countermeasure === "none" ? "obfs4_iat2" : countermeasure
                    )
                  }
                  className="inline-flex items-center gap-1 rounded border border-emerald-600/70 bg-emerald-950/70 px-2 py-1 text-[10px] text-emerald-200 hover:bg-emerald-900"
                >
                  <ShieldCheck className="h-3 w-3" />
                  Mitigate
                </button>
                <button
                  type="button"
                  onClick={() => void handleMitigate(atk.id, "none")}
                  className="inline-flex items-center gap-1 rounded border border-slate-600 bg-slate-900 px-2 py-1 text-[10px] text-slate-300 hover:bg-slate-800"
                >
                  <Square className="h-2.5 w-2.5" />
                  Stop
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Full Charts & Diagnostics when not compact */}
      {!compact && comparison.length > 0 && (
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          <div className="rounded border border-onyx-border bg-onyx-bg/80 p-2.5">
            <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-300">
              Cross-Transport DPI Detectability vs WF Accuracy &amp; IAT Resilience (%)
            </div>
            <div className="h-52 w-full">
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <BarChart data={comparison}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="transport" stroke="#94a3b8" tick={{ fontSize: 10 }} />
                  <YAxis stroke="#94a3b8" tick={{ fontSize: 10 }} domain={[0, 100]} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#020617",
                      borderColor: "#334155",
                      color: "#e2e8f0",
                      fontSize: "11px",
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: "10px" }} />
                  <Bar dataKey="dpi_detectability_pct" name="DPI Detect %" fill="#f43f5e" />
                  <Bar dataKey="wf_accuracy_pct" name="WF Top-1 %" fill="#f59e0b" />
                  <Bar dataKey="iat_resilience_pct" name="IAT Resilience %" fill="#10b981" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="rounded border border-onyx-border bg-onyx-bg/80 p-2.5">
            <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-300">
              Wire-Level Signature &amp; Anomaly Diagnostics
            </div>
            <DataTable
              rows={wireDiagnostics}
              rowKey={(r) => `${r.frame_no}-${r.protocol}-${r.flags}`}
              maxHeightClassName="max-h-52"
              columns={
                [
                  {
                    key: "frame",
                    header: "#",
                    align: "right",
                    sortValue: (r) => r.frame_no,
                    render: (r) => <span className="text-slate-400">{r.frame_no}</span>,
                  },
                  {
                    key: "proto",
                    header: "Protocol",
                    sortValue: (r) => r.protocol,
                    render: (r) => <span className="text-cyan-200">{r.protocol}</span>,
                  },
                  {
                    key: "len",
                    header: "Bytes / IAT",
                    align: "right",
                    sortValue: (r) => r.frame_bytes,
                    render: (r) => (
                      <span className="text-slate-200">
                        {r.frame_bytes} B / {r.iat_ms} ms
                      </span>
                    ),
                  },
                  {
                    key: "flags",
                    header: "Wire Signature",
                    render: (r) => <span className="text-amber-200">{r.flags}</span>,
                  },
                  {
                    key: "verdict",
                    header: "Verdict",
                    sortValue: (r) => r.anomaly_score,
                    render: (r) => (
                      <StatusBadge
                        variant={
                          r.verdict === "BLOCKED/DROP"
                            ? "failed"
                            : r.verdict === "FLAGGED"
                              ? "warning"
                              : "ok"
                        }
                        label={`${r.verdict} (${r.anomaly_score})`}
                      />
                    ),
                  },
                ] as Column<TunnelWireDiagnosticRow>[]
              }
            />
          </div>
        </div>
      )}

      {!compact && timeline.length > 0 && (
        <div className="rounded border border-onyx-border bg-onyx-bg/80 p-2.5">
          <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-300">
            Live Tunnel Attack &amp; Defence Timeline ({timeline.length})
          </div>
          <DataTable
            rows={timeline}
            rowKey={(e) => e.id}
            maxHeightClassName="max-h-44"
            columns={
              [
                {
                  key: "kind",
                  header: "Event",
                  sortValue: (e) => e.kind,
                  render: (e) => (
                    <StatusBadge
                      variant={
                        e.kind === "tunnel_attack"
                          ? "failed"
                          : e.kind === "tunnel_defence"
                            ? "ok"
                            : "info"
                      }
                      label={e.kind.replace("tunnel_", "").toUpperCase()}
                    />
                  ),
                },
                {
                  key: "transport",
                  header: "Transport / Role",
                  sortValue: (e) => e.transport,
                  render: (e) => (
                    <span className="text-cyan-200">
                      {e.transport} / {e.role}
                    </span>
                  ),
                },
                {
                  key: "mode",
                  header: "Mode",
                  render: (e) => (
                    <StatusBadge
                      variant={e.execution_mode === "real" ? "available" : "warning"}
                      label={e.execution_mode.toUpperCase()}
                    />
                  ),
                },
                {
                  key: "summary",
                  header: "Telemetry Summary",
                  render: (e) => <span className="text-slate-200">{e.summary}</span>,
                },
              ] as Column<TunnelTimelineEntry>[]
            }
          />
        </div>
      )}
    </div>
  );
}
