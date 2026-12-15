import { useCallback, useEffect, useRef, useState } from "react";
import { Pause, Play, RotateCcw, SkipForward, Sparkles, Trophy } from "lucide-react";

export type VivaPresetId = "knockout" | "classic";

export interface VivaStepSpec {
  id: number;
  title: string;
  shortLabel: string;
  description: string;
}

const KNOCKOUT_VIVA_STEPS: VivaStepSpec[] = [
  {
    id: 1,
    title: "Multi-Country Topology & Real Fiber RTT",
    shortLabel: "1. Fiber RTT",
    description: "Build multi-country Tor topology & enforce ~200 km/ms subsea fiber RTT physics",
  },
  {
    id: 2,
    title: "Subsea Cable Cut & Satellite Failover",
    shortLabel: "2. Cable→Sat",
    description: "Sever MAREA transatlantic cable, pan to break & fail over to satellite/alternate corridor",
  },
  {
    id: 3,
    title: "National DPI Censorship & WebTunnel Bypass",
    shortLabel: "3. DPI→WebTunnel",
    description: "Engage Active Probing National DPI firewall & pierce via WebTunnel TLS 1.3 bypass",
  },
  {
    id: 4,
    title: "BGP Prefix Hijack & RPKI/Counter-RAPTOR Deflection",
    shortLabel: "4. BGP→RPKI",
    description: "Launch BGP Prefix Hijack + RAPTOR ACK, then deflect & evacuate via RPKI/Counter-RAPTOR",
  },
  {
    id: 5,
    title: "Onion Service Intro-Point Flood & Equi-X PoW Defense",
    shortLabel: "5. Flood→Equi-X",
    description: "Flood .onion Intro Points, then engage Equi-X PoW (Proposal 327) + Adaptive Circuit Padding",
  },
  {
    id: 6,
    title: "One-Click Wireshark + Jupyter Research Bundle Export",
    shortLabel: "6. Research ZIP",
    description: "Package per-namespace .pcapng, Wireshark profile, telemetry JSON & Jupyter notebook",
  },
];

const CLASSIC_VIVA_STEPS: VivaStepSpec[] = [
  {
    id: 1,
    title: "Multi-Country Topology & Fiber Physics",
    shortLabel: "1. Geo Build",
    description: "Build 12-country topology & enforce ~200 km/ms subsea fiber RTT physics",
  },
  {
    id: 2,
    title: "Subsea Cable Cut & Satellite Failover",
    shortLabel: "2. Cable Cut",
    description: "Sever MAREA transatlantic cable, pan to break & fail over to alternate/LEO",
  },
  {
    id: 3,
    title: "LEO Orbital Shell Toggle & Failover",
    shortLabel: "3. LEO Toggle",
    description: "Toggle LEO shell OFF→ON to show dynamic orbital beam & RTT shift",
  },
  {
    id: 4,
    title: "Live Timing Correlation Attack & Risk Alert",
    shortLabel: "4. Attack VFX",
    description: "Trigger E2E Timing Correlation beam + Jurisdiction Risk Heatmap",
  },
  {
    id: 5,
    title: "S24 Node Isolation + S25 Cover Traffic",
    shortLabel: "5. Defences",
    description: "Deploy S24 containment shield dome + S25 flattened cover-traffic pulses",
  },
  {
    id: 6,
    title: "National DPI Censorship, WebTunnel & Conflux 2×",
    shortLabel: "6. DPI+Conflux",
    description: "Enable Active Probing DPI, pierce via WebTunnel HTTPS & activate Conflux 2×",
  },
];

export interface VivaShowcaseBarProps {
  mutating: boolean;
  onExecuteStep: (stepId: number, preset: VivaPresetId) => Promise<string>;
  onResetShowcase: () => Promise<void>;
}

export function VivaShowcaseBar({
  mutating,
  onExecuteStep,
  onResetShowcase,
}: VivaShowcaseBarProps) {
  const [preset, setPreset] = useState<VivaPresetId>("knockout");
  const [currentStep, setCurrentStep] = useState<number>(0);
  const [autoPlaying, setAutoPlaying] = useState(false);
  const [runningStep, setRunningStep] = useState(false);
  const [statusNote, setStatusNote] = useState<string>(
    "Knockout 5-Minute Viva Showcase ready — click Knockout Viva Mode or any step."
  );
  const autoPlayRef = useRef(false);
  useEffect(() => {
    autoPlayRef.current = autoPlaying;
  }, [autoPlaying]);

  const activeSteps = preset === "knockout" ? KNOCKOUT_VIVA_STEPS : CLASSIC_VIVA_STEPS;

  const runSingleStep = useCallback(
    async (stepId: number, activePreset: VivaPresetId) => {
      setRunningStep(true);
      setCurrentStep(stepId);
      try {
        const msg = await onExecuteStep(stepId, activePreset);
        setStatusNote(msg);
        if (stepId >= 6) {
          setAutoPlaying(false);
        }
      } catch (err) {
        setStatusNote(err instanceof Error ? err.message : `Viva step ${stepId} failed`);
        setAutoPlaying(false);
      } finally {
        setRunningStep(false);
      }
    },
    [onExecuteStep]
  );

  useEffect(() => {
    if (!autoPlaying || runningStep || currentStep >= activeSteps.length) return;
    const delayMs = currentStep === 0 ? 150 : 3200;
    const timer = window.setTimeout(() => {
      if (!autoPlayRef.current) return;
      void runSingleStep(currentStep + 1, preset);
    }, delayMs);
    return () => window.clearTimeout(timer);
  }, [autoPlaying, runningStep, currentStep, activeSteps.length, preset, runSingleStep]);

  const handleSwitchPreset = (nextPreset: VivaPresetId) => {
    setAutoPlaying(false);
    setPreset(nextPreset);
    setCurrentStep(0);
    setStatusNote(
      nextPreset === "knockout"
        ? "Knockout 5-Minute Viva Showcase selected (Phases 14–17 capstone sequence)."
        : "Classic 6-step Geo Viva Showcase selected."
    );
  };

  const handleReset = async () => {
    setAutoPlaying(false);
    setCurrentStep(0);
    setRunningStep(true);
    try {
      await onResetShowcase();
      setStatusNote("Viva Showcase reset to clean Obsidian Monochrome baseline.");
    } finally {
      setRunningStep(false);
    }
  };

  return (
    <div
      data-testid="viva-showcase-bar"
      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-500/40 bg-onyx-panel/95 px-3 py-2 font-mono text-[11px]"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1 font-bold uppercase tracking-wider text-amber-300">
          {preset === "knockout" ? (
            <Trophy className="h-3.5 w-3.5" />
          ) : (
            <Sparkles className="h-3.5 w-3.5" />
          )}
          {preset === "knockout" ? "Knockout Viva Mode" : "Viva Mode"}
        </span>

        {/* Preset Switcher */}
        <div className="inline-flex rounded border border-slate-700 bg-onyx-bg p-0.5 text-[9px]">
          <button
            type="button"
            disabled={mutating || runningStep}
            data-testid="viva-preset-knockout"
            onClick={() => handleSwitchPreset("knockout")}
            className={`rounded px-1.5 py-0.5 font-semibold transition ${
              preset === "knockout"
                ? "bg-amber-900/80 text-amber-100"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Knockout 5-Min
          </button>
          <button
            type="button"
            disabled={mutating || runningStep}
            data-testid="viva-preset-classic"
            onClick={() => handleSwitchPreset("classic")}
            className={`rounded px-1.5 py-0.5 font-semibold transition ${
              preset === "classic"
                ? "bg-cyan-900/80 text-cyan-100"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Classic Geo
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-1">
          {activeSteps.map((step) => {
            const active = currentStep === step.id;
            const done = currentStep > step.id;
            return (
              <button
                key={`${preset}-${step.id}`}
                type="button"
                disabled={mutating || runningStep}
                data-testid={`viva-step-${step.id}`}
                title={`${step.title}: ${step.description}`}
                onClick={() => {
                  setAutoPlaying(false);
                  void runSingleStep(step.id, preset);
                }}
                className={`rounded border px-2 py-0.5 text-[10px] transition disabled:opacity-50 ${
                  active
                    ? "border-amber-400 bg-amber-950/80 font-semibold text-amber-100"
                    : done
                      ? "border-emerald-700/70 bg-emerald-950/50 text-emerald-200"
                      : "border-slate-700 bg-onyx-bg text-slate-300 hover:border-amber-500/60"
                }`}
              >
                {step.shortLabel}
              </button>
            );
          })}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        <span
          data-testid="viva-status-note"
          className="hidden max-w-md truncate text-[10px] text-slate-400 xl:inline"
          title={statusNote}
        >
          {statusNote}
        </span>
        <button
          type="button"
          disabled={mutating || runningStep}
          data-testid="viva-play-toggle"
          onClick={() => {
            if (autoPlaying) {
              setAutoPlaying(false);
            } else {
              if (currentStep >= activeSteps.length) setCurrentStep(0);
              setAutoPlaying(true);
            }
          }}
          className="inline-flex items-center gap-1 rounded border border-amber-500/80 bg-amber-950/75 px-2.5 py-1 text-[10px] font-semibold text-amber-100 hover:bg-amber-900/70 disabled:opacity-50"
        >
          {autoPlaying ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3" />}
          {autoPlaying ? "Pause" : preset === "knockout" ? "Run Knockout Viva" : "Run Viva"}
        </button>
        <button
          type="button"
          disabled={mutating || runningStep || currentStep >= activeSteps.length}
          data-testid="viva-next-step"
          onClick={() => {
            setAutoPlaying(false);
            void runSingleStep(Math.min(activeSteps.length, currentStep + 1), preset);
          }}
          className="inline-flex items-center gap-1 rounded border border-slate-700 bg-onyx-bg px-2 py-1 text-[10px] text-slate-200 hover:border-cyan-500 disabled:opacity-40"
        >
          <SkipForward className="h-3 w-3" />
          Next
        </button>
        <button
          type="button"
          disabled={mutating || runningStep}
          data-testid="viva-reset"
          onClick={() => void handleReset()}
          className="inline-flex items-center gap-1 rounded border border-slate-700 bg-onyx-bg px-2 py-1 text-[10px] text-slate-300 hover:border-rose-500 hover:text-rose-200 disabled:opacity-40"
        >
          <RotateCcw className="h-3 w-3" />
          Reset
        </button>
      </div>
    </div>
  );
}
