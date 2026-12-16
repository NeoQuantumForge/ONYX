import { AlertTriangle, GitFork, Route, ShieldCheck, ShieldOff } from "lucide-react";
import { ProvenanceBadge } from "../../components/ProvenanceBadge";
import { useGeoStore } from "../../stores/geoStore";
import { useSystemStore } from "../../stores/systemStore";
import { useTopologyStore } from "../../stores/topologyStore";
import { useUiStore } from "../../stores/uiStore";
import type { BgpTargetRole } from "../../types/api";

export interface BgpRaptorControlsProps {
  variant?: "dock" | "mini-hud" | "adversary-console";
  targetNodeId?: string | null;
}

const FALLBACK_ROGUE_OPTIONS = [
  { code: "RU", name: "Russia", as_number: "AS12389", as_org: "Rostelecom" },
  { code: "CN", name: "China", as_number: "AS4134", as_org: "China Telecom" },
  { code: "IR", name: "Iran", as_number: "AS12880", as_org: "TIC / DCI" },
  { code: "US", name: "United States", as_number: "AS3356", as_org: "Lumen Technologies" },
  { code: "GB", name: "United Kingdom", as_number: "AS5089", as_org: "Virgin Media / LINX" },
  { code: "PK", name: "Pakistan", as_number: "AS17557", as_org: "PTCL / PIE Karachi" },
];

export function BgpRaptorControls({
  variant = "dock",
  targetNodeId = null,
}: BgpRaptorControlsProps) {
  const auth = useSystemStore((s) => s.auth);
  const setAuthModalOpen = useUiStore((s) => s.setAuthModalOpen);
  const activeTopologyId = useTopologyStore((s) => s.activeTopologyId);

  const countries = useGeoStore((s) => s.countries);
  const bgpHijack = useGeoStore((s) => s.bgpHijack);
  const rpkiDefense = useGeoStore((s) => s.rpkiDefense);
  const mutating = useGeoStore((s) => s.mutating);
  const selectedRogueCountry = useGeoStore((s) => s.selectedRogueCountry);
  const selectedBgpTargetRole = useGeoStore((s) => s.selectedBgpTargetRole);
  const setSelectedRogueCountry = useGeoStore((s) => s.setSelectedRogueCountry);
  const setSelectedBgpTargetRole = useGeoStore((s) => s.setSelectedBgpTargetRole);
  const triggerBgpHijack = useGeoStore((s) => s.triggerBgpHijack);
  const setAsymmetricRaptor = useGeoStore((s) => s.setAsymmetricRaptor);
  const clearBgpHijack = useGeoStore((s) => s.clearBgpHijack);
  const setRpkiCounterRaptor = useGeoStore((s) => s.setRpkiCounterRaptor);

  const rogueOptions = countries.length > 0 ? countries : FALLBACK_ROGUE_OPTIONS;
  const compact = variant === "mini-hud";
  const prefix = variant;

  const ensureAuth = (): boolean => {
    if (!auth?.authenticated && auth?.auth_mode !== "local") {
      setAuthModalOpen(true);
      return false;
    }
    return true;
  };

  const handleToggleHijack = () => {
    if (!ensureAuth()) return;
    if (bgpHijack.active) {
      void clearBgpHijack(activeTopologyId);
    } else {
      void triggerBgpHijack({
        rogueCountryCode: selectedRogueCountry,
        targetRole: selectedBgpTargetRole,
        targetNodeId,
        asymmetricRaptor: bgpHijack.asymmetric_raptor,
        topologyId: activeTopologyId,
      });
    }
  };

  const handleToggleRaptor = () => {
    if (!ensureAuth()) return;
    void setAsymmetricRaptor(!bgpHijack.asymmetric_raptor, activeTopologyId);
  };

  const handleToggleRpki = () => {
    if (!ensureAuth()) return;
    void setRpkiCounterRaptor(!rpkiDefense.enabled, activeTopologyId);
  };

  return (
    <div
      data-testid={`${prefix}-bgp-raptor-controls`}
      className={`font-mono ${
        compact
          ? "space-y-1.5 text-[10px]"
          : "space-y-2 rounded border border-amber-900/50 bg-onyx-bg/80 p-2 text-[11px]"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex items-center gap-1.5">
          <Route className="h-3.5 w-3.5 text-rose-400" />
          <span className="text-[10px] font-bold uppercase tracking-wider text-amber-300">
            BGP Hijack · RAPTOR · RPKI / Counter-RAPTOR
          </span>
          {bgpHijack.active && (
            <span className="rounded border border-rose-500 bg-rose-950 px-1.5 py-0.5 text-[9px] font-bold text-rose-200">
              HIJACKED
            </span>
          )}
          {bgpHijack.status === "deflected" && (
            <span className="rounded border border-emerald-500 bg-emerald-950 px-1.5 py-0.5 text-[9px] font-bold text-emerald-200">
              ROV DEFLECTED
            </span>
          )}
          {bgpHijack.status === "evacuated" && (
            <span className="rounded border border-emerald-500 bg-emerald-950 px-1.5 py-0.5 text-[9px] font-bold text-emerald-200">
              EVACUATED
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1">
          <select
            aria-label="Rogue Hijacking AS"
            data-testid={`${prefix}-rogue-as-select`}
            value={selectedRogueCountry}
            disabled={mutating}
            onChange={(e) => setSelectedRogueCountry(e.target.value)}
            className="rounded border border-onyx-border bg-onyx-panel px-1.5 py-0.5 text-[10px] text-slate-100 focus:border-rose-500 focus:outline-none"
          >
            {rogueOptions.map((c) => (
              <option key={c.code} value={c.code}>
                {c.code} · {c.as_number} ({c.name})
              </option>
            ))}
          </select>

          <select
            aria-label="BGP Hijack Target Role"
            data-testid={`${prefix}-bgp-target-select`}
            value={selectedBgpTargetRole}
            disabled={mutating}
            onChange={(e) => setSelectedBgpTargetRole(e.target.value as BgpTargetRole)}
            className="rounded border border-onyx-border bg-onyx-panel px-1.5 py-0.5 text-[10px] text-slate-100 focus:border-rose-500 focus:outline-none"
          >
            <option value="guard">Target: Guard</option>
            <option value="exit">Target: Exit</option>
          </select>
        </div>
      </div>

      {/* Primary Action Buttons */}
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          disabled={mutating}
          data-testid={`${prefix}-trigger-bgp-hijack-btn`}
          onClick={handleToggleHijack}
          className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-[10px] font-semibold transition disabled:opacity-50 ${
            bgpHijack.active
              ? "border-rose-400 bg-rose-950/90 text-rose-100 shadow-sm shadow-rose-900/60 hover:bg-rose-900"
              : "border-rose-600/80 bg-rose-950/50 text-rose-200 hover:bg-rose-900/70"
          }`}
        >
          <ShieldOff className="h-3 w-3 shrink-0" />
          {bgpHijack.active ? "Withdraw BGP Prefix Hijack" : "Trigger BGP Prefix Hijack"}
        </button>

        <button
          type="button"
          disabled={mutating}
          data-testid={`${prefix}-asymmetric-raptor-toggle`}
          onClick={handleToggleRaptor}
          className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-[10px] font-semibold transition disabled:opacity-50 ${
            bgpHijack.asymmetric_raptor
              ? "border-amber-400 bg-amber-950/85 text-amber-100"
              : "border-amber-800/70 bg-onyx-panel text-slate-300 hover:border-amber-500 hover:text-amber-200"
          }`}
        >
          <GitFork className="h-3 w-3 shrink-0" />
          Asymmetric AS Path (RAPTOR): {bgpHijack.asymmetric_raptor ? "ON" : "OFF"}
        </button>

        <button
          type="button"
          disabled={mutating}
          data-testid={`${prefix}-rpki-counter-raptor-toggle`}
          onClick={handleToggleRpki}
          className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-[10px] font-semibold transition disabled:opacity-50 ${
            rpkiDefense.enabled
              ? "border-emerald-400 bg-emerald-950/90 text-emerald-100 shadow-sm shadow-emerald-900/50"
              : "border-emerald-700/70 bg-emerald-950/30 text-emerald-200 hover:bg-emerald-900/60"
          }`}
        >
          <ShieldCheck className="h-3 w-3 shrink-0" />
          {rpkiDefense.enabled
            ? "RPKI / ROV + Counter-RAPTOR: ON"
            : "Enable RPKI / ROV + Counter-RAPTOR"}
        </button>
      </div>

      {/* Live Status / Correlation Risk Alert / Evacuation Readout */}
      {bgpHijack.active && bgpHijack.correlation_risk_alert && (
        <div
          role="alert"
          data-testid={`${prefix}-bgp-correlation-alert`}
          className="flex flex-wrap items-center justify-between gap-1.5 rounded border border-rose-500/80 bg-rose-950/60 px-2 py-1 text-[10px] text-rose-100"
        >
          <div className="flex min-w-0 items-center gap-1.5">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-rose-300" />
            <span className="truncate">
              <strong>{bgpHijack.correlation_risk_alert.title}:</strong> {bgpHijack.rogue_as} (
              {bgpHijack.rogue_country}) → {bgpHijack.announced_prefix} (+
              {bgpHijack.detour_added_rtt_ms} ms)
            </span>
          </div>
          <ProvenanceBadge mode={bgpHijack.mode} />
        </div>
      )}

      {bgpHijack.status === "deflected" && bgpHijack.rov_reason && (
        <div
          data-testid={`${prefix}-rpki-deflection-banner`}
          className="flex flex-wrap items-center justify-between gap-1.5 rounded border border-emerald-500/70 bg-emerald-950/50 px-2 py-1 text-[10px] text-emerald-100"
        >
          <span className="truncate">{bgpHijack.rov_reason}</span>
          <ProvenanceBadge mode={bgpHijack.mode} />
        </div>
      )}

      {bgpHijack.status === "evacuated" && rpkiDefense.evacuated_circuit && (
        <div
          data-testid={`${prefix}-rpki-evacuation-banner`}
          className="flex flex-wrap items-center justify-between gap-1.5 rounded border border-emerald-500/80 bg-emerald-950/60 px-2 py-1 text-[10px] text-emerald-100"
        >
          <span className="truncate">
            <strong>Counter-RAPTOR Circuit Evacuated:</strong>{" "}
            {rpkiDefense.evacuated_circuit.previous_guard_name ?? "guard"} →{" "}
            <strong>{rpkiDefense.evacuated_circuit.new_guard_name}</strong> (
            {rpkiDefense.evacuated_circuit.new_guard_as}, resilience{" "}
            {rpkiDefense.evacuated_circuit.new_guard_resilience_score}/100)
          </span>
          <ProvenanceBadge mode={rpkiDefense.evacuated_circuit.mode} />
        </div>
      )}
    </div>
  );
}
