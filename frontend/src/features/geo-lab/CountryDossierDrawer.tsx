import { useEffect, useMemo } from "react";
import {
  Activity,
  ExternalLink,
  FlaskConical,
  Globe2,
  Link2,
  Network,
  Radio,
  Shield,
  ShieldAlert,
  Waypoints,
  X,
} from "lucide-react";
import {
  nodeMatchesCountry,
  normalizeCountryCode,
  resolveActiveTopologyGraph,
  resolveNodeCountryCode,
} from "./countryMatch";
import { defaultLinkConditions } from "../topology-editor";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { useOperatorAuth } from "../../hooks/useOperatorAuth";
import { useGeoStore } from "../../stores/geoStore";
import { useRuntimeStore } from "../../stores/runtimeStore";
import { useTopologyStore } from "../../stores/topologyStore";
import { useTorStore } from "../../stores/torStore";
import { useUiStore } from "../../stores/uiStore";
import type { BypassMethod, CensorshipMode, LinkMedium, TransportPreference } from "../../types/api";

/**
 * Country Network Dossier — opened by double-clicking any country on the Globe or Mini-Globe.
 * Shows all nodes, links, circuits, active transports, censorship/jurisdiction posture,
 * telemetry, and deep links into every ONYX module.
 */
export function CountryDossierDrawer() {
  const open = useUiStore((s) => s.countryDossierOpen);
  const countryCode = useUiStore((s) => s.selectedCountryCode);
  const openCountryDossier = useUiStore((s) => s.openCountryDossier);
  const closeCountryDossier = useUiStore((s) => s.closeCountryDossier);
  const navigateWithContext = useUiStore((s) => s.navigateWithContext);
  const { ensureAuthorized } = useOperatorAuth();

  const activeTopology = useTopologyStore((s) => s.activeTopology);
  const activeTopologyId = useTopologyStore((s) => s.activeTopologyId);
  const nodesMap = useTopologyStore((s) => s.nodes);
  const linksMap = useTopologyStore((s) => s.links);
  const loadTopology = useTopologyStore((s) => s.loadTopology);
  const updateLink = useTopologyStore((s) => s.updateLink);
  const setSelectedLinkId = useTopologyStore((s) => s.setSelectedLinkId);
  const loadGeoState = useGeoStore((s) => s.loadGeoState);
  const geoTopologyId = useGeoStore((s) => s.topologyId);
  const nodeRuntime = useRuntimeStore((s) => s.nodeRuntime);
  const linkThroughputBps = useRuntimeStore((s) => s.linkThroughputBps);
  const circuits = useTorStore((s) => s.circuits);
  const transports = useTorStore((s) => s.transports);

  const countries = useGeoStore((s) => s.countries);
  const geoNodes = useGeoStore((s) => s.nodes);
  const linkPhysics = useGeoStore((s) => s.linkPhysics);
  const censorship = useGeoStore((s) => s.censorship);
  const jurisdictionRisks = useGeoStore((s) => s.jurisdictionRisks);
  const setCountryCensorship = useGeoStore((s) => s.setCountryCensorship);
  const setCountryBypass = useGeoStore((s) => s.setCountryBypass);
  const setNodeTransport = useGeoStore((s) => s.setNodeTransport);
  const focusCamera = useGeoStore((s) => s.focusCamera);

  // Keep dossier synced with the active topology and geo state whenever opened
  useEffect(() => {
    if (!open || !activeTopologyId) return;
    if (Object.keys(nodesMap).length === 0 && (activeTopology?.nodes?.length ?? 0) === 0) {
      void loadTopology(activeTopologyId);
    }
    if (geoTopologyId !== activeTopologyId || Object.keys(geoNodes).length === 0) {
      void loadGeoState(activeTopologyId);
    }
  }, [open, activeTopologyId, activeTopology, nodesMap, geoTopologyId, geoNodes, loadTopology, loadGeoState]);

  const cc = useMemo(
    () => normalizeCountryCode(countryCode, countries),
    [countryCode, countries]
  );

  const profile = useMemo(
    () => countries.find((c) => normalizeCountryCode(c.code, countries) === cc) ?? null,
    [countries, cc]
  );

  const activeGraph = useMemo(
    () => resolveActiveTopologyGraph(activeTopology, nodesMap, linksMap, geoNodes, linkPhysics),
    [activeTopology, nodesMap, linksMap, geoNodes, linkPhysics]
  );

  // Per-country node distribution across the active topology for instant dossier jumping
  const activeCountryCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const n of activeGraph.nodes) {
      const ncc = resolveNodeCountryCode(n, geoNodes, countries);
      if (ncc) counts.set(ncc, (counts.get(ncc) ?? 0) + 1);
    }
    return Array.from(counts.entries()).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  }, [activeGraph.nodes, geoNodes, countries]);

  const countryNodes = useMemo(
    () => activeGraph.nodes.filter((n) => nodeMatchesCountry(n, cc, geoNodes, countries)),
    [activeGraph.nodes, cc, geoNodes, countries]
  );

  const countryNodeIds = useMemo(() => new Set(countryNodes.map((n) => n.id)), [countryNodes]);

  const countryLinks = useMemo(
    () =>
      activeGraph.links.filter((l) => {
        if (countryNodeIds.has(l.a) || countryNodeIds.has(l.b)) return true;
        const phys = linkPhysics[l.id];
        if (!phys) return false;
        return (
          normalizeCountryCode(phys.country_a, countries) === cc ||
          normalizeCountryCode(phys.country_b, countries) === cc
        );
      }),
    [activeGraph.links, countryNodeIds, linkPhysics, countries, cc]
  );

  const countryCircuits = useMemo(
    () =>
      circuits.filter((c) =>
        (c.path ?? []).some((hop) => hop.node_id && countryNodeIds.has(hop.node_id))
      ),
    [circuits, countryNodeIds]
  );

  const censorState = censorship[cc];
  const activeTransports = useMemo(() => {
    const used = new Set<string>();
    for (const n of countryNodes) {
      const t = n.config?.transport ?? n.config?.bridge_transport;
      if (typeof t === "string" && t) used.add(t);
      const pref = geoNodes[n.id]?.transport_preference;
      if (pref) used.add(pref);
    }
    if (censorState?.bypass_method && censorState.bypass_method !== "none") {
      used.add(censorState.bypass_method);
    }
    return Array.from(used);
  }, [countryNodes, geoNodes, censorState]);

  const avgRttMs = useMemo(() => {
    const rtts = countryLinks
      .map((l) => linkPhysics[l.id]?.rtt_ms ?? l.conditions?.delay_ms ?? 0)
      .filter((v) => v > 0);
    if (rtts.length === 0) return 0;
    return Math.round((rtts.reduce((a, b) => a + b, 0) / rtts.length) * 10) / 10;
  }, [countryLinks, linkPhysics]);

  const totalThroughputKbps = useMemo(() => {
    const bps = countryLinks.reduce((acc, l) => acc + (linkThroughputBps[l.id] ?? 0), 0);
    return Math.round((bps / 1000) * 10) / 10;
  }, [countryLinks, linkThroughputBps]);

  if (!open || !cc) return null;

  return (
    <div
      data-testid="country-network-dossier"
      className="fixed inset-y-14 right-0 z-50 flex w-full max-w-[440px] flex-col border-l border-cyan-500/50 bg-slate-950/96 text-slate-100 shadow-2xl shadow-black/80 backdrop-blur-md"
    >
      {/* Header */}
      <div className="flex items-start justify-between gap-2 border-b border-slate-800 bg-slate-900/80 px-4 py-3">
        <div>
          <div className="flex items-center gap-2">
            <span className="rounded border border-cyan-500/60 bg-cyan-950 px-2 py-0.5 font-mono text-xs font-bold text-cyan-300">
              {cc}
            </span>
            <h2 className="font-mono text-sm font-bold text-slate-100">
              {profile?.name ?? cc} Network Dossier
            </h2>
          </div>
          <p className="mt-1 font-mono text-[11px] text-slate-400">
            {profile
              ? `${profile.hub_city} · ${profile.as_number} (${profile.as_org}) · ${profile.jurisdiction_bloc}`
              : "Jurisdiction & active infrastructure telemetry"}
          </p>
        </div>
        <div className="flex items-center gap-1">
          {profile && (
            <button
              type="button"
              title="Center Globe Camera"
              onClick={() => focusCamera(profile.lat, profile.lon, profile.name)}
              className="rounded border border-slate-700 bg-slate-900 p-1.5 text-cyan-300 hover:bg-slate-800"
            >
              <Globe2 className="h-3.5 w-3.5" />
            </button>
          )}
          <button
            type="button"
            aria-label="Close country dossier"
            onClick={closeCountryDossier}
            className="rounded p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* Scrollable Body */}
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4 font-mono text-xs">
        {/* Quick Active Topology Country Switcher */}
        {activeCountryCounts.length > 0 && (
          <div className="flex flex-wrap items-center gap-1 rounded border border-slate-800 bg-slate-900/50 px-2.5 py-2">
            <span className="mr-1 text-[10px] uppercase text-slate-400">
              Active ({activeGraph.nodes.length}N / {activeGraph.links.length}L):
            </span>
            {activeCountryCounts.map(([code, count]) => (
              <button
                key={code}
                type="button"
                onClick={() => openCountryDossier(code)}
                className={`rounded border px-1.5 py-0.5 text-[10px] transition ${
                  code === cc
                    ? "border-cyan-500/80 bg-cyan-950/80 text-cyan-200"
                    : "border-slate-700 bg-slate-950/70 text-slate-300 hover:border-cyan-700"
                }`}
              >
                {code} ({count})
              </button>
            ))}
          </div>
        )}

        {/* KPI Strip */}
        <div className="grid grid-cols-4 gap-2">
          <div className="rounded border border-slate-800 bg-slate-900/70 p-2 text-center">
            <div className="text-[10px] text-slate-400">NODES</div>
            <div className="mt-0.5 text-sm font-bold text-cyan-300">{countryNodes.length}</div>
          </div>
          <div className="rounded border border-slate-800 bg-slate-900/70 p-2 text-center">
            <div className="text-[10px] text-slate-400">LINKS</div>
            <div className="mt-0.5 text-sm font-bold text-sky-300">{countryLinks.length}</div>
          </div>
          <div className="rounded border border-slate-800 bg-slate-900/70 p-2 text-center">
            <div className="text-[10px] text-slate-400">CIRCUITS</div>
            <div className="mt-0.5 text-sm font-bold text-emerald-300">{countryCircuits.length}</div>
          </div>
          <div className="rounded border border-slate-800 bg-slate-900/70 p-2 text-center">
            <div className="text-[10px] text-slate-400">AVG RTT</div>
            <div className="mt-0.5 text-sm font-bold text-amber-300">{avgRttMs} ms</div>
          </div>
        </div>

        {/* Censorship & Bypass Quick Controls */}
        <div className="space-y-2 rounded border border-slate-800 bg-slate-900/60 p-3">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-300">
              Censorship &amp; Pluggable Transport Posture
            </span>
            <StatusBadge
              variant={
                censorState?.effective_blocked
                  ? "failed"
                  : censorState?.mode && censorState.mode !== "off"
                    ? "degraded"
                    : "ok"
              }
              label={
                censorState?.effective_blocked
                  ? "BLOCKED"
                  : censorState?.mode && censorState.mode !== "off"
                    ? "BYPASSED"
                    : "OPEN"
              }
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <label className="block">
              <span className="text-[10px] text-slate-400">Firewall / DPI Mode</span>
              <select
                value={censorState?.mode ?? "off"}
                onChange={(e) => {
                  if (!ensureAuthorized()) return;
                  void setCountryCensorship(cc, e.target.value as CensorshipMode, activeTopologyId);
                }}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-[11px] text-slate-100"
              >
                <option value="off">Open Internet</option>
                <option value="dpi_tor_block">DPI Tor Block</option>
                <option value="full_blackout">Full Blackout</option>
              </select>
            </label>
            <label className="block">
              <span className="text-[10px] text-slate-400">Circumvention Bypass</span>
              <select
                value={censorState?.bypass_method ?? "none"}
                onChange={(e) => {
                  if (!ensureAuthorized()) return;
                  void setCountryBypass(cc, e.target.value as BypassMethod, activeTopologyId);
                }}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-[11px] text-slate-100"
              >
                <option value="none">None</option>
                <option value="obfs4_bridge">obfs4 Bridge</option>
                <option value="webtunnel">WebTunnel (TLS 1.3)</option>
                <option value="satellite_bridge">Satellite Bridge</option>
              </select>
            </label>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 pt-1 text-[10px] text-slate-400">
            <span>Active Transports:</span>
            {activeTransports.length > 0 ? (
              activeTransports.map((t) => (
                <span
                  key={t}
                  className="rounded border border-cyan-800/70 bg-cyan-950/50 px-1.5 py-0.5 text-cyan-200"
                >
                  {t}
                </span>
              ))
            ) : (
              <span className="text-slate-500">standard Tor / fiber</span>
            )}
            <span className="ml-auto text-slate-400">
              Installed PTs: {transports.filter((t) => t.available).map((t) => t.id).join(", ") || "tor"}
            </span>
          </div>
        </div>

        {/* Nodes in Country */}
        <div className="space-y-2 rounded border border-slate-800 bg-slate-900/60 p-3">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-300">
              Nodes in {cc} ({countryNodes.length})
            </span>
            <span className="text-[10px] text-slate-400">
              Throughput: {totalThroughputKbps} kbps
            </span>
          </div>
          {countryNodes.length === 0 ? (
            <div className="rounded border border-dashed border-slate-800 p-3 text-center text-[11px] text-slate-500">
              No nodes placed in {profile?.name ?? cc}. Right-click the country on the globe to add one.
            </div>
          ) : (
            <div className="space-y-2">
              {countryNodes.map((n) => {
                const rt = nodeRuntime[n.id];
                const gm = geoNodes[n.id];
                return (
                  <div
                    key={n.id}
                    className="rounded border border-slate-800 bg-slate-950/80 p-2 text-[11px]"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div>
                        <span className="font-semibold text-cyan-200">{n.name}</span>
                        <span className="ml-1.5 text-[10px] text-slate-400">{n.kind}</span>
                      </div>
                      <StatusBadge
                        variant={(rt?.status as "running" | "stopped" | "failed") ?? "defined"}
                        label={(rt?.status ?? "defined").toUpperCase()}
                      />
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center justify-between gap-1.5">
                      <select
                        aria-label={`Transport for ${n.name}`}
                        value={gm?.transport_preference ?? "auto"}
                        onChange={(e) => {
                          if (!ensureAuthorized()) return;
                          void setNodeTransport(
                            n.id,
                            e.target.value as TransportPreference,
                            activeTopologyId
                          );
                        }}
                        className="rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-[10px] text-slate-200"
                      >
                        <option value="auto">auto</option>
                        <option value="subsea_fiber">subsea_fiber</option>
                        <option value="leo_satellite">leo_satellite</option>
                        <option value="meo_satellite">meo_satellite</option>
                        <option value="geo_satellite">geo_satellite</option>
                      </select>
                      <div className="flex gap-1">
                        <button
                          type="button"
                          onClick={() => {
                            navigateWithContext("network-architect", { nodeId: n.id, countryCode: cc });
                            closeCountryDossier();
                          }}
                          className="rounded border border-cyan-700/60 bg-cyan-950/50 px-1.5 py-0.5 text-[10px] text-cyan-200 hover:bg-cyan-900/50"
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            navigateWithContext("packet-intelligence", { nodeId: n.id, countryCode: cc });
                            closeCountryDossier();
                          }}
                          className="rounded border border-indigo-700/60 bg-indigo-950/50 px-1.5 py-0.5 text-[10px] text-indigo-200 hover:bg-indigo-900/50"
                        >
                          Packets
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Incident Links & Physical Mediums */}
        <div className="space-y-2 rounded border border-slate-800 bg-slate-900/60 p-3">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-300">
            <Link2 className="h-3.5 w-3.5 text-cyan-400" />
            Links &amp; Submarine/Satellite Bindings ({countryLinks.length})
          </div>
          {countryLinks.length === 0 ? (
            <div className="text-[11px] text-slate-500">No links connected to nodes in {cc}.</div>
          ) : (
            <div className="max-h-52 space-y-1.5 overflow-y-auto">
              {countryLinks.map((l) => {
                const phys = linkPhysics[l.id];
                return (
                  <div
                    key={l.id}
                    className="space-y-1.5 rounded border border-slate-800 bg-slate-950/80 px-2 py-1.5 text-[10px]"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedLinkId(l.id);
                          navigateWithContext("network-architect", { linkId: l.id, countryCode: cc });
                          closeCountryDossier();
                        }}
                        className="min-w-0 text-left hover:text-cyan-200"
                      >
                        <div className="truncate font-semibold text-slate-200">
                          {activeGraph.nodesById[l.a]?.name ?? l.a} ↔ {activeGraph.nodesById[l.b]?.name ?? l.b}
                        </div>
                        <div className="text-slate-400">
                          {phys?.transport_medium ?? l.conditions?.medium ?? l.kind}
                          {phys?.cable_name ? ` · ${phys.cable_name}` : ""}
                          {phys?.satellite_name ? ` · ${phys.satellite_name}` : ""}
                        </div>
                      </button>
                      <div className="shrink-0 text-right">
                        <div className="text-cyan-300">
                          {phys?.rtt_ms ?? l.conditions?.delay_ms ?? 0} ms
                        </div>
                        <div className={phys?.failover_active ? "text-amber-300" : "text-slate-500"}>
                          loss {phys?.loss_pct ?? l.conditions?.loss_pct ?? 0}%
                        </div>
                      </div>
                    </div>
                    <div className="flex items-center justify-between gap-1.5 border-t border-slate-800/70 pt-1">
                      <select
                        aria-label={`Medium for ${l.id}`}
                        value={l.conditions?.medium ?? "auto"}
                        onChange={(e) => {
                          if (!ensureAuthorized()) return;
                          const med = e.target.value as LinkMedium;
                          void updateLink(l.id, {
                            conditions: { ...defaultLinkConditions(), ...(l.conditions ?? {}), medium: med },
                          }).then(() => {
                            if (activeTopologyId) void loadGeoState(activeTopologyId);
                          });
                        }}
                        className="rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-[10px] text-slate-200"
                      >
                        <option value="auto">auto</option>
                        <option value="subsea_fiber">subsea_fiber</option>
                        <option value="terrestrial_fiber">terrestrial_fiber</option>
                        <option value="leo_satellite">leo_satellite</option>
                        <option value="meo_satellite">meo_satellite</option>
                        <option value="geo_satellite">geo_satellite</option>
                        <option value="bridge_relay">bridge_relay</option>
                      </select>
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedLinkId(l.id);
                          navigateWithContext("performance-laboratory", { linkId: l.id, countryCode: cc });
                          closeCountryDossier();
                        }}
                        className="rounded border border-emerald-700/60 bg-emerald-950/50 px-1.5 py-0.5 text-[9px] text-emerald-200 hover:bg-emerald-900/50"
                      >
                        Shape / Probe
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Traversing Circuits & Jurisdiction Exposure */}
        <div className="space-y-2 rounded border border-slate-800 bg-slate-900/60 p-3">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-300">
            <Waypoints className="h-3.5 w-3.5 text-emerald-400" />
            Active Circuits Traversing {cc} ({countryCircuits.length})
          </div>
          {countryCircuits.length === 0 ? (
            <div className="text-[11px] text-slate-500">
              No active Tor circuits currently traverse {cc}. Deploy topology to populate live circuits.
            </div>
          ) : (
            <div className="max-h-32 space-y-1 overflow-y-auto">
              {countryCircuits.slice(0, 8).map((c) => (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => {
                    navigateWithContext("circuit-explorer", { circuitId: c.id, countryCode: cc });
                    closeCountryDossier();
                  }}
                  className="flex w-full items-center justify-between rounded border border-slate-800 bg-slate-950/80 px-2 py-1 text-left text-[10px] hover:border-cyan-600/60"
                >
                  <span className="truncate text-emerald-300">
                    {c.id} ({c.purpose ?? "GENERAL"})
                  </span>
                  <span className="text-slate-400">{(c.path ?? []).length} hops</span>
                </button>
              ))}
            </div>
          )}
          {jurisdictionRisks.length > 0 && (
            <div className="border-t border-slate-800 pt-2 text-[10px] text-amber-300">
              Jurisdiction Advisories: {jurisdictionRisks.length} active path risk finding(s)
            </div>
          )}
        </div>

        {/* Deep-Link Action Grid */}
        <div className="space-y-1.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            Deep-Link to Analysis Modules
          </div>
          <div className="grid grid-cols-2 gap-1.5">
            <button
              type="button"
              onClick={() => {
                navigateWithContext("network-architect", { countryCode: cc, nodeId: countryNodes[0]?.id ?? null });
                closeCountryDossier();
              }}
              className="inline-flex items-center gap-1.5 rounded border border-cyan-700/60 bg-cyan-950/50 px-2.5 py-1.5 text-[11px] text-cyan-200 hover:bg-cyan-900/50"
            >
              <Network className="h-3.5 w-3.5" />
              Network Architect
            </button>
            <button
              type="button"
              onClick={() => {
                navigateWithContext("experiment-builder", { countryCode: cc, experimentTab: "comparisons" });
                closeCountryDossier();
              }}
              className="inline-flex items-center gap-1.5 rounded border border-indigo-700/60 bg-indigo-950/50 px-2.5 py-1.5 text-[11px] text-indigo-200 hover:bg-indigo-900/50"
            >
              <FlaskConical className="h-3.5 w-3.5" />
              Run Comparisons
            </button>
            <button
              type="button"
              onClick={() => {
                navigateWithContext("performance-laboratory", { countryCode: cc, nodeId: countryNodes[0]?.id ?? null });
                closeCountryDossier();
              }}
              className="inline-flex items-center gap-1.5 rounded border border-emerald-700/60 bg-emerald-950/50 px-2.5 py-1.5 text-[11px] text-emerald-200 hover:bg-emerald-900/50"
            >
              <Activity className="h-3.5 w-3.5" />
              Performance Lab
            </button>
            <button
              type="button"
              onClick={() => {
                navigateWithContext("tunnel-observatory", { countryCode: cc });
                closeCountryDossier();
              }}
              className="inline-flex items-center gap-1.5 rounded border border-sky-700/60 bg-sky-950/50 px-2.5 py-1.5 text-[11px] text-sky-200 hover:bg-sky-900/50"
            >
              <Radio className="h-3.5 w-3.5" />
              Tunnel Observatory
            </button>
            <button
              type="button"
              onClick={() => {
                navigateWithContext("attack-laboratory", { countryCode: cc, nodeId: countryNodes[0]?.id ?? null });
                closeCountryDossier();
              }}
              className="inline-flex items-center gap-1.5 rounded border border-rose-700/60 bg-rose-950/50 px-2.5 py-1.5 text-[11px] text-rose-200 hover:bg-rose-900/50"
            >
              <ShieldAlert className="h-3.5 w-3.5" />
              Attack Laboratory
            </button>
            <button
              type="button"
              onClick={() => {
                navigateWithContext("defence-laboratory", { countryCode: cc, nodeId: countryNodes[0]?.id ?? null });
                closeCountryDossier();
              }}
              className="inline-flex items-center gap-1.5 rounded border border-amber-700/60 bg-amber-950/50 px-2.5 py-1.5 text-[11px] text-amber-200 hover:bg-amber-900/50"
            >
              <Shield className="h-3.5 w-3.5" />
              Defence Laboratory
            </button>
            <button
              type="button"
              onClick={() => {
                navigateWithContext("traffic-research", { countryCode: cc });
                closeCountryDossier();
              }}
              className="col-span-2 inline-flex items-center justify-center gap-1.5 rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-[11px] text-slate-200 hover:border-cyan-500/60"
            >
              <ExternalLink className="h-3.5 w-3.5" />
              Traffic Research &amp; ML Datasets (S17/S20/S28)
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
