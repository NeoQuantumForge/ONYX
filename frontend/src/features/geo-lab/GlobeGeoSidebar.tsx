import { useState } from "react";
import {
  Cable,
  Cpu,
  Globe2,
  Radio,
  ShieldAlert,
  ShieldOff,
  Split,
  Zap,
} from "lucide-react";
import { ProvenanceBadge } from "../../components/ProvenanceBadge";
import { useGeoStore } from "../../stores/geoStore";
import { OnionPowTelemetryCharts } from "./OnionPowTelemetryCharts";
import type {
  BypassMethod,
  CensorshipMode,
  ConfluxStateModel,
  CountryCensorshipModel,
  GeoCountryItem,
  GeoLinkPhysicsModel,
  GeoNodeMetaModel,
  JurisdictionRiskModel,
  OrbitalShell,
  RpkiCounterRaptorStateModel,
  SatelliteModel,
  SatelliteShellSummary,
  SubmarineCableModel,
  TransportPreference,
} from "../../types/api";

export type GlobeSidebarTab = "nodes" | "cables" | "satellites" | "censorship" | "risk";

export interface GlobeGeoSidebarProps {
  activeTab: GlobeSidebarTab;
  onTabChange: (tab: GlobeSidebarTab) => void;
  nodesSlot: React.ReactNode;
  countries: GeoCountryItem[];
  cables: SubmarineCableModel[];
  satellites: SatelliteModel[];
  satelliteShells: Record<OrbitalShell, SatelliteShellSummary>;
  censorship: Record<string, CountryCensorshipModel>;
  geoNodes: Record<string, GeoNodeMetaModel>;
  linkPhysics: Record<string, GeoLinkPhysicsModel>;
  jurisdictionRisks: JurisdictionRiskModel[];
  conflux: ConfluxStateModel;
  rpkiDefense?: RpkiCounterRaptorStateModel;
  mutating: boolean;
  onToggleCable: (cableId: string, nextStatus: "operational" | "severed") => void;
  onFocusCoords: (lat: number, lon: number) => void;
  onToggleSatellite: (satId: string, nextStatus: "operational" | "offline") => void;
  onToggleShell: (shell: OrbitalShell) => void;
  onSetCensorship: (countryCode: string, mode: CensorshipMode) => void;
  onSetBypass: (countryCode: string, method: BypassMethod) => void;
  onEnableConflux: () => void;
  onDisableConflux: () => void;
  onApplyPhysics: () => void;
  onSelectNode: (nodeId: string) => void;
}

const CENSORSHIP_MODES: { value: CensorshipMode; label: string }[] = [
  { value: "off", label: "OFF (Unrestricted)" },
  { value: "tls_directory_block", label: "TLS / Directory Block" },
  { value: "active_probing_obfs4_block", label: "Active Probing + obfs4 Block" },
  { value: "full_blackout", label: "Full National Blackout" },
];

export function GlobeGeoSidebar({
  activeTab,
  onTabChange,
  nodesSlot,
  countries,
  cables,
  satellites,
  satelliteShells,
  censorship,
  geoNodes,
  linkPhysics,
  jurisdictionRisks,
  conflux,
  rpkiDefense,
  mutating,
  onToggleCable,
  onFocusCoords,
  onToggleSatellite,
  onToggleShell,
  onSetCensorship,
  onSetBypass,
  onEnableConflux,
  onDisableConflux,
  onApplyPhysics,
  onSelectNode,
}: GlobeGeoSidebarProps) {
  const topologyCountries = Array.from(
    new Set(Object.values(geoNodes).map((n) => n.country_code))
  );
  const [selectedCensorCountry, setSelectedCensorCountry] = useState<string>(
    topologyCountries[0] ?? "PK"
  );
  const effectiveCensorCountry =
    selectedCensorCountry || topologyCountries[0] || countries[0]?.code || "PK";
  const currentCensor = censorship[effectiveCensorCountry];
  const onionPow = useGeoStore((s) => s.onionPow);

  const criticalRiskCount = jurisdictionRisks.filter(
    (r) => r.risk_level === "critical" || r.risk_level === "high"
  ).length;
  const severedCount = cables.filter((c) => c.status === "severed").length;
  const activeCensorCount = Object.values(censorship).filter((c) => c.mode !== "off").length;

  const tabs: { id: GlobeSidebarTab; label: string; badge?: string }[] = [
    { id: "nodes", label: "Nodes" },
    { id: "cables", label: "Cables", badge: severedCount > 0 ? `${severedCount}!` : undefined },
    { id: "satellites", label: "Sats" },
    { id: "censorship", label: "DPI", badge: activeCensorCount > 0 ? `${activeCensorCount}` : undefined },
    { id: "risk", label: "Conflux/AS", badge: criticalRiskCount > 0 ? `${criticalRiskCount}` : undefined },
  ];

  return (
    <aside
      aria-label="Globe Node Inspector"
      className="flex min-h-0 flex-col gap-2.5 overflow-hidden rounded-lg border border-onyx-border bg-onyx-panel p-2.5 font-mono"
    >
      {/* Compact Tab Bar */}
      <div className="grid grid-cols-5 gap-1 border-b border-onyx-border pb-2">
        {tabs.map((t) => {
          const active = activeTab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              data-testid={`globe-tab-${t.id}`}
              onClick={() => onTabChange(t.id)}
              className={`rounded border px-1 py-1 text-center text-[10px] font-semibold transition ${
                active
                  ? "border-cyan-400 bg-cyan-950/75 text-cyan-100"
                  : "border-slate-800 bg-onyx-bg text-slate-400 hover:border-slate-600 hover:text-slate-200"
              }`}
            >
              <span>{t.label}</span>
              {t.badge && (
                <span className="ml-0.5 rounded bg-rose-900/90 px-1 text-[8px] text-rose-100">
                  {t.badge}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Tab Content */}
      <div className="flex min-h-0 flex-1 flex-col gap-2.5 overflow-y-auto pr-0.5 text-xs">
        {activeTab === "nodes" && nodesSlot}

        {activeTab === "cables" && (
          <div className="space-y-2" data-testid="globe-cables-panel">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-cyan-300">
                <Cable className="h-3.5 w-3.5" />
                Submarine Cables ({cables.length})
              </div>
              <button
                type="button"
                disabled={mutating}
                onClick={onApplyPhysics}
                className="inline-flex items-center gap-1 rounded border border-cyan-700/70 bg-cyan-950/40 px-1.5 py-0.5 text-[9px] text-cyan-200 hover:bg-cyan-900/60 disabled:opacity-50"
              >
                <Zap className="h-2.5 w-2.5" />
                Apply Fiber RTT
              </button>
            </div>
            <p className="text-[10px] text-slate-400">
              Click any cable ON / OFF mid-simulation to inject 100% loss via labd and trigger
              real-time failover to alternate cables or orbiting satellites.
            </p>
            <div className="space-y-1.5">
              {cables.map((cable) => {
                const isOp = cable.status === "operational";
                const linksOnCable = Object.values(linkPhysics).filter(
                  (lp) => lp.cable_id === cable.id
                ).length;
                return (
                  <div
                    key={cable.id}
                    data-testid={`cable-row-${cable.id}`}
                    className={`rounded border p-2 ${
                      isOp
                        ? "border-slate-800 bg-onyx-bg/80"
                        : "border-rose-500/80 bg-rose-950/40"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => onFocusCoords(cable.midpoint.lat, cable.midpoint.lon)}
                        className="truncate text-left text-[11px] font-semibold text-slate-100 hover:text-cyan-300"
                      >
                        {cable.name}
                      </button>
                      <button
                        type="button"
                        disabled={mutating}
                        data-testid={`cable-toggle-${cable.id}`}
                        onClick={() => onToggleCable(cable.id, isOp ? "severed" : "operational")}
                        className={`rounded border px-2 py-0.5 text-[9px] font-bold uppercase disabled:opacity-50 ${
                          isOp
                            ? "border-emerald-500/70 bg-emerald-950/70 text-emerald-200 hover:border-rose-400 hover:bg-rose-950/70 hover:text-rose-200"
                            : "border-rose-500 bg-rose-950 text-rose-200 hover:border-emerald-400 hover:bg-emerald-950 hover:text-emerald-200"
                        }`}
                      >
                        {isOp ? "ON · Sever" : "SEVERED · Restore"}
                      </button>
                    </div>
                    <div className="mt-1 flex flex-wrap items-center justify-between gap-1 text-[9px] text-slate-400">
                      <span>
                        {cable.corridor} · {cable.length_km.toLocaleString()} km ·{" "}
                        {cable.base_rtt_ms} ms
                      </span>
                      {linksOnCable > 0 && (
                        <span className="text-cyan-300">{linksOnCable} active link(s)</span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {activeTab === "satellites" && (
          <div className="space-y-2.5" data-testid="globe-satellites-panel">
            <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-indigo-300">
              <Radio className="h-3.5 w-3.5" />
              Orbital Shells (LEO / MEO / GEO)
            </div>
            <div className="grid grid-cols-3 gap-1.5">
              {(["LEO", "MEO", "GEO"] as OrbitalShell[]).map((shell) => {
                const info = satelliteShells[shell];
                const isOn = info?.status === "operational";
                return (
                  <button
                    key={shell}
                    type="button"
                    disabled={mutating}
                    data-testid={`sidebar-shell-toggle-${shell}`}
                    onClick={() => onToggleShell(shell)}
                    className={`rounded border p-1.5 text-center disabled:opacity-50 ${
                      isOn
                        ? "border-emerald-500/70 bg-emerald-950/50 text-emerald-200"
                        : "border-rose-600/70 bg-rose-950/60 text-rose-200"
                    }`}
                  >
                    <div className="text-[11px] font-bold">{shell}</div>
                    <div className="text-[9px]">
                      {info?.operational ?? 0}/{info?.total ?? 0} {isOn ? "ON" : "OFF"}
                    </div>
                  </button>
                );
              })}
            </div>
            <div className="space-y-1.5">
              {satellites.map((sat) => {
                const isOp = sat.status === "operational";
                return (
                  <div
                    key={sat.id}
                    data-testid={`sat-row-${sat.id}`}
                    className={`rounded border p-2 ${
                      isOp
                        ? "border-slate-800 bg-onyx-bg/80"
                        : "border-rose-700/60 bg-rose-950/30"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => onFocusCoords(sat.base_lat_deg, sat.base_lon_deg)}
                        className="truncate text-left text-[11px] font-semibold text-slate-100 hover:text-cyan-300"
                      >
                        {sat.name}
                      </button>
                      <button
                        type="button"
                        disabled={mutating}
                        data-testid={`sat-toggle-${sat.id}`}
                        onClick={() => onToggleSatellite(sat.id, isOp ? "offline" : "operational")}
                        className={`rounded border px-2 py-0.5 text-[9px] font-bold uppercase disabled:opacity-50 ${
                          isOp
                            ? "border-emerald-500/70 bg-emerald-950/60 text-emerald-200"
                            : "border-rose-500 bg-rose-950 text-rose-200"
                        }`}
                      >
                        {isOp ? "ON" : "OFF"}
                      </button>
                    </div>
                    <div className="mt-0.5 text-[9px] text-slate-400">
                      {sat.shell} · {sat.altitude_km.toLocaleString()} km · RTT {sat.rtt_ms} ms (±
                      {sat.handover_jitter_ms} ms)
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {activeTab === "censorship" && (
          <div className="space-y-2.5" data-testid="globe-censorship-panel">
            <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-rose-300">
              <ShieldOff className="h-3.5 w-3.5" />
              National Firewall / DPI & Bypass Lab
            </div>
            <label className="block">
              <span className="text-[10px] text-slate-400">Target Country</span>
              <select
                aria-label="Censorship Target Country"
                data-testid="censorship-country-select"
                value={effectiveCensorCountry}
                onChange={(e) => setSelectedCensorCountry(e.target.value)}
                className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-xs text-slate-100"
              >
                {countries.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.code} · {c.name}
                    {topologyCountries.includes(c.code) ? " (in topology)" : ""}
                  </option>
                ))}
              </select>
            </label>

            <div className="space-y-1">
              <span className="text-[10px] text-slate-400">National Firewall / DPI Level</span>
              {CENSORSHIP_MODES.map((m) => {
                const active = (currentCensor?.mode ?? "off") === m.value;
                return (
                  <button
                    key={m.value}
                    type="button"
                    disabled={mutating}
                    data-testid={`censorship-mode-${m.value}`}
                    onClick={() => onSetCensorship(effectiveCensorCountry, m.value)}
                    className={`flex w-full items-center justify-between rounded border px-2 py-1.5 text-left text-[10px] disabled:opacity-50 ${
                      active
                        ? m.value === "off"
                          ? "border-emerald-500 bg-emerald-950/60 text-emerald-200"
                          : "border-rose-500 bg-rose-950/70 text-rose-100"
                        : "border-slate-800 bg-onyx-bg text-slate-300 hover:border-slate-600"
                    }`}
                  >
                    <span>{m.label}</span>
                    {active && <span className="text-[9px] font-bold uppercase">ACTIVE</span>}
                  </button>
                );
              })}
            </div>

            <div className="space-y-1.5 border-t border-onyx-border pt-2">
              <div className="text-[10px] font-semibold uppercase text-emerald-300">
                Circumvention / Firewall Bypass
              </div>
              <button
                type="button"
                disabled={mutating}
                data-testid="bypass-webtunnel-btn"
                onClick={() => onSetBypass(effectiveCensorCountry, "webtunnel")}
                className={`w-full rounded border px-2.5 py-1.5 text-left text-[10px] font-semibold disabled:opacity-50 ${
                  currentCensor?.bypass_method === "webtunnel"
                    ? "border-emerald-400 bg-emerald-950/80 text-emerald-100"
                    : "border-emerald-700/60 bg-emerald-950/30 text-emerald-200 hover:bg-emerald-900/50"
                }`}
              >
                Bypass via WebTunnel (TLS 1.3 HTTPS Fronting)
              </button>
              <button
                type="button"
                disabled={mutating}
                data-testid="bypass-satellite-btn"
                onClick={() => onSetBypass(effectiveCensorCountry, "satellite_bridge")}
                className={`w-full rounded border px-2.5 py-1.5 text-left text-[10px] font-semibold disabled:opacity-50 ${
                  currentCensor?.bypass_method === "satellite_bridge"
                    ? "border-sky-400 bg-sky-950/80 text-sky-100"
                    : "border-sky-700/60 bg-sky-950/30 text-sky-200 hover:bg-sky-900/50"
                }`}
              >
                Route via Active Satellite Bridge (Orbital Uplink)
              </button>
              {currentCensor && currentCensor.bypass_method !== "none" && (
                <button
                  type="button"
                  disabled={mutating}
                  onClick={() => onSetBypass(effectiveCensorCountry, "none")}
                  className="w-full rounded border border-slate-700 bg-onyx-bg px-2 py-1 text-[10px] text-slate-300 hover:border-rose-500"
                >
                  Disable Bypass
                </button>
              )}
              {currentCensor?.webtunnel_bridge_url && (
                <div className="rounded border border-emerald-700/60 bg-emerald-950/40 p-2 text-[9px] text-emerald-200">
                  <div className="font-semibold">Lab-CA WebTunnel Active</div>
                  <div className="truncate">{currentCensor.webtunnel_bridge_url}</div>
                </div>
              )}
            </div>

            {activeCensorCount > 0 && (
              <div className="space-y-1 border-t border-onyx-border pt-2">
                <div className="text-[10px] uppercase text-slate-400">Active National Firewalls</div>
                {Object.values(censorship)
                  .filter((c) => c.mode !== "off")
                  .map((c) => (
                    <div
                      key={c.country_code}
                      className="flex items-center justify-between rounded border border-rose-800/70 bg-rose-950/30 px-2 py-1 text-[10px]"
                    >
                      <span>
                        {c.country_code} · {c.mode.replaceAll("_", " ")}
                      </span>
                      <span
                        className={
                          c.effective_blocked ? "font-bold text-rose-300" : "font-bold text-emerald-300"
                        }
                      >
                        {c.effective_blocked ? "BLOCKED" : `BYPASSED (${c.bypass_method})`}
                      </span>
                    </div>
                  ))}
              </div>
            )}
          </div>
        )}

        {activeTab === "risk" && (
          <div className="space-y-3" data-testid="globe-conflux-risk-panel">
            {/* Conflux Proposal 329 Control */}
            <div className="space-y-1.5 rounded border border-fuchsia-600/50 bg-fuchsia-950/20 p-2">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase text-fuchsia-300">
                  <Split className="h-3.5 w-3.5" />
                  Conflux Multipath (Prop. 329)
                </span>
                {conflux.enabled && conflux.mode && <ProvenanceBadge mode={conflux.mode} />}
              </div>
              <p className="text-[10px] text-slate-400">
                Splits traffic across two disjoint Guard→Middle legs converging on a shared Exit.
              </p>
              {conflux.enabled ? (
                <div className="space-y-1.5">
                  <div className="grid grid-cols-2 gap-1 text-[10px]">
                    <div className="rounded border border-cyan-800/70 bg-slate-950/70 p-1.5">
                      <div className="text-cyan-300">Leg A</div>
                      <div>
                        {conflux.leg_a_rtt_ms} ms · {conflux.leg_a_throughput_mbps} Mbps
                      </div>
                    </div>
                    <div className="rounded border border-fuchsia-800/70 bg-slate-950/70 p-1.5">
                      <div className="text-fuchsia-300">Leg B</div>
                      <div>
                        {conflux.leg_b_rtt_ms} ms · {conflux.leg_b_throughput_mbps} Mbps
                      </div>
                    </div>
                  </div>
                  <div className="rounded border border-emerald-700/60 bg-emerald-950/40 px-2 py-1 text-[10px] text-emerald-200">
                    Combined: <strong>{conflux.combined_throughput_mbps} Mbps</strong> (+
                    {conflux.gain_pct}% gain)
                  </div>
                  <button
                    type="button"
                    disabled={mutating}
                    data-testid="conflux-disable-btn"
                    onClick={onDisableConflux}
                    className="w-full rounded border border-slate-700 bg-onyx-bg px-2 py-1 text-[10px] text-slate-200 hover:border-rose-500"
                  >
                    Disable Conflux Multipath
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  disabled={mutating}
                  data-testid="conflux-enable-btn"
                  onClick={onEnableConflux}
                  className="w-full rounded border border-fuchsia-500/80 bg-fuchsia-950/70 px-2 py-1.5 text-[10px] font-semibold text-fuchsia-100 hover:bg-fuchsia-900/70 disabled:opacity-50"
                >
                  Enable Conflux Dual-Leg Multipath
                </button>
              )}
            </div>

            {/* Counter-RAPTOR Guard Resilience & RPKI ROA Summary */}
            {rpkiDefense && rpkiDefense.guard_weights.length > 0 && (
              <div
                data-testid="sidebar-counter-raptor-weights"
                className="space-y-1.5 rounded border border-emerald-700/50 bg-emerald-950/15 p-2"
              >
                <div className="flex items-center justify-between">
                  <span className="text-[10px] font-bold uppercase text-emerald-300">
                    Counter-RAPTOR Guard Resilience
                  </span>
                  <span className="rounded border border-emerald-700/70 px-1 py-0.2 text-[8px] font-bold uppercase text-emerald-200">
                    {rpkiDefense.enabled ? "ROV ON" : "ROV OFF"}
                  </span>
                </div>
                <div className="space-y-1">
                  {rpkiDefense.guard_weights.map((gw) => (
                    <button
                      key={gw.node_id}
                      type="button"
                      onClick={() => onSelectNode(gw.node_id)}
                      className="flex w-full items-center justify-between rounded border border-slate-800 bg-onyx-bg/80 px-2 py-1 text-left text-[9px] hover:border-emerald-500/60"
                    >
                      <span className="truncate font-semibold text-slate-200">
                        {gw.node_name} ({gw.country_code} · {gw.as_number})
                      </span>
                      <span className="shrink-0 font-mono text-emerald-300">
                        {gw.resilience_score}/100 ({Math.round(gw.selection_weight * 100)}%)
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* Phase 16: Onion Service Equi-X PoW Telemetry Plots */}
            {(onionPow.flood_active || onionPow.pow_enabled || onionPow.intro_dos_enabled) && (
              <div
                data-testid="sidebar-onion-pow-telemetry"
                className="rounded border border-cyan-700/50 bg-cyan-950/15 p-2"
              >
                <OnionPowTelemetryCharts compact />
              </div>
            )}

            {/* AS & Jurisdiction Correlation Risk Warnings */}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase text-amber-300">
                  <ShieldAlert className="h-3.5 w-3.5" />
                  AS & Jurisdiction Risks ({jurisdictionRisks.length})
                </span>
                <ProvenanceBadge mode="inferred" />
              </div>
              {jurisdictionRisks.length === 0 ? (
                <div className="rounded border border-slate-800 bg-onyx-bg p-2 text-[10px] text-slate-400">
                  Add Guard and Exit relays to evaluate Guard↔Exit jurisdiction correlation risk.
                </div>
              ) : (
                <div className="space-y-1.5">
                  {jurisdictionRisks.map((risk) => {
                    const riskCls =
                      risk.risk_level === "critical"
                        ? "border-rose-500/80 bg-rose-950/50 text-rose-100"
                        : risk.risk_level === "high"
                          ? "border-amber-500/80 bg-amber-950/40 text-amber-100"
                          : risk.risk_level === "moderate"
                            ? "border-yellow-700/70 bg-yellow-950/30 text-yellow-100"
                            : "border-emerald-800/70 bg-emerald-950/20 text-emerald-200";
                    return (
                      <button
                        key={risk.id}
                        type="button"
                        onClick={() => onSelectNode(risk.guard_node_id)}
                        className={`w-full rounded border p-2 text-left text-[10px] ${riskCls}`}
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-semibold">
                            {risk.guard_name} ({risk.guard_country}) → {risk.exit_name} (
                            {risk.exit_country})
                          </span>
                          <span className="rounded border border-current px-1 py-0.2 text-[8px] font-bold uppercase">
                            {risk.risk_level}
                          </span>
                        </div>
                        <div className="mt-0.5 text-[9px] opacity-85">{risk.reasons[0]}</div>
                        <div className="mt-0.5 text-[8px] opacity-70">
                          {risk.guard_as} ({risk.guard_bloc}) ↔ {risk.exit_as} ({risk.exit_bloc})
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}

export interface NodeGeoControlsProps {
  nodeId: string;
  geoMeta: GeoNodeMetaModel | undefined;
  countries: GeoCountryItem[];
  mutating: boolean;
  onPinCountry: (countryCode: string) => void;
  onChangeTransport: (transport: TransportPreference) => void;
}

export function NodeGeoControls({
  geoMeta,
  countries,
  mutating,
  onPinCountry,
  onChangeTransport,
}: NodeGeoControlsProps) {
  return (
    <div className="space-y-1.5 rounded border border-slate-800 bg-onyx-bg/70 p-2 font-mono text-[10px]">
      <div className="flex items-center justify-between text-cyan-300">
        <span className="inline-flex items-center gap-1 font-semibold uppercase">
          <Globe2 className="h-3 w-3" />
          Geo, AS & Transport
        </span>
        {geoMeta && (
          <span className="text-[9px] text-slate-400">
            {geoMeta.as_number} · {geoMeta.jurisdiction_bloc.replace("_", " ")}
          </span>
        )}
      </div>
      <div className="grid grid-cols-2 gap-1.5">
        <label className="block">
          <span className="text-[9px] text-slate-400">Pin Country</span>
          <select
            aria-label="Pin Node Country"
            data-testid="node-pin-country-select"
            disabled={mutating}
            value={geoMeta?.country_code ?? ""}
            onChange={(e) => {
              if (e.target.value) onPinCountry(e.target.value);
            }}
            className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-1.5 py-1 text-[10px] text-slate-100"
          >
            {countries.map((c) => (
              <option key={c.code} value={c.code}>
                {c.code} · {c.name}
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="text-[9px] text-slate-400">Transport Link</span>
          <select
            aria-label="Node Transport Medium"
            data-testid="node-transport-select"
            disabled={mutating}
            value={geoMeta?.transport_preference ?? "auto"}
            onChange={(e) => onChangeTransport(e.target.value as TransportPreference)}
            className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-1.5 py-1 text-[10px] text-slate-100"
          >
            <option value="auto">Auto (Fiber + Failover)</option>
            <option value="subsea_fiber">Subsea Fiber Only</option>
            <option value="leo_satellite">LEO Satellite (25-45 ms)</option>
            <option value="meo_satellite">MEO Satellite (120-150 ms)</option>
            <option value="geo_satellite">GEO Satellite (550-600 ms)</option>
          </select>
        </label>
      </div>
      {geoMeta && (
        <div className="flex items-center gap-1 text-[9px] text-slate-400">
          <Cpu className="h-2.5 w-2.5 text-slate-500" />
          <span className="truncate">
            {geoMeta.hub_city}, {geoMeta.country_name} · {geoMeta.as_org}
          </span>
        </div>
      )}
    </div>
  );
}
