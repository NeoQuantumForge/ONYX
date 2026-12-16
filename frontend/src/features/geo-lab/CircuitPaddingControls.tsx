import { Activity, Cpu, Layers, ShieldCheck } from "lucide-react";
import { ProvenanceBadge } from "../../components/ProvenanceBadge";
import { useGeoStore } from "../../stores/geoStore";
import { useSystemStore } from "../../stores/systemStore";
import { useTopologyStore } from "../../stores/topologyStore";
import { useUiStore } from "../../stores/uiStore";
import type { PaddingMachineProfile, PaddingMachineState } from "../../types/api";

export interface CircuitPaddingControlsProps {
  variant: "dock" | "mini-hud" | "defence-lab";
}

function stateBadgeClass(state: PaddingMachineState): string {
  switch (state) {
    case "GAP_INJECTION":
      return "border-violet-400/80 bg-violet-950/80 text-violet-100";
    case "BURST_OBSERVED":
      return "border-amber-400/80 bg-amber-950/80 text-amber-100";
    default:
      return "border-slate-700 bg-slate-900/80 text-slate-300";
  }
}

export function CircuitPaddingControls({ variant }: CircuitPaddingControlsProps) {
  const auth = useSystemStore((s) => s.auth);
  const setAuthModalOpen = useUiStore((s) => s.setAuthModalOpen);
  const activeTopologyId = useTopologyStore((s) => s.activeTopologyId);

  const circuitPadding = useGeoStore((s) => s.circuitPadding);
  const mutating = useGeoStore((s) => s.mutating);
  const setCircuitPadding = useGeoStore((s) => s.setCircuitPadding);

  const authenticated = Boolean(auth?.authenticated || auth?.auth_mode === "local");
  const ensureAuth = (): boolean => {
    if (!authenticated) {
      setAuthModalOpen(true);
      return false;
    }
    return true;
  };

  const handleToggle = () => {
    if (!ensureAuth()) return;
    void setCircuitPadding({
      enabled: !circuitPadding.enabled,
      profile: circuitPadding.profile,
      topologyId: activeTopologyId,
    });
  };

  const handleProfileChange = (nextProfile: PaddingMachineProfile) => {
    if (!ensureAuth()) return;
    void setCircuitPadding({
      enabled: circuitPadding.enabled,
      profile: nextProfile,
      topologyId: activeTopologyId,
    });
  };

  const cmp = circuitPadding.classifier_comparison;
  const beforeRecallPct = cmp ? (cmp.before.recall * 100).toFixed(1) : "—";
  const afterRecallPct = cmp ? (cmp.after.recall * 100).toFixed(1) : "—";
  const beforeFprPct = cmp ? (cmp.before.fpr * 100).toFixed(1) : "—";
  const afterFprPct = cmp ? (cmp.after.fpr * 100).toFixed(1) : "—";

  if (variant === "mini-hud") {
    return (
      <div
        data-testid="circuit-padding-controls-mini"
        className="space-y-1.5 font-mono text-[10px]"
      >
        <div className="flex items-center justify-between gap-1.5">
          <span className="inline-flex items-center gap-1 font-semibold uppercase tracking-wider text-violet-300">
            <Cpu className="h-3 w-3" />
            CIRCPAD State Machine
          </span>
          <span
            data-testid="circpad-state-pill-mini"
            className={`rounded border px-1.5 py-0.5 text-[9px] font-bold ${stateBadgeClass(
              circuitPadding.current_state
            )}`}
          >
            {circuitPadding.current_state}
          </span>
        </div>

        <button
          type="button"
          disabled={mutating}
          data-testid="toggle-circuit-padding-mini"
          onClick={handleToggle}
          className={`flex w-full items-center justify-center gap-1.5 rounded border px-2 py-1 text-[10px] font-semibold transition disabled:opacity-50 ${
            circuitPadding.enabled
              ? "border-violet-400 bg-violet-950/85 text-violet-100"
              : "border-violet-800/70 bg-onyx-bg text-violet-200 hover:border-violet-400"
          }`}
        >
          <ShieldCheck className="h-3 w-3 shrink-0" />
          <span className="truncate">
            {circuitPadding.enabled
              ? "Circuit Padding Machine ON (Disable)"
              : "Toggle Circuit Padding Machine (Adaptive WF/HS Defense)"}
          </span>
        </button>

        {circuitPadding.enabled && (
          <div className="flex flex-wrap items-center justify-between gap-1 rounded border border-violet-800/60 bg-violet-950/30 px-2 py-1 text-[9px] text-slate-300">
            <span>
              Overhead:{" "}
              <strong className="text-violet-200">
                +{circuitPadding.padding_overhead_pct.toFixed(1)}%
              </strong>
            </span>
            <span>
              WF Recall:{" "}
              <strong className="text-emerald-300">
                {beforeRecallPct}% → {afterRecallPct}%
              </strong>
            </span>
          </div>
        )}
      </div>
    );
  }

  return (
    <div
      data-testid={`circuit-padding-controls-${variant}`}
      className="space-y-2 font-mono text-[11px]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <Cpu className="h-3.5 w-3.5 text-violet-400" />
          <span className="text-[10px] font-bold uppercase tracking-wider text-violet-300">
            Phase 17 · Tor Circuit Padding Machine (padding-spec.txt / Interspace)
          </span>
          <ProvenanceBadge mode={circuitPadding.mode} />
        </div>

        <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
          <span
            data-testid={`circpad-state-pill-${variant}`}
            className={`rounded border px-1.5 py-0.5 font-bold ${stateBadgeClass(
              circuitPadding.current_state
            )}`}
          >
            STATE: {circuitPadding.current_state}
          </span>
          <span className="rounded border border-slate-700 bg-onyx-bg px-1.5 py-0.5 text-slate-300">
            CMD: {circuitPadding.negotiated_command}
          </span>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={mutating}
          data-testid={`toggle-circuit-padding-${variant}`}
          onClick={handleToggle}
          className={`inline-flex items-center gap-1.5 rounded border px-3 py-1.5 text-[11px] font-semibold transition disabled:opacity-50 ${
            circuitPadding.enabled
              ? "border-violet-400 bg-violet-950/85 text-violet-100 shadow-sm shadow-violet-900/50"
              : "border-violet-700/70 bg-onyx-bg text-violet-200 hover:border-violet-400 hover:bg-violet-950/40"
          }`}
        >
          <ShieldCheck className="h-3.5 w-3.5" />
          {circuitPadding.enabled
            ? "Disable Circuit Padding Machine (Adaptive WF/HS Defense)"
            : "Toggle Circuit Padding Machine (Adaptive WF/HS Defense)"}
        </button>

        <label className="inline-flex items-center gap-1.5 text-[10px] text-slate-400">
          <span>Profile:</span>
          <select
            aria-label="Circuit Padding Machine Profile"
            value={circuitPadding.profile}
            disabled={mutating}
            onChange={(e) => handleProfileChange(e.target.value as PaddingMachineProfile)}
            className="rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-[10px] text-slate-200 focus:border-violet-500 focus:outline-none"
          >
            <option value="interspace_wf_hs">Interspace WF + HS Intro/Rend</option>
            <option value="hs_intro_rend_obfuscation">HS Intro/Rend Setup Machine</option>
            <option value="wf_gap_filler">APE / WTF-PAD Gap Filler</option>
          </select>
        </label>

        <div className="ml-auto flex flex-wrap items-center gap-2 text-[10px] text-slate-300">
          <span className="inline-flex items-center gap-1 rounded border border-slate-800 bg-onyx-bg/80 px-2 py-0.5">
            <Layers className="h-3 w-3 text-violet-400" />
            Pad Cells:{" "}
            <strong className="text-violet-200">
              {circuitPadding.padding_cells_sent}/{circuitPadding.real_cells_sent}
            </strong>{" "}
            (+{circuitPadding.padding_overhead_pct.toFixed(1)}%)
          </span>
          <span className="inline-flex items-center gap-1 rounded border border-slate-800 bg-onyx-bg/80 px-2 py-0.5">
            <Activity className="h-3 w-3 text-emerald-400" />
            WF Recall:{" "}
            <strong className="text-rose-300">{beforeRecallPct}%</strong> →{" "}
            <strong className="text-emerald-300">{afterRecallPct}%</strong>
          </span>
          <span className="rounded border border-slate-800 bg-onyx-bg/80 px-2 py-0.5">
            FPR: <strong className="text-slate-200">{beforeFprPct}%</strong> →{" "}
            <strong className="text-amber-300">{afterFprPct}%</strong>
          </span>
          <span className="rounded border border-slate-800 bg-onyx-bg/80 px-2 py-0.5">
            HS Seq Masked:{" "}
            <strong className="text-cyan-300">
              {circuitPadding.hs_intro_rend_masked_pct.toFixed(1)}%
            </strong>
          </span>
        </div>
      </div>

      {/* State Machine Transition Pill Strip */}
      <div className="flex flex-wrap items-center gap-2 rounded border border-slate-800/80 bg-onyx-bg/60 px-2.5 py-1.5 text-[10px]">
        <span className="text-slate-500">Transitions:</span>
        {(["IDLE", "BURST_OBSERVED", "GAP_INJECTION"] as const).map((st) => (
          <span
            key={st}
            className={`rounded border px-1.5 py-0.5 text-[9px] ${stateBadgeClass(st)} ${
              circuitPadding.current_state === st ? "ring-1 ring-violet-400" : "opacity-75"
            }`}
          >
            {st}: {circuitPadding.state_counts[st] ?? 0}
          </span>
        ))}
        <span className="ml-auto text-[9px] text-slate-400">
          Machine: <code className="text-violet-300">{circuitPadding.machine_id}</code>
        </span>
      </div>
    </div>
  );
}
