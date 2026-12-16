import { useState } from "react";
import { Cpu, Flame, ShieldCheck, SlidersHorizontal } from "lucide-react";
import { ProvenanceBadge } from "../../components/ProvenanceBadge";
import { useGeoStore } from "../../stores/geoStore";
import { useSystemStore } from "../../stores/systemStore";
import { useTopologyStore } from "../../stores/topologyStore";
import { useUiStore } from "../../stores/uiStore";

export interface OnionPowControlsProps {
  variant?: "dock" | "mini-hud" | "attack-lab" | "defence-lab";
  targetOnionNodeId?: string | null;
}

export function OnionPowControls({
  variant = "dock",
  targetOnionNodeId = null,
}: OnionPowControlsProps) {
  const auth = useSystemStore((s) => s.auth);
  const setAuthModalOpen = useUiStore((s) => s.setAuthModalOpen);
  const activeTopologyId = useTopologyStore((s) => s.activeTopologyId);

  const onionPow = useGeoStore((s) => s.onionPow);
  const mutating = useGeoStore((s) => s.mutating);
  const setOnionIntroFlood = useGeoStore((s) => s.setOnionIntroFlood);
  const setOnionPowDefense = useGeoStore((s) => s.setOnionPowDefense);

  const [queueRateInput, setQueueRateInput] = useState<string>("");
  const [queueBurstInput, setQueueBurstInput] = useState<string>("");
  const [introRateInput, setIntroRateInput] = useState<string>("");
  const [introBurstInput, setIntroBurstInput] = useState<string>("");
  const [floodRateInput, setFloodRateInput] = useState<string>("");

  const effectiveQueueRate = queueRateInput !== "" ? queueRateInput : String(onionPow.pow_queue_rate);
  const effectiveQueueBurst =
    queueBurstInput !== "" ? queueBurstInput : String(onionPow.pow_queue_burst);
  const effectiveIntroRate =
    introRateInput !== "" ? introRateInput : String(onionPow.intro_dos_rate_per_sec);
  const effectiveIntroBurst =
    introBurstInput !== "" ? introBurstInput : String(onionPow.intro_dos_burst_per_sec);
  const effectiveFloodRate =
    floodRateInput !== "" ? floodRateInput : String(onionPow.flood_rate_rps);

  const compact = variant === "mini-hud";
  const showAdvancedParams = variant === "attack-lab" || variant === "defence-lab" || variant === "dock";
  const prefix = variant;

  const ensureAuth = (): boolean => {
    if (!auth?.authenticated && auth?.auth_mode !== "local") {
      setAuthModalOpen(true);
      return false;
    }
    return true;
  };

  const parsePositiveInt = (raw: string, fallback: number): number => {
    const parsed = Number.parseInt(raw, 10);
    return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
  };

  const handleToggleFlood = () => {
    if (!ensureAuth()) return;
    void setOnionIntroFlood({
      active: !onionPow.flood_active,
      floodRateRps: parsePositiveInt(effectiveFloodRate, onionPow.flood_rate_rps),
      targetOnionNodeId,
      topologyId: activeTopologyId,
    });
  };

  const handleTogglePow = () => {
    if (!ensureAuth()) return;
    const qRate = parsePositiveInt(effectiveQueueRate, onionPow.pow_queue_rate);
    const qBurst = Math.max(qRate, parsePositiveInt(effectiveQueueBurst, onionPow.pow_queue_burst));
    void setOnionPowDefense({
      powEnabled: !onionPow.pow_enabled,
      powQueueRate: qRate,
      powQueueBurst: qBurst,
      targetOnionNodeId,
      topologyId: activeTopologyId,
    });
  };

  const handleToggleIntroDos = () => {
    if (!ensureAuth()) return;
    const iRate = parsePositiveInt(effectiveIntroRate, onionPow.intro_dos_rate_per_sec);
    const iBurst = Math.max(
      iRate,
      parsePositiveInt(effectiveIntroBurst, onionPow.intro_dos_burst_per_sec)
    );
    void setOnionPowDefense({
      introDosEnabled: !onionPow.intro_dos_enabled,
      introDosRatePerSec: iRate,
      introDosBurstPerSec: iBurst,
      targetOnionNodeId,
      topologyId: activeTopologyId,
    });
  };

  const handleApplyParams = () => {
    if (!ensureAuth()) return;
    const qRate = parsePositiveInt(effectiveQueueRate, onionPow.pow_queue_rate);
    const qBurst = Math.max(qRate, parsePositiveInt(effectiveQueueBurst, onionPow.pow_queue_burst));
    const iRate = parsePositiveInt(effectiveIntroRate, onionPow.intro_dos_rate_per_sec);
    const iBurst = Math.max(
      iRate,
      parsePositiveInt(effectiveIntroBurst, onionPow.intro_dos_burst_per_sec)
    );
    void setOnionPowDefense({
      powEnabled: onionPow.pow_enabled,
      powQueueRate: qRate,
      powQueueBurst: qBurst,
      introDosEnabled: onionPow.intro_dos_enabled,
      introDosRatePerSec: iRate,
      introDosBurstPerSec: iBurst,
      targetOnionNodeId,
      topologyId: activeTopologyId,
    });
  };

  const statusBadge = () => {
    switch (onionPow.status) {
      case "under_flood":
        return (
          <span className="rounded border border-rose-500 bg-rose-950 px-1.5 py-0.5 text-[9px] font-bold text-rose-200">
            INTRO FLOODED
          </span>
        );
      case "pow_mitigating":
        return (
          <span className="rounded border border-cyan-400 bg-cyan-950 px-1.5 py-0.5 text-[9px] font-bold text-cyan-200">
            EQUI-X MITIGATING
          </span>
        );
      case "intro_dos_mitigating":
        return (
          <span className="rounded border border-amber-400 bg-amber-950 px-1.5 py-0.5 text-[9px] font-bold text-amber-200">
            INTRO-DOS RATE-LIMITED
          </span>
        );
      case "defended":
        return (
          <span className="rounded border border-emerald-500 bg-emerald-950 px-1.5 py-0.5 text-[9px] font-bold text-emerald-200">
            PoW ARMED
          </span>
        );
      default:
        return null;
    }
  };

  return (
    <div
      data-testid={`${prefix}-onion-pow-controls`}
      className={`font-mono ${
        compact
          ? "space-y-1.5 text-[10px]"
          : "space-y-2 rounded border border-cyan-900/60 bg-onyx-bg/80 p-2 text-[11px]"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <Cpu className="h-3.5 w-3.5 text-cyan-400" />
          <span className="text-[10px] font-bold uppercase tracking-wider text-cyan-300">
            Tor v3 Onion Intro-Point Flood · Equi-X PoW Defense
          </span>
          {statusBadge()}
          {onionPow.target_onion_node_name && (
            <span className="rounded border border-slate-700 bg-onyx-panel px-1.5 py-0.5 text-[9px] text-slate-300">
              .onion: {onionPow.target_onion_node_name}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          {onionPow.pow_supported && (
            <span className="rounded border border-emerald-700/70 bg-emerald-950/50 px-1.5 py-0.5 text-[9px] text-emerald-200">
              tor pow: yes
            </span>
          )}
          <ProvenanceBadge mode={onionPow.mode} />
        </div>
      </div>

      {/* One-Click Primary Buttons */}
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          disabled={mutating}
          data-testid={`${prefix}-launch-onion-flood-btn`}
          onClick={handleToggleFlood}
          className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-[10px] font-semibold transition disabled:opacity-50 ${
            onionPow.flood_active
              ? "border-rose-400 bg-rose-950/90 text-rose-100 shadow-sm shadow-rose-900/60 hover:bg-rose-900"
              : "border-rose-600/80 bg-rose-950/50 text-rose-200 hover:bg-rose-900/70"
          }`}
        >
          <Flame className="h-3 w-3 shrink-0" />
          {onionPow.flood_active ? "Stop Onion Intro-Point Flood" : "Launch Onion Intro-Point Flood"}
        </button>

        <button
          type="button"
          disabled={mutating}
          data-testid={`${prefix}-toggle-equix-pow-btn`}
          onClick={handleTogglePow}
          className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-[10px] font-semibold transition disabled:opacity-50 ${
            onionPow.pow_enabled
              ? "border-cyan-400 bg-cyan-950/90 text-cyan-100 shadow-sm shadow-cyan-900/50"
              : "border-cyan-700/70 bg-cyan-950/30 text-cyan-200 hover:bg-cyan-900/60"
          }`}
        >
          <ShieldCheck className="h-3 w-3 shrink-0" />
          Toggle Equi-X PoW Defense: {onionPow.pow_enabled ? "ON (1)" : "OFF (0)"}
        </button>

        <button
          type="button"
          disabled={mutating}
          data-testid={`${prefix}-toggle-intro-dos-btn`}
          onClick={handleToggleIntroDos}
          className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-[10px] font-semibold transition disabled:opacity-50 ${
            onionPow.intro_dos_enabled
              ? "border-amber-400 bg-amber-950/85 text-amber-100"
              : "border-amber-800/70 bg-onyx-panel text-slate-300 hover:border-amber-500 hover:text-amber-200"
          }`}
        >
          <SlidersHorizontal className="h-3 w-3 shrink-0" />
          HiddenServiceEnableIntroDoSDefense: {onionPow.intro_dos_enabled ? "1" : "0"}
        </button>
      </div>

      {/* Tor HiddenServicePoWQueueRate / Burst & IntroDoS Controls */}
      {showAdvancedParams && (
        <div className="flex flex-wrap items-end gap-2 rounded border border-slate-800/90 bg-slate-950/60 px-2 py-1.5 text-[10px]">
          <label className="flex flex-col gap-0.5 text-slate-400">
            <span className="text-[9px] text-cyan-300">HiddenServicePoWQueueRate</span>
            <input
              aria-label="HiddenServicePoWQueueRate"
              data-testid={`${prefix}-pow-queue-rate-input`}
              type="number"
              min={1}
              max={50000}
              value={effectiveQueueRate}
              onChange={(e) => setQueueRateInput(e.target.value)}
              className="w-24 rounded border border-onyx-border bg-onyx-panel px-1.5 py-0.5 text-[10px] text-slate-100 focus:border-cyan-500 focus:outline-none"
            />
          </label>
          <label className="flex flex-col gap-0.5 text-slate-400">
            <span className="text-[9px] text-cyan-300">HiddenServicePoWQueueBurst</span>
            <input
              aria-label="HiddenServicePoWQueueBurst"
              data-testid={`${prefix}-pow-queue-burst-input`}
              type="number"
              min={1}
              max={250000}
              value={effectiveQueueBurst}
              onChange={(e) => setQueueBurstInput(e.target.value)}
              className="w-24 rounded border border-onyx-border bg-onyx-panel px-1.5 py-0.5 text-[10px] text-slate-100 focus:border-cyan-500 focus:outline-none"
            />
          </label>
          {(variant === "attack-lab" || variant === "defence-lab") && (
            <>
              <label className="flex flex-col gap-0.5 text-slate-400">
                <span className="text-[9px] text-amber-300">IntroDoSRatePerSec</span>
                <input
                  aria-label="HiddenServiceEnableIntroDoSRatePerSec"
                  data-testid={`${prefix}-intro-dos-rate-input`}
                  type="number"
                  min={1}
                  max={10000}
                  value={effectiveIntroRate}
                  onChange={(e) => setIntroRateInput(e.target.value)}
                  className="w-20 rounded border border-onyx-border bg-onyx-panel px-1.5 py-0.5 text-[10px] text-slate-100 focus:border-amber-500 focus:outline-none"
                />
              </label>
              <label className="flex flex-col gap-0.5 text-slate-400">
                <span className="text-[9px] text-amber-300">IntroDoSBurstPerSec</span>
                <input
                  aria-label="HiddenServiceEnableIntroDoSBurstPerSec"
                  data-testid={`${prefix}-intro-dos-burst-input`}
                  type="number"
                  min={1}
                  max={50000}
                  value={effectiveIntroBurst}
                  onChange={(e) => setIntroBurstInput(e.target.value)}
                  className="w-20 rounded border border-onyx-border bg-onyx-panel px-1.5 py-0.5 text-[10px] text-slate-100 focus:border-amber-500 focus:outline-none"
                />
              </label>
              <label className="flex flex-col gap-0.5 text-slate-400">
                <span className="text-[9px] text-rose-300">Flood Rate (cells/s)</span>
                <input
                  aria-label="Onion Flood Rate"
                  data-testid={`${prefix}-flood-rate-input`}
                  type="number"
                  min={50}
                  max={10000}
                  value={effectiveFloodRate}
                  onChange={(e) => setFloodRateInput(e.target.value)}
                  className="w-24 rounded border border-onyx-border bg-onyx-panel px-1.5 py-0.5 text-[10px] text-slate-100 focus:border-rose-500 focus:outline-none"
                />
              </label>
            </>
          )}
          <button
            type="button"
            disabled={mutating}
            data-testid={`${prefix}-apply-pow-params-btn`}
            onClick={handleApplyParams}
            className="rounded border border-slate-700 bg-onyx-panel px-2 py-1 text-[10px] text-slate-200 hover:border-cyan-500 hover:text-cyan-200 disabled:opacity-50"
          >
            Apply Tor HS Queue Params
          </button>
        </div>
      )}

      {/* Live Telemetry Summary Strip */}
      <div
        data-testid={`${prefix}-onion-pow-metrics`}
        className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800/80 bg-slate-950/70 px-2 py-1 text-[10px]"
      >
        <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5">
          <span>
            Effort:{" "}
            <strong className="text-cyan-300">{onionPow.suggested_effort}</strong>
            {onionPow.equix_solve_ms > 0 ? ` (${onionPow.equix_solve_ms.toFixed(0)} ms)` : ""}
          </span>
          <span>
            Flood Throttled:{" "}
            <strong className="text-amber-300">{onionPow.flood_throttled_pct.toFixed(1)}%</strong>
          </span>
          <span>
            Legit Survival:{" "}
            <strong
              className={
                onionPow.legit_survival_pct >= 80
                  ? "text-emerald-300"
                  : onionPow.legit_survival_pct >= 40
                    ? "text-amber-300"
                    : "text-rose-300"
              }
            >
              {onionPow.legit_survival_pct.toFixed(1)}%
            </strong>
          </span>
          <span>
            Legit Latency:{" "}
            <strong
              className={
                onionPow.legit_survival_latency_ms <= 1200 ? "text-emerald-300" : "text-rose-300"
              }
            >
              {onionPow.legit_survival_latency_ms.toFixed(0)} ms
            </strong>
          </span>
        </div>
        {onionPow.tor_verify_config_ok !== null && (
          <span
            className={`text-[9px] ${
              onionPow.tor_verify_config_ok ? "text-emerald-300" : "text-rose-300"
            }`}
          >
            tor --verify-config: {onionPow.tor_verify_config_ok ? "VALID" : "ERR"}
            {onionPow.tor_reload_sent ? " · RELOAD" : ""}
          </span>
        )}
      </div>
    </div>
  );
}
