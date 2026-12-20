import { useEffect, useState } from "react";
import { Activity, CheckCircle2, ExternalLink, Flame, Layers, Loader2, Play, ShieldCheck, Square } from "lucide-react";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { useOperatorAuth } from "../../hooks/useOperatorAuth";
import { onyxApi } from "../../services/api";
import { useTopologyStore } from "../../stores/topologyStore";
import { emitLabMutation } from "../../stores/labMutationBus";
import { useTorStore } from "../../stores/torStore";
import { useUiStore } from "../../stores/uiStore";
import type { ProtocolApplyResponse, TunnelRole } from "../../types/api";

/**
 * Direct Protocol & Pluggable Transport Execution Manager.
 * Embedded in Network Architect, Globe Mode, and Protocol Laboratory so operators
 * can configure and apply real binaries (tor, obfs4proxy) vs experimental transports
 * directly onto the active topology and jump straight to live telemetry.
 */
export function ProtocolQuickManager() {
  const { ensureAuthorized } = useOperatorAuth();
  const activeTopologyId = useTopologyStore((s) => s.activeTopologyId);
  const loadTopology = useTopologyStore((s) => s.loadTopology);
  const transports = useTorStore((s) => s.transports);
  const tunnelLab = useTorStore((s) => s.tunnelLab);
  const loadProtocolCatalogue = useTorStore((s) => s.loadProtocolCatalogue);
  const loadTunnelLabState = useTorStore((s) => s.loadTunnelLabState);
  const runTunnelAction = useTorStore((s) => s.runTunnelAction);
  const launchTunnelAttack = useTorStore((s) => s.launchTunnelAttack);
  const navigateWithContext = useUiStore((s) => s.navigateWithContext);

  const [selectedTransport, setSelectedTransport] = useState<
    "none" | "obfs4" | "webtunnel" | "snowflake" | "meek"
  >("obfs4");
  const [selectedRole, setSelectedRole] = useState<TunnelRole>("bridge");
  const [iatMode, setIatMode] = useState<number>(1);
  const [useBridges, setUseBridges] = useState(true);
  const [paddingMode, setPaddingMode] = useState<"default" | "reduced" | "disabled">("default");
  const [powDefense, setPowDefense] = useState(true);
  const [applying, setApplying] = useState(false);
  const [result, setResult] = useState<ProtocolApplyResponse | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (transports.length === 0) {
      void loadProtocolCatalogue();
    }
    void loadTunnelLabState();
  }, [transports.length, loadProtocolCatalogue, loadTunnelLabState]);

  const activeSession = tunnelLab?.sessions.find((s) => s.transport === selectedTransport);

  const handleTunnelControl = async (action: "start" | "stop" | "probe") => {
    if (!ensureAuthorized()) return;
    setApplying(true);
    setError(null);
    setActionMsg(null);
    try {
      const res = await runTunnelAction({
        transport: selectedTransport,
        action,
        role: selectedRole,
        iat_mode: iatMode,
        padding_mode: paddingMode,
        topology_id: activeTopologyId,
      });
      setActionMsg(
        `${action.toUpperCase()} ${res.session.name}: status=${res.session.status.toUpperCase()} (${res.session.execution_mode.toUpperCase()}) · RTT ${res.session.last_rtt_ms} ms · ${res.session.last_goodput_mbps} Mbit/s`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : `Tunnel ${action} failed`);
    } finally {
      setApplying(false);
    }
  };

  const handleQuickDpiTest = async () => {
    if (!ensureAuthorized()) return;
    setApplying(true);
    setError(null);
    setActionMsg(null);
    try {
      const res = await launchTunnelAttack({
        attack_type: "active_probing_dpi",
        transport: selectedTransport,
        role: selectedRole,
        iat_mode: iatMode,
        intensity: 0.8,
        topology_id: activeTopologyId,
      });
      setActionMsg(
        `DPI Probe on ${selectedTransport}/${selectedRole}: detectability=${res.session.dpi_detectability_pct}%, loss=${res.session.last_loss_pct}% (${res.measurements_recorded} frames logged).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Quick DPI attack failed");
    } finally {
      setApplying(false);
    }
  };

  const handleApply = async () => {
    if (!activeTopologyId || !ensureAuthorized()) return;
    setApplying(true);
    setError(null);
    try {
      const res = await onyxApi.applyProtocolProfile({
        topology_id: activeTopologyId,
        transport: selectedTransport,
        use_bridges: useBridges,
        padding_mode: paddingMode,
        pow_defense_enabled: powDefense,
      });
      setResult(res);
      await loadTopology(activeTopologyId);
      emitLabMutation({
        source: "protocol_manager",
        action: "apply_protocol_profile",
        target: selectedTransport,
        topologyId: activeTopologyId,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to apply protocol profile");
    } finally {
      setApplying(false);
    }
  };

  return (
    <div
      data-testid="protocol-quick-manager"
      className="space-y-2.5 rounded-lg border border-onyx-border bg-onyx-panel/90 p-3 font-mono text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <Layers className="h-4 w-4 text-cyan-300" />
          <span className="font-semibold uppercase tracking-wider text-slate-100">
            Protocol &amp; Pluggable Transport Manager
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-1">
          {transports.map((t) => {
            const sess = tunnelLab?.sessions.find((s) => s.transport === t.id);
            return (
              <StatusBadge
                key={t.id}
                variant={
                  sess?.status === "blocked"
                    ? "failed"
                    : sess?.status === "degraded"
                      ? "warning"
                      : t.available
                        ? "available"
                        : "info"
                }
                label={`${t.id}: ${t.available ? t.binary_name ?? "live" : "lab sim"}${sess ? ` (${sess.status})` : ""}`}
              />
            );
          })}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-5">
        <label className="block">
          <span className="text-[10px] uppercase text-slate-400">Pluggable Transport</span>
          <select
            aria-label="Pluggable Transport"
            value={selectedTransport}
            onChange={(e) =>
              setSelectedTransport(
                e.target.value as "none" | "obfs4" | "webtunnel" | "snowflake" | "meek"
              )
            }
            className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-xs text-slate-100"
          >
            <option value="none">Plain Tor (live binary: tor)</option>
            <option value="obfs4">obfs4 Bridge (live binary: obfs4proxy)</option>
            <option value="webtunnel">WebTunnel TLS 1.3 (interactive Lab-CA sim)</option>
            <option value="snowflake">Snowflake WebRTC (interactive lab sim)</option>
            <option value="meek">meek CDN Fronting (interactive lab sim)</option>
          </select>
        </label>

        <label className="block">
          <span className="text-[10px] uppercase text-slate-400">Circuit Padding</span>
          <select
            aria-label="Circuit Padding"
            value={paddingMode}
            onChange={(e) =>
              setPaddingMode(e.target.value as "default" | "reduced" | "disabled")
            }
            className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-xs text-slate-100"
          >
            <option value="default">Default (Tor standard padding)</option>
            <option value="reduced">Reduced Connection Padding</option>
            <option value="disabled">Disabled</option>
          </select>
        </label>

        <label className="flex items-center gap-2 self-end rounded border border-slate-800 bg-onyx-bg px-2.5 py-1.5">
          <input
            type="checkbox"
            checked={useBridges}
            onChange={(e) => setUseBridges(e.target.checked)}
            className="rounded border-slate-600 bg-onyx-bg text-cyan-500"
          />
          <span className="text-[11px] text-slate-200">Client UseBridges</span>
        </label>

        <label className="flex items-center gap-2 self-end rounded border border-slate-800 bg-onyx-bg px-2.5 py-1.5">
          <input
            type="checkbox"
            checked={powDefense}
            onChange={(e) => setPowDefense(e.target.checked)}
            className="rounded border-slate-600 bg-onyx-bg text-cyan-500"
          />
          <span className="text-[11px] text-slate-200">Onion Equi-X PoW</span>
        </label>

        <button
          type="button"
          disabled={!activeTopologyId || applying}
          data-testid="protocol-quick-apply-btn"
          onClick={() => void handleApply()}
          className="inline-flex items-center justify-center gap-1.5 self-end rounded border border-cyan-500/80 bg-cyan-950/70 px-3 py-1.5 text-xs font-semibold text-cyan-200 hover:bg-cyan-900/70 disabled:opacity-40"
        >
          {applying ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ShieldCheck className="h-3.5 w-3.5" />}
          Apply to Topology
        </button>
      </div>

      {/* Interactive Start / Stop / Probe / Attack Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800/80 bg-onyx-bg/70 px-2.5 py-2 text-[11px]">
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-1 text-[10px] text-slate-400">
            Role:
            <select
              aria-label="Tunnel Role"
              value={selectedRole}
              onChange={(e) => setSelectedRole(e.target.value as TunnelRole)}
              className="rounded border border-slate-700 bg-slate-950 px-1.5 py-0.5 text-[10px] text-slate-200"
            >
              <option value="bridge">bridge</option>
              <option value="proxy">proxy</option>
              <option value="guard">guard</option>
              <option value="middle">middle</option>
              <option value="exit">exit</option>
              <option value="client">client</option>
            </select>
          </label>
          <label className="flex items-center gap-1 text-[10px] text-slate-400">
            IAT:
            <select
              aria-label="Quick IAT Mode"
              value={iatMode}
              onChange={(e) => setIatMode(Number(e.target.value))}
              className="rounded border border-slate-700 bg-slate-950 px-1.5 py-0.5 text-[10px] text-slate-200"
            >
              <option value={0}>iat-mode=0</option>
              <option value={1}>iat-mode=1</option>
              <option value={2}>iat-mode=2</option>
            </select>
          </label>
          {activeSession && (
            <span className="text-[10px] text-cyan-300">
              RTT {activeSession.last_rtt_ms}ms · {activeSession.last_goodput_mbps} Mbit/s · DPI {activeSession.dpi_detectability_pct}%
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-1">
          <button
            type="button"
            disabled={applying}
            onClick={() => void handleTunnelControl("start")}
            className="inline-flex items-center gap-1 rounded border border-emerald-600/70 bg-emerald-950/60 px-2 py-1 text-[10px] text-emerald-200 hover:bg-emerald-900"
          >
            <Play className="h-2.5 w-2.5" />
            Start
          </button>
          <button
            type="button"
            disabled={applying}
            onClick={() => void handleTunnelControl("probe")}
            className="inline-flex items-center gap-1 rounded border border-cyan-600/70 bg-cyan-950/60 px-2 py-1 text-[10px] text-cyan-200 hover:bg-cyan-900"
          >
            <Activity className="h-2.5 w-2.5" />
            Probe
          </button>
          <button
            type="button"
            disabled={applying}
            onClick={() => void handleTunnelControl("stop")}
            className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[10px] text-slate-300 hover:bg-slate-800"
          >
            <Square className="h-2.5 w-2.5" />
            Stop
          </button>
          <button
            type="button"
            disabled={applying}
            onClick={() => void handleQuickDpiTest()}
            className="inline-flex items-center gap-1 rounded border border-rose-600/70 bg-rose-950/60 px-2 py-1 text-[10px] text-rose-200 hover:bg-rose-900"
          >
            <Flame className="h-2.5 w-2.5" />
            DPI Attack Test
          </button>
        </div>
      </div>

      {actionMsg && (
        <div className="rounded border border-cyan-700/60 bg-cyan-950/40 px-2.5 py-1.5 text-[11px] text-cyan-200">
          {actionMsg}
        </div>
      )}

      {error && (
        <div className="rounded border border-rose-700/70 bg-rose-950/50 px-2.5 py-1.5 text-[11px] text-rose-200">
          {error}
        </div>
      )}

      {result && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-emerald-700/60 bg-emerald-950/40 px-2.5 py-1.5 text-[11px] text-emerald-200">
          <div className="flex items-center gap-1.5">
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
            <span>
              Updated {result.updated_nodes.length} node(s) (v{result.version}): {result.honesty_note}
            </span>
          </div>
          <div className="flex flex-wrap gap-1">
            <button
              type="button"
              onClick={() => navigateWithContext("tunnel-observatory")}
              className="inline-flex items-center gap-1 rounded border border-emerald-500/50 bg-emerald-950/80 px-2 py-0.5 text-[10px] hover:bg-emerald-900"
            >
              <ExternalLink className="h-2.5 w-2.5" />
              Tunnel Observatory
            </button>
            <button
              type="button"
              onClick={() => navigateWithContext("circuit-explorer")}
              className="inline-flex items-center gap-1 rounded border border-cyan-500/50 bg-cyan-950/80 px-2 py-0.5 text-[10px] text-cyan-200 hover:bg-cyan-900"
            >
              <ExternalLink className="h-2.5 w-2.5" />
              Circuit Explorer
            </button>
            <button
              type="button"
              onClick={() => navigateWithContext("protocol-laboratory")}
              className="inline-flex items-center gap-1 rounded border border-sky-500/50 bg-sky-950/80 px-2 py-0.5 text-[10px] text-sky-200 hover:bg-sky-900"
            >
              <ExternalLink className="h-2.5 w-2.5" />
              Protocol Lab
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
