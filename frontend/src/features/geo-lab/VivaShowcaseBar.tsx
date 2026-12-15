import { useCallback, useEffect, useRef, useState } from "react";
import { Pause, Play, RotateCcw, SkipForward, Sparkles } from "lucide-react";

export interface VivaStepSpec {
  id: number;
  title: string;
  shortLabel: string;
  description: string;
}

const VIVA_STEPS: VivaStepSpec[] = [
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
  onExecuteStep: (stepId: number) => Promise<string>;
  onResetShowcase: () => Promise<void>;
}

export function VivaShowcaseBar({
  mutating,
  onExecuteStep,
  onResetShowcase,
}: VivaShowcaseBarProps) {
  const [currentStep, setCurrentStep] = useState<number>(0);
  const [autoPlaying, setAutoPlaying] = useState(false);
  const [runningStep, setRunningStep] = useState(false);
  const [statusNote, setStatusNote] = useState<string>(
    "Deterministic 6-step Viva Showcase ready — click Run Viva or any step."
  );
  const autoPlayRef = useRef(false);
  useEffect(() => {
    autoPlayRef.current = autoPlaying;
  }, [autoPlaying]);

  const runSingleStep = useCallback(
    async (stepId: number) => {
      setRunningStep(true);
      setCurrentStep(stepId);
      try {
        const msg = await onExecuteStep(stepId);
        setStatusNote(msg);
        if (stepId >= VIVA_STEPS.length) {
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
    if (!autoPlaying || runningStep || currentStep >= VIVA_STEPS.length) return;
    const delayMs = currentStep === 0 ? 150 : 3200;
    const timer = window.setTimeout(() => {
      if (!autoPlayRef.current) return;
      void runSingleStep(currentStep + 1);
    }, delayMs);
    return () => window.clearTimeout(timer);
  }, [autoPlaying, runningStep, currentStep, runSingleStep]);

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
          <Sparkles className="h-3.5 w-3.5" />
          Viva Mode
        </span>
        <div className="flex flex-wrap items-center gap-1">
          {VIVA_STEPS.map((step) => {
            const active = currentStep === step.id;
            const done = currentStep > step.id;
            return (
              <button
                key={step.id}
                type="button"
                disabled={mutating || runningStep}
                data-testid={`viva-step-${step.id}`}
                title={`${step.title}: ${step.description}`}
                onClick={() => {
                  setAutoPlaying(false);
                  void runSingleStep(step.id);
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
              if (currentStep >= VIVA_STEPS.length) setCurrentStep(0);
              setAutoPlaying(true);
            }
          }}
          className="inline-flex items-center gap-1 rounded border border-amber-500/80 bg-amber-950/75 px-2.5 py-1 text-[10px] font-semibold text-amber-100 hover:bg-amber-900/70 disabled:opacity-50"
        >
          {autoPlaying ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3" />}
          {autoPlaying ? "Pause" : "Run Viva"}
        </button>
        <button
          type="button"
          disabled={mutating || runningStep || currentStep >= VIVA_STEPS.length}
          data-testid="viva-next-step"
          onClick={() => {
            setAutoPlaying(false);
            void runSingleStep(Math.min(VIVA_STEPS.length, currentStep + 1));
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
