import { useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ProvenanceBadge } from "../components/ProvenanceBadge";
import { MetricTile, Panel, StatusBadge, type StatusVariant } from "../components/ui";
import { useOperatorAuth } from "../hooks/useOperatorAuth";
import { useGeoStore } from "../stores/geoStore";
import { normalizeCountryCode } from "../features/geo-lab/countryMatch";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type { CircuitDetailResponse } from "../types/api";

function circuitStatusVariant(status: string): StatusVariant {
  switch (status.toUpperCase()) {
    case "BUILT":
      return "running";
    case "EXTENDED":
    case "LAUNCHED":
      return "bootstrapping";
    case "FAILED":
      return "failed";
    case "CLOSED":
      return "stopped";
    default:
      return "defined";
  }
}

export function CircuitExplorerPage() {
  const { ensureAuthorized } = useOperatorAuth();
  const setSelectedNodeId = useUiStore((s) => s.setSelectedNodeId);
  const storeCircuitId = useUiStore((s) => s.selectedCircuitId);
  const setStoreCircuitId = useUiStore((s) => s.setSelectedCircuitId);
  const selectedCountryCode = useUiStore((s) => s.selectedCountryCode);
  const navigateWithContext = useUiStore((s) => s.navigateWithContext);
  const geoNodes = useGeoStore((s) => s.nodes);
  const focusCamera = useGeoStore((s) => s.focusCamera);
  const [countryOnlyFilter, setCountryOnlyFilter] = useState(false);

  const activeDeployment = useTorStore((s) => s.activeDeployment);
  const circuits = useTorStore((s) => s.circuits);
  const streams = useTorStore((s) => s.streams);
  const introRelays = useTorStore((s) => s.introRelays);
  const rendRelays = useTorStore((s) => s.rendRelays);
  const inferredRendezvousJoins = useTorStore((s) => s.inferredRendezvousJoins);
  const hsDescEvents = useTorStore((s) => s.hsDescEvents);
  const busyAction = useTorStore((s) => s.busyAction);
  const error = useTorStore((s) => s.error);
  const refreshLiveTorState = useTorStore((s) => s.refreshLiveTorState);
  const createDirectedCircuit = useTorStore((s) => s.createDirectedCircuit);
  const runSocksProbe = useTorStore((s) => s.runSocksProbe);
  const clearError = useTorStore((s) => s.clearError);

  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [purposeFilter, setPurposeFilter] = useState<string>("ALL");
  const [controllerFilter, setControllerFilter] = useState<string>("ALL");
  const [pathSelFilter, setPathSelFilter] = useState<string>("ALL");
  const [relayFilter, setRelayFilter] = useState<string>("ALL");
  const [selectedCircuitId, setSelectedCircuitId] = useState<string | null>(storeCircuitId);

  useEffect(() => {
    if (storeCircuitId) setSelectedCircuitId(storeCircuitId);
  }, [storeCircuitId]);

  // Directed circuit builder state
  const [showDirectedBuilder, setShowDirectedBuilder] = useState(false);
  const [directedClientId, setDirectedClientId] = useState<string>("");
  const [directedHops, setDirectedHops] = useState<string[]>([]);
  const [feedbackMsg, setFeedbackMsg] = useState<string | null>(null);

  useEffect(() => {
    void refreshLiveTorState();
  }, [refreshLiveTorState]);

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
    () => (activeDeployment?.nodes ?? []).filter((n) => n.kind === "tor_client"),
    [activeDeployment]
  );
  const relays = useMemo(
    () =>
      (activeDeployment?.nodes ?? []).filter(
        (n) =>
          (n.kind === "guard_relay" ||
            n.kind === "middle_relay" ||
            n.kind === "exit_relay" ||
            n.kind === "directory_authority") &&
          Boolean(n.tor_fingerprint)
      ),
    [activeDeployment]
  );

  const effectiveDirectedClientId = directedClientId || clients[0]?.node_id || "";

  const uniquePurposes = useMemo(() => {
    const set = new Set<string>();
    for (const c of circuits) {
      if (c.purpose) set.add(c.purpose);
    }
    return Array.from(set).sort();
  }, [circuits]);

  const uniqueControllers = useMemo(() => {
    const map = new Map<string, string>();
    for (const c of circuits) {
      map.set(c.controller_node_id, c.controller_node_name);
    }
    return Array.from(map.entries());
  }, [circuits]);

  const filteredCircuits = useMemo(() => {
    return circuits.filter((c) => {
      if (statusFilter !== "ALL" && c.status.toUpperCase() !== statusFilter) return false;
      if (purposeFilter !== "ALL" && (c.purpose ?? "") !== purposeFilter) return false;
      if (controllerFilter !== "ALL" && c.controller_node_id !== controllerFilter) return false;
      if (pathSelFilter !== "ALL" && c.path_selection !== pathSelFilter) return false;
      if (relayFilter !== "ALL" && !(c.path ?? []).some((h) => h.node_id === relayFilter)) return false;
      if (
        countryOnlyFilter &&
        selectedCountryCode &&
        !(c.path ?? []).some(
          (h) =>
            h.node_id &&
            normalizeCountryCode(geoNodes[h.node_id]?.country_code) ===
              normalizeCountryCode(selectedCountryCode)
        )
      ) {
        return false;
      }
      return true;
    });
  }, [
    circuits,
    statusFilter,
    purposeFilter,
    controllerFilter,
    pathSelFilter,
    relayFilter,
    countryOnlyFilter,
    selectedCountryCode,
    geoNodes,
  ]);

  const selectedCircuit: CircuitDetailResponse | null = useMemo(() => {
    if (selectedCircuitId) {
      const found = circuits.find((c) => c.id === selectedCircuitId);
      if (found) return found;
    }
    return filteredCircuits[0] ?? null;
  }, [selectedCircuitId, circuits, filteredCircuits]);

  const builtCount = useMemo(
    () => circuits.filter((c) => c.status.toUpperCase() === "BUILT").length,
    [circuits]
  );
  const directedCount = useMemo(
    () => circuits.filter((c) => c.path_selection === "directed").length,
    [circuits]
  );

  const handleBuildDirected = async () => {
    if (!ensureAuthorized()) return;
    if (!effectiveDirectedClientId || directedHops.length === 0) return;
    setFeedbackMsg(null);
    clearError();
    try {
      const created = await createDirectedCircuit({
        deployment_id: activeDeployment?.id ?? null,
        controller_node_id: effectiveDirectedClientId,
        hop_node_ids: directedHops,
        purpose: "general",
      });
      setSelectedCircuitId(created.id);
      setStoreCircuitId(created.id);
      setShowDirectedBuilder(false);
      setFeedbackMsg(
        `Built directed circuit ${created.id} (Tor #${created.tor_circ_id}) — flagged path_selection=directed.`
      );
    } catch {
      // handled in store
    }
  };

  const handleProbe = async (targetKind: "exit_http" | "onion_service") => {
    if (!ensureAuthorized()) return;
    const client = clients[0];
    if (!client || !activeDeployment) return;
    setFeedbackMsg(null);
    clearError();
    try {
      const res = await runSocksProbe({
        deployment_id: activeDeployment.id,
        client_node_id: client.node_id,
        target_kind: targetKind,
        path: "/",
      });
      setFeedbackMsg(
        res.ok
          ? `${targetKind} probe succeeded (HTTP ${res.http_status}, ${res.latency_ms} ms) — circuit & stream tables refreshed.`
          : `${targetKind} probe failed: ${res.error ?? "unknown error"}`
      );
    } catch {
      // handled in store
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">Circuit Explorer</h2>
          <p className="mt-0.5 text-xs text-slate-400">
            Real Tor circuits synchronized with{" "}
            <span className="font-mono text-slate-300">GETINFO circuit-status</span> &{" "}
            <span className="font-mono text-slate-300">CIRC/STREAM</span> control events, hop
            fingerprint resolution, controller-directed paths, and v3 onion-service intro/rend
            identification.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={!activeDeployment || clients.length === 0 || busyAction !== null}
            onClick={() => void handleProbe("exit_http")}
            className="rounded border border-emerald-700/70 bg-emerald-950/60 px-2.5 py-1.5 text-xs font-medium text-emerald-200 hover:bg-emerald-900/60 disabled:opacity-40"
          >
            Probe Exit Stream
          </button>
          <button
            type="button"
            disabled={!activeDeployment || clients.length === 0 || busyAction !== null}
            onClick={() => void handleProbe("onion_service")}
            className="rounded border border-purple-700/70 bg-purple-950/60 px-2.5 py-1.5 text-xs font-medium text-purple-200 hover:bg-purple-900/60 disabled:opacity-40"
          >
            Probe .onion Stream
          </button>
          <button
            type="button"
            disabled={!activeDeployment || clients.length === 0 || relays.length === 0}
            onClick={() => setShowDirectedBuilder((v) => !v)}
            className="rounded bg-onyx-accent px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-300 disabled:opacity-40"
          >
            {showDirectedBuilder ? "Close Directed Builder" : "+ Directed Circuit"}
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

      {(error || feedbackMsg) && (
        <div
          className={`flex items-center justify-between rounded-md border px-3 py-2 text-xs ${
            error
              ? "border-rose-700/70 bg-rose-950/60 text-rose-200"
              : "border-cyan-700/60 bg-cyan-950/50 text-cyan-200"
          }`}
        >
          <span>{error ?? feedbackMsg}</span>
          <button
            type="button"
            onClick={() => {
              clearError();
              setFeedbackMsg(null);
            }}
            className="ml-3 text-[11px] underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Directed Circuit Builder */}
      {showDirectedBuilder && (
        <Panel
          title="Controller-Directed Circuit Builder (Lab-Only)"
          subtitle="Overrides Tor's default path selection via EXTENDCIRCUIT; created circuits are permanently flagged path_selection=directed."
          mode="real"
          source="POST /api/v1/tor/circuits"
        >
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <div>
              <label className="block text-[11px] font-medium text-slate-400">
                Controller Client
              </label>
              <select
                value={effectiveDirectedClientId}
                onChange={(e) => setDirectedClientId(e.target.value)}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-surface px-2.5 py-1.5 text-xs text-slate-100"
              >
                {clients.map((c) => (
                  <option key={c.node_id} value={c.node_id}>
                    {c.node_name} (SOCKS:{c.socks_port ?? "—"})
                  </option>
                ))}
              </select>
            </div>
            <div className="md:col-span-2">
              <label className="block text-[11px] font-medium text-slate-400">
                Click Relays in Exact Hop Order ({directedHops.length} selected)
              </label>
              <div className="mt-1 flex flex-wrap gap-1.5">
                {relays.map((r) => (
                  <button
                    key={r.node_id}
                    type="button"
                    onClick={() => setDirectedHops((prev) => [...prev, r.node_id])}
                    className="rounded border border-onyx-border bg-onyx-surface px-2 py-1 text-[11px] text-slate-200 hover:border-onyx-accent"
                  >
                    + {r.node_name} ({r.kind.replace("_relay", "")})
                  </button>
                ))}
              </div>
              <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
                <span className="text-slate-400">Ordered path:</span>
                {directedHops.length === 0 ? (
                  <span className="text-slate-500">None selected</span>
                ) : (
                  directedHops.map((hid, idx) => {
                    const name = relays.find((r) => r.node_id === hid)?.node_name ?? hid;
                    return (
                      <span
                        key={`${hid}-${idx}`}
                        className="inline-flex items-center gap-1 rounded border border-cyan-700/60 bg-cyan-950/60 px-2 py-0.5 font-mono text-[11px] text-cyan-200"
                      >
                        {idx + 1}. {name}
                      </span>
                    );
                  })
                )}
                {directedHops.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setDirectedHops([])}
                    className="text-[11px] text-rose-300 underline"
                  >
                    Clear
                  </button>
                )}
              </div>
            </div>
          </div>
          <div className="mt-3 flex justify-end">
            <button
              type="button"
              disabled={!effectiveDirectedClientId || directedHops.length === 0 || busyAction !== null}
              onClick={() => void handleBuildDirected()}
              className="rounded bg-onyx-accent px-3.5 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-300 disabled:opacity-40"
            >
              {busyAction === "directed-circuit" ? "Extending…" : "Extend Directed Circuit"}
            </button>
          </div>
        </Panel>
      )}

      {/* Summary Tiles */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
        <MetricTile
          label="Observed Circuits"
          value={String(circuits.length)}
          subtitle={activeDeployment ? `Dep ${activeDeployment.id.slice(0, 10)}` : "No deployment"}
          mode="real"
          source="/api/v1/tor/circuits"
        />
        <MetricTile
          label="Built Circuits"
          value={String(builtCount)}
          subtitle="Status == BUILT"
          mode="real"
          source="tor.control:CIRC"
        />
        <MetricTile
          label="Directed Paths"
          value={String(directedCount)}
          subtitle="path_selection=directed"
          mode="real"
          source="EXTENDCIRCUIT"
        />
        <MetricTile
          label="Tracked Streams"
          value={String(streams.length)}
          subtitle="tor.control:STREAM"
          mode="real"
          source="/api/v1/tor/streams"
        />
        <MetricTile
          label="Intro Relays"
          value={String(introRelays.length)}
          subtitle="From HS_SERVICE_INTRO"
          mode="real"
          source="tor.control:CIRC"
        />
        <MetricTile
          label="Rendezvous Relays"
          value={String(rendRelays.length)}
          subtitle={`${inferredRendezvousJoins.length} inferred joins`}
          mode="real"
          source="tor.control:CIRC"
        />
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-2 rounded-lg border border-onyx-border bg-onyx-panel px-3 py-2 text-xs">
        <span className="font-medium text-slate-400">Filters:</span>
        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded border border-onyx-border bg-onyx-surface px-2 py-1 text-slate-200"
        >
          <option value="ALL">Status: All</option>
          <option value="BUILT">BUILT</option>
          <option value="EXTENDED">EXTENDED</option>
          <option value="LAUNCHED">LAUNCHED</option>
          <option value="CLOSED">CLOSED</option>
          <option value="FAILED">FAILED</option>
        </select>
        <select
          aria-label="Filter by purpose"
          value={purposeFilter}
          onChange={(e) => setPurposeFilter(e.target.value)}
          className="rounded border border-onyx-border bg-onyx-surface px-2 py-1 text-slate-200"
        >
          <option value="ALL">Purpose: All</option>
          {uniquePurposes.map((p) => (
            <option key={p} value={p}>
              {p}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by controller"
          value={controllerFilter}
          onChange={(e) => setControllerFilter(e.target.value)}
          className="rounded border border-onyx-border bg-onyx-surface px-2 py-1 text-slate-200"
        >
          <option value="ALL">Controller: All</option>
          {uniqueControllers.map(([id, name]) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by path selection"
          value={pathSelFilter}
          onChange={(e) => setPathSelFilter(e.target.value)}
          className="rounded border border-onyx-border bg-onyx-surface px-2 py-1 text-slate-200"
        >
          <option value="ALL">Path Selection: All</option>
          <option value="default">Default (Tor)</option>
          <option value="directed">Directed (Override)</option>
        </select>
        <select
          aria-label="Filter by relay"
          value={relayFilter}
          onChange={(e) => setRelayFilter(e.target.value)}
          className="rounded border border-onyx-border bg-onyx-surface px-2 py-1 text-slate-200"
        >
          <option value="ALL">Relay Hop: All</option>
          {relays.map((r) => (
            <option key={r.node_id} value={r.node_id}>
              {r.node_name}
            </option>
          ))}
        </select>
        {selectedCountryCode && (
          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded border border-cyan-700/60 bg-cyan-950/40 px-2 py-1 font-mono text-[11px] text-cyan-200">
            <input
              type="checkbox"
              checked={countryOnlyFilter}
              onChange={(e) => setCountryOnlyFilter(e.target.checked)}
              className="rounded border-slate-600 bg-onyx-bg text-cyan-500"
            />
            <span>Synced Country ({selectedCountryCode})</span>
          </label>
        )}
      </div>

      {/* Circuit Build-Time Distribution Chart */}
      {filteredCircuits.some((c) => typeof c.build_time_ms === "number" && c.build_time_ms > 0) && (
        <Panel
          title="Circuit Build Time Distribution (ms)"
          subtitle="Measured end-to-end Tor circuit construction latency across built circuits."
          mode="real"
          source="/api/v1/tor/circuits"
        >
          <div className="h-44 w-full">
            <ResponsiveContainer width="100%" height="100%" minWidth={0}>
              <BarChart
                data={filteredCircuits
                  .filter((c) => typeof c.build_time_ms === "number" && c.build_time_ms > 0)
                  .slice(-24)
                  .map((c) => ({
                    id: `#${c.tor_circ_id}`,
                    buildMs: Number(c.build_time_ms),
                  }))}
                margin={{ top: 6, right: 12, left: 0, bottom: 4 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="id" stroke="#94a3b8" tick={{ fontSize: 10 }} />
                <YAxis stroke="#94a3b8" tick={{ fontSize: 10 }} unit=" ms" />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0b1120",
                    borderColor: "#334155",
                    color: "#e2e8f0",
                    fontSize: "11px",
                    fontFamily: "monospace",
                  }}
                />
                <Bar dataKey="buildMs" name="Build Time (ms)" fill="#22d3ee" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>
      )}

      {/* Main Split: Circuits Table + Detail View */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <Panel
          title={`Circuits (${filteredCircuits.length})`}
          mode="real"
          source="/api/v1/tor/circuits"
          className="xl:col-span-7"
        >
          {filteredCircuits.length === 0 ? (
            <p className="text-xs text-slate-400">
              No circuits match the current filters. Deploy a loopback Tor network in Tor
              Infrastructure to observe real circuits.
            </p>
          ) : (
            <div className="max-h-[480px] overflow-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-onyx-border text-[11px] uppercase tracking-wider text-slate-400">
                  <tr>
                    <th className="py-2 pr-2">Tor #</th>
                    <th className="py-2 pr-2">Controller</th>
                    <th className="py-2 pr-2">Status</th>
                    <th className="py-2 pr-2">Purpose / HS</th>
                    <th className="py-2 pr-2">Ordered Hops</th>
                    <th className="py-2">Build</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-onyx-border/50">
                  {filteredCircuits.map((c) => {
                    const isSel = selectedCircuit?.id === c.id;
                    return (
                      <tr
                        key={c.id}
                        onClick={() => setSelectedCircuitId(c.id)}
                        className={`cursor-pointer ${
                          isSel ? "bg-onyx-accent/15" : "hover:bg-slate-800/40"
                        }`}
                      >
                        <td className="py-2 pr-2 font-mono text-[11px] text-slate-200">
                          #{c.tor_circ_id}
                          {c.path_selection === "directed" && (
                            <div className="mt-0.5">
                              <StatusBadge variant="warning" label="DIRECTED" />
                            </div>
                          )}
                        </td>
                        <td className="py-2 pr-2 text-slate-200">{c.controller_node_name}</td>
                        <td className="py-2 pr-2">
                          <StatusBadge variant={circuitStatusVariant(c.status)} label={c.status} />
                        </td>
                        <td className="py-2 pr-2 font-mono text-[10px] text-slate-300">
                          <div>{c.purpose ?? "—"}</div>
                          {c.hs_state && <div className="text-purple-300">{c.hs_state}</div>}
                        </td>
                        <td className="py-2 pr-2">
                          <div className="flex flex-wrap items-center gap-1">
                            {(c.path ?? []).length === 0 ? (
                              <span className="text-slate-500">—</span>
                            ) : (
                              (c.path ?? []).map((hop, idx) => (
                                <span key={`${hop.fingerprint}-${idx}`} className="inline-flex items-center gap-1">
                                  {idx > 0 && <span className="text-slate-500">→</span>}
                                  <span
                                    className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${
                                      hop.unknown_relay
                                        ? "bg-amber-950/60 text-amber-300"
                                        : "bg-slate-800 text-cyan-200"
                                    }`}
                                  >
                                    {hop.node_name}
                                  </span>
                                </span>
                              ))
                            )}
                          </div>
                        </td>
                        <td className="py-2 font-mono text-[11px] text-slate-300">
                          {c.build_time_ms !== null && c.build_time_ms !== undefined
                            ? `${c.build_time_ms} ms`
                            : "—"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Panel>

        <Panel
          title="Circuit Detail Inspector"
          mode="real"
          source="/api/v1/tor/circuits/{id}"
          className="xl:col-span-5"
        >
          {!selectedCircuit ? (
            <p className="text-xs text-slate-400">Select a circuit on the left to inspect its hops, timeline, and streams.</p>
          ) : (
            <div className="space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="font-mono text-sm font-semibold text-slate-100">
                    {selectedCircuit.id} <span className="text-slate-400">(Tor #{selectedCircuit.tor_circ_id})</span>
                  </div>
                  <div className="text-[11px] text-slate-400">
                    Controller: {selectedCircuit.controller_node_name} · Purpose:{" "}
                    {selectedCircuit.purpose ?? "—"}
                    {selectedCircuit.hs_state ? ` · ${selectedCircuit.hs_state}` : ""}
                  </div>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => {
                      const firstHopId = selectedCircuit.path?.[0]?.node_id ?? null;
                      const gm = firstHopId ? geoNodes[firstHopId] : undefined;
                      if (gm) focusCamera(gm.lat, gm.lon, gm.name);
                      setStoreCircuitId(selectedCircuit.id);
                      navigateWithContext("globe-mode", {
                        circuitId: selectedCircuit.id,
                        nodeId: firstHopId,
                      });
                    }}
                    className="rounded border border-cyan-600/70 bg-cyan-950/60 px-2 py-0.5 font-mono text-[10px] text-cyan-200 hover:bg-cyan-900/70"
                  >
                    Inspect on Globe
                  </button>
                  <StatusBadge
                    variant={circuitStatusVariant(selectedCircuit.status)}
                    label={selectedCircuit.status}
                  />
                </div>
              </div>

              {selectedCircuit.path_selection === "directed" && (
                <div className="rounded border border-amber-700/60 bg-amber-950/40 px-2.5 py-1.5 text-[11px] text-amber-200">
                  <strong>Path Selection Overridden:</strong> Constructed via controller{" "}
                  <span className="font-mono">EXTENDCIRCUIT</span> (lab-only experiment control).
                </div>
              )}

              <div>
                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Ordered Hops ({(selectedCircuit.path ?? []).length})
                </div>
                <div className="mt-1.5 space-y-1.5">
                  {(selectedCircuit.path ?? []).map((hop, idx) => {
                    const geo = hop.node_id ? geoNodes[hop.node_id] : undefined;
                    return (
                    <div
                      key={`${hop.fingerprint}-${idx}`}
                      className="rounded border border-onyx-border/70 bg-onyx-surface/70 px-2.5 py-2"
                    >
                      {geo && (
                        <div className="mb-1 flex items-center justify-between font-mono text-[10px] text-cyan-300">
                          <span>
                            {geo.country_code} · {geo.country_name} ({geo.hub_city})
                          </span>
                          <span className="text-slate-400">
                            {geo.as_number} · {geo.jurisdiction_bloc}
                          </span>
                        </div>
                      )}
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-[10px] text-slate-400">Hop {idx + 1}</span>
                          {hop.node_id ? (
                            <button
                              type="button"
                              onClick={() => setSelectedNodeId(hop.node_id ?? null)}
                              className="font-semibold text-onyx-accent hover:underline"
                            >
                              {hop.node_name}
                            </button>
                          ) : (
                            <span className="font-semibold text-amber-300">unknown relay</span>
                          )}
                          {hop.configured_role && (
                            <span className="font-mono text-[10px] text-slate-400">
                              role:{hop.configured_role}
                            </span>
                          )}
                        </div>
                        <span className="font-mono text-[10px] text-slate-400">
                          {hop.fingerprint.slice(0, 14)}…
                        </span>
                      </div>
                      {(hop.flags ?? []).length > 0 && (
                        <div className="mt-1 flex flex-wrap gap-1">
                          {(hop.flags ?? []).map((f) => (
                            <span
                              key={f}
                              className="rounded bg-slate-800 px-1 py-0.5 font-mono text-[10px] text-cyan-300"
                            >
                              {f}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  );})}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 font-mono text-[11px]">
                <div className="rounded border border-onyx-border/60 bg-onyx-surface/50 px-2.5 py-1.5">
                  <div className="text-[10px] text-slate-400">Build Duration</div>
                  <div className="text-slate-100">
                    {selectedCircuit.build_time_ms !== null &&
                    selectedCircuit.build_time_ms !== undefined
                      ? `${selectedCircuit.build_time_ms} ms`
                      : "—"}
                  </div>
                </div>
                <div className="rounded border border-onyx-border/60 bg-onyx-surface/50 px-2.5 py-1.5">
                  <div className="text-[10px] text-slate-400">CIRC_BW (RX / TX)</div>
                  <div className="text-slate-100">
                    {selectedCircuit.bytes_read ?? 0} B / {selectedCircuit.bytes_written ?? 0} B
                  </div>
                </div>
              </div>

              <div>
                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Status Timeline
                </div>
                <div className="mt-1 space-y-1 font-mono text-[11px]">
                  {(selectedCircuit.status_history ?? []).map((ev, i) => (
                    <div key={`${ev.ts}-${i}`} className="flex items-center justify-between text-slate-300">
                      <span>
                        {ev.status}
                        {ev.reason ? ` (${ev.reason})` : ""}
                      </span>
                      <span className="text-slate-500">{ev.ts.slice(11, 23)}</span>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Attached Streams ({(selectedCircuit.streams ?? []).length})
                </div>
                {(selectedCircuit.streams ?? []).length === 0 ? (
                  <p className="mt-1 text-[11px] text-slate-500">No streams attached to this circuit.</p>
                ) : (
                  <div className="mt-1 space-y-1 font-mono text-[11px]">
                    {(selectedCircuit.streams ?? []).map((st) => (
                      <div
                        key={st.id}
                        className="flex items-center justify-between rounded border border-onyx-border/60 bg-onyx-surface/50 px-2 py-1"
                      >
                        <span className="truncate text-slate-200">
                          #{st.tor_stream_id} → {st.target}
                        </span>
                        <StatusBadge
                          variant={st.status === "SUCCEEDED" ? "ok" : st.status === "FAILED" ? "failed" : "info"}
                          label={st.status}
                        />
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="rounded border border-slate-700/70 bg-slate-900/70 p-2.5 text-[11px] text-slate-400">
                <div className="font-semibold text-slate-300">Unavailable from Tor Control Protocol</div>
                <ul className="mt-1 list-disc space-y-0.5 pl-4">
                  {(selectedCircuit.unavailable_fields ?? []).map((field) => (
                    <li key={field}>{field}</li>
                  ))}
                </ul>
              </div>
            </div>
          )}
        </Panel>
      </div>

      {/* Onion Services (v3) & Inferred Rendezvous Joins */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Panel
          title="v3 Onion Service Roles (Intro & Rendezvous Relays)"
          subtitle="Identified dynamically from HS_SERVICE_INTRO and HS_CLIENT_REND / HS_SERVICE_REND circuits."
          mode="real"
          source="tor.control:CIRC"
        >
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 text-xs">
            <div>
              <div className="text-[11px] font-semibold uppercase tracking-wider text-fuchsia-300">
                Introduction Points ({introRelays.length})
              </div>
              {introRelays.length === 0 ? (
                <p className="mt-1 text-slate-500">None observed yet.</p>
              ) : (
                <ul className="mt-1.5 space-y-1">
                  {introRelays.map((r) => (
                    <li key={r.node_id} className="flex items-center justify-between rounded border border-onyx-border/60 bg-onyx-surface/60 px-2 py-1">
                      <button
                        type="button"
                        onClick={() => setSelectedNodeId(r.node_id)}
                        className="font-medium text-onyx-accent hover:underline"
                      >
                        {r.node_name}
                      </button>
                      <span className="font-mono text-[10px] text-slate-400">
                        {r.fingerprint?.slice(0, 10) ?? "—"}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div>
              <div className="text-[11px] font-semibold uppercase tracking-wider text-pink-300">
                Rendezvous Points ({rendRelays.length})
              </div>
              {rendRelays.length === 0 ? (
                <p className="mt-1 text-slate-500">None observed yet (run a .onion probe).</p>
              ) : (
                <ul className="mt-1.5 space-y-1">
                  {rendRelays.map((r) => (
                    <li key={r.node_id} className="flex items-center justify-between rounded border border-onyx-border/60 bg-onyx-surface/60 px-2 py-1">
                      <button
                        type="button"
                        onClick={() => setSelectedNodeId(r.node_id)}
                        className="font-medium text-onyx-accent hover:underline"
                      >
                        {r.node_name}
                      </button>
                      <span className="font-mono text-[10px] text-slate-400">
                        {r.fingerprint?.slice(0, 10) ?? "—"}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
          {hsDescEvents.length > 0 && (
            <div className="mt-3 border-t border-onyx-border/60 pt-2">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Recent HS_DESC Descriptor Activity ({hsDescEvents.length})
              </div>
              <div className="mt-1 max-h-28 space-y-1 overflow-auto font-mono text-[10px] text-slate-300">
                {hsDescEvents.slice(-8).map((ev, i) => (
                  <div key={i}>
                    {String(ev.node_name ?? "")} · {String(ev.action ?? "")} · HSDir:{" "}
                    {String(ev.hsdir_node_name ?? "—")}
                  </div>
                ))}
              </div>
            </div>
          )}
        </Panel>

        <Panel
          title="Inferred Client ↔ Service Rendezvous Joins"
          subtitle="Joining a client's HS_CLIENT_REND circuit with the service's HS_SERVICE_REND circuit is an ONYX inference based on shared RP relay and timestamp proximity."
          mode="inferred"
          source="infrastructure.tor.circuits:infer_rendezvous_joins"
        >
          {inferredRendezvousJoins.length === 0 ? (
            <p className="text-xs text-slate-400">
              No client↔service rendezvous pairs joined yet. Probe a deployed{" "}
              <span className="font-mono">.onion</span> service to observe rendezvous pairing.
            </p>
          ) : (
            <div className="space-y-2 text-xs">
              {inferredRendezvousJoins.map((join) => (
                <div
                  key={`${join.client_circuit_id}-${join.service_circuit_id}`}
                  className="rounded border border-sky-800/60 bg-sky-950/30 p-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <ProvenanceBadge mode="inferred" />
                      <span className="font-semibold text-slate-100">
                        {join.client_node_name} ↔ {join.rendezvous_node_name} ↔{" "}
                        {join.service_node_name}
                      </span>
                    </div>
                    <span className="font-mono text-[11px] text-sky-300">
                      Δt = {join.timestamp_delta_ms} ms
                    </span>
                  </div>
                  <div className="mt-1 font-mono text-[10px] text-slate-400">
                    Client circ {join.client_circuit_id} · Service circ {join.service_circuit_id} ·
                    RP {join.rendezvous_fingerprint.slice(0, 12)}…
                  </div>
                </div>
              ))}
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}
