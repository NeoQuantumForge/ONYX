import { useCallback, useEffect, useRef, useState } from "react";
import {
  ChevronLeft,
  Pause,
  Play,
  Presentation,
  RotateCcw,
  SkipForward,
  Sparkles,
  Trophy,
} from "lucide-react";
import { MASTER_14_VIVA_STAGES } from "./vivaStagesData";

export type VivaPresetId = "master14" | "knockout" | "classic";
export type VivaPlaybackMode = "guided" | "autoplay";
export type VivaPacingSeconds = 15 | 25 | 35;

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
  defaultPreset?: VivaPresetId;
  zenMode?: boolean;
  onToggleZenMode?: () => void;
  onExecuteStep: (stepId: number, preset: VivaPresetId) => Promise<string>;
  onResetShowcase: () => Promise<void>;
  onStageStateChange?: (state: {
    preset: VivaPresetId;
    currentStep: number;
    runningStep: boolean;
    autoPlaying: boolean;
    playbackMode: VivaPlaybackMode;
    pacingSeconds: VivaPacingSeconds;
    progressPct: number;
    remainingSec: number;
    runStep: (stepId: number) => void;
  }) => void;
}

export function VivaShowcaseBar({
  mutating,
  defaultPreset = "knockout",
  zenMode = false,
  onToggleZenMode,
  onExecuteStep,
  onResetShowcase,
  onStageStateChange,
}: VivaShowcaseBarProps) {
  const [preset, setPreset] = useState<VivaPresetId>(defaultPreset);
  const [playbackMode, setPlaybackMode] = useState<VivaPlaybackMode>("guided");
  const [pacingSeconds, setPacingSeconds] = useState<VivaPacingSeconds>(25);
  const [currentStep, setCurrentStep] = useState<number>(0);
  const [autoPlaying, setAutoPlaying] = useState(false);
  const [runningStep, setRunningStep] = useState(false);
  const [elapsedMs, setElapsedMs] = useState(0);
  const [statusNote, setStatusNote] = useState<string>(
    defaultPreset === "master14"
      ? "Master 14-Stage Viva Showcase ready — Guided Mode pauses after each stage, or switch to Auto-Play (15s/25s/35s)."
      : "Knockout 5-Minute Viva Showcase ready — click Knockout Viva Mode or any step."
  );
  const autoPlayRef = useRef(false);
  useEffect(() => {
    autoPlayRef.current = autoPlaying;
  }, [autoPlaying]);

  const activeSteps: VivaStepSpec[] =
    preset === "master14"
      ? MASTER_14_VIVA_STAGES
      : preset === "knockout"
        ? KNOCKOUT_VIVA_STEPS
        : CLASSIC_VIVA_STEPS;

  const delayTargetMs = preset === "master14" ? pacingSeconds * 1000 : 3200;

  const runSingleStep = useCallback(
    async (stepId: number, activePreset: VivaPresetId) => {
      const total = activePreset === "master14" ? MASTER_14_VIVA_STAGES.length : 6;
      setRunningStep(true);
      setCurrentStep(stepId);
      setElapsedMs(0);
      try {
        const msg = await onExecuteStep(stepId, activePreset);
        setStatusNote(msg);
        if (stepId >= total) {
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

  // Smooth progress ticker & auto-advance for Auto-Play Continuous Mode
  useEffect(() => {
    if (!autoPlaying || runningStep || currentStep >= activeSteps.length) return;
    if (currentStep === 0) {
      const timer = window.setTimeout(() => {
        if (!autoPlayRef.current) return;
        void runSingleStep(1, preset);
      }, 150);
      return () => window.clearTimeout(timer);
    }

    const startedAt = Date.now();
    const interval = window.setInterval(() => {
      if (!autoPlayRef.current) return;
      const diff = Date.now() - startedAt;
      if (diff >= delayTargetMs) {
        window.clearInterval(interval);
        setElapsedMs(delayTargetMs);
        void runSingleStep(currentStep + 1, preset);
      } else {
        setElapsedMs(diff);
      }
    }, 250);

    return () => window.clearInterval(interval);
  }, [autoPlaying, runningStep, currentStep, activeSteps.length, preset, delayTargetMs, runSingleStep]);

  const progressPct =
    autoPlaying && currentStep > 0 ? Math.min(100, (elapsedMs / delayTargetMs) * 100) : 0;
  const remainingSec =
    autoPlaying && currentStep > 0
      ? Math.max(0, Math.ceil((delayTargetMs - elapsedMs) / 1000))
      : pacingSeconds;

  const runStepInCurrentPreset = useCallback(
    (stepId: number) => {
      setAutoPlaying(false);
      void runSingleStep(stepId, preset);
    },
    [preset, runSingleStep]
  );

  useEffect(() => {
    onStageStateChange?.({
      preset,
      currentStep,
      runningStep,
      autoPlaying,
      playbackMode,
      pacingSeconds,
      progressPct,
      remainingSec,
      runStep: runStepInCurrentPreset,
    });
  }, [
    onStageStateChange,
    preset,
    currentStep,
    runningStep,
    autoPlaying,
    playbackMode,
    pacingSeconds,
    progressPct,
    remainingSec,
    runStepInCurrentPreset,
  ]);

  const handleSwitchPreset = (nextPreset: VivaPresetId) => {
    setAutoPlaying(false);
    setCurrentStep(0);
    setElapsedMs(0);
    setPreset(nextPreset);
    setStatusNote(
      nextPreset === "master14"
        ? "Master 14-Stage Viva Showcase selected — full infrastructure, agency tradecraft, attack & defence sequence."
        : nextPreset === "knockout"
          ? "Knockout 5-Minute Viva Showcase selected (Phases 14–17 capstone sequence)."
          : "Classic 6-step Geo Viva Showcase selected."
    );
  };

  const handleReset = async () => {
    setAutoPlaying(false);
    setCurrentStep(0);
    setElapsedMs(0);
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
      className="flex flex-col gap-2 rounded-lg border border-amber-500/40 bg-onyx-panel/95 px-3 py-2 font-mono text-[11px]"
    >
      {/* Top Row: Preset Switcher, Mode/Pacing Controls & Actions */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1 font-bold uppercase tracking-wider text-amber-300">
            {preset === "classic" ? (
              <Sparkles className="h-3.5 w-3.5" />
            ) : (
              <Trophy className="h-3.5 w-3.5" />
            )}
            {preset === "master14"
              ? "Master 14-Stage Viva"
              : preset === "knockout"
                ? "Knockout Viva Mode"
                : "Viva Mode"}
          </span>

          {/* Preset Switcher */}
          <div className="inline-flex rounded border border-slate-700 bg-onyx-bg p-0.5 text-[9px]">
            <button
              type="button"
              disabled={mutating || runningStep}
              data-testid="viva-preset-master14"
              onClick={() => handleSwitchPreset("master14")}
              className={`rounded px-1.5 py-0.5 font-semibold transition ${
                preset === "master14"
                  ? "bg-amber-800/90 text-amber-50"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Master 14-Stage
            </button>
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

          {/* Playback Mode Switcher: Guided vs Auto-Play */}
          <div className="inline-flex rounded border border-slate-700 bg-onyx-bg p-0.5 text-[9px]">
            <button
              type="button"
              data-testid="viva-mode-guided"
              onClick={() => {
                setPlaybackMode("guided");
                setAutoPlaying(false);
              }}
              className={`rounded px-1.5 py-0.5 font-semibold ${
                playbackMode === "guided"
                  ? "bg-cyan-900/85 text-cyan-100"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Guided
            </button>
            <button
              type="button"
              data-testid="viva-mode-autoplay"
              onClick={() => setPlaybackMode("autoplay")}
              className={`rounded px-1.5 py-0.5 font-semibold ${
                playbackMode === "autoplay"
                  ? "bg-emerald-900/85 text-emerald-100"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Auto-Play
            </button>
          </div>

          {/* Adjustable Pacing Selector (15s / 25s / 35s) */}
          {preset === "master14" && (
            <div
              data-testid="viva-pacing-selector"
              className="inline-flex items-center gap-0.5 rounded border border-slate-700 bg-onyx-bg p-0.5 text-[9px]"
            >
              <span className="px-1 text-slate-500">Pace:</span>
              {([15, 25, 35] as VivaPacingSeconds[]).map((sec) => (
                <button
                  key={sec}
                  type="button"
                  data-testid={`viva-pace-${sec}s`}
                  onClick={() => setPacingSeconds(sec)}
                  className={`rounded px-1.5 py-0.5 font-semibold ${
                    pacingSeconds === sec
                      ? "bg-amber-900/80 text-amber-100"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {sec}s
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Action Buttons */}
        <div className="flex flex-wrap items-center gap-1.5">
          <span
            data-testid="viva-status-note"
            className="hidden max-w-sm truncate text-[10px] text-slate-400 2xl:inline"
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
                setPlaybackMode("autoplay");
                if (currentStep >= activeSteps.length) setCurrentStep(0);
                setAutoPlaying(true);
              }
            }}
            className="inline-flex items-center gap-1 rounded border border-amber-500/80 bg-amber-950/75 px-2.5 py-1 text-[10px] font-semibold text-amber-100 hover:bg-amber-900/70 disabled:opacity-50"
          >
            {autoPlaying ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3" />}
            {autoPlaying
              ? `Pause (${remainingSec}s)`
              : preset === "master14"
                ? "Auto-Play 14 Stages"
                : preset === "knockout"
                  ? "Run Knockout Viva"
                  : "Run Viva"}
          </button>
          <button
            type="button"
            disabled={mutating || runningStep || currentStep <= 1}
            data-testid="viva-prev-step"
            onClick={() => {
              setAutoPlaying(false);
              void runSingleStep(Math.max(1, currentStep - 1), preset);
            }}
            className="inline-flex items-center gap-0.5 rounded border border-slate-700 bg-onyx-bg px-2 py-1 text-[10px] text-slate-200 hover:border-cyan-500 disabled:opacity-40"
          >
            <ChevronLeft className="h-3 w-3" />
            Prev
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
          {onToggleZenMode && (
            <button
              type="button"
              data-testid="viva-zen-toggle"
              onClick={onToggleZenMode}
              className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-[10px] font-semibold ${
                zenMode
                  ? "border-amber-400 bg-amber-900/80 text-amber-100"
                  : "border-slate-700 bg-onyx-bg text-slate-300 hover:border-amber-400"
              }`}
            >
              <Presentation className="h-3 w-3" />
              {zenMode ? "Exit Zen (P)" : "Zen (P)"}
            </button>
          )}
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

      {/* Stage Pills Row */}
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
                  ? "border-amber-400 bg-amber-950/85 font-semibold text-amber-100 ring-1 ring-amber-400/50"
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
  );
}
