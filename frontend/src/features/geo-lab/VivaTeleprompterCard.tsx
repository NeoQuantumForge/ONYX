import { useState } from "react";
import {
  ArrowDown,
  ArrowRight,
  ArrowUp,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Cpu,
  GraduationCap,
  Mic,
  Presentation,
  RotateCcw,
} from "lucide-react";
import type { MasterVivaStageSpec } from "./vivaStagesData";

export interface TelemetryDeltaMetric {
  label: string;
  before: string;
  after: string;
  direction: "up" | "down" | "neutral";
  tone: "good" | "bad" | "info";
}

export interface VivaTeleprompterCardProps {
  stage: MasterVivaStageSpec;
  totalStages: number;
  running: boolean;
  autoPlaying: boolean;
  progressPct: number;
  remainingSec: number;
  deltas: TelemetryDeltaMetric[];
  zenMode: boolean;
  onToggleZenMode: () => void;
  onPrevStage: () => void;
  onReplayStage: () => void;
  onNextStage: () => void;
}

export function VivaTeleprompterCard({
  stage,
  totalStages,
  running,
  autoPlaying,
  progressPct,
  remainingSec,
  deltas,
  zenMode,
  onToggleZenMode,
  onPrevStage,
  onReplayStage,
  onNextStage,
}: VivaTeleprompterCardProps) {
  const [qaOpen, setQaOpen] = useState(false);

  return (
    <section
      data-testid="viva-teleprompter-card"
      aria-label="Live Teleprompter and Teacher Explainer Card"
      className="rounded-xl border border-amber-500/45 bg-onyx-panel/95 p-4 shadow-xl shadow-black/40"
    >
      {/* Header Row */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded bg-amber-500/20 px-2 py-0.5 font-mono text-xs font-bold uppercase tracking-wider text-amber-300 ring-1 ring-amber-500/50">
            Stage {stage.id} / {totalStages}
          </span>
          <h2 className="text-base font-bold tracking-tight text-slate-50 sm:text-lg">
            {stage.title}
          </h2>
          {running && (
            <span className="rounded bg-cyan-950 px-2 py-0.5 font-mono text-[10px] text-cyan-300">
              Executing live…
            </span>
          )}
        </div>

        {/* Stage Navigation & Zen Toggle */}
        <div className="flex flex-wrap items-center gap-1.5 font-mono text-[11px]">
          <button
            type="button"
            disabled={running || stage.id <= 1}
            data-testid="teleprompter-prev-stage"
            onClick={onPrevStage}
            className="inline-flex items-center gap-1 rounded border border-slate-700 bg-onyx-bg px-2.5 py-1 text-slate-200 hover:border-cyan-500 disabled:opacity-40"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
            Prev Stage
          </button>
          <button
            type="button"
            disabled={running}
            data-testid="teleprompter-replay-stage"
            onClick={onReplayStage}
            className="inline-flex items-center gap-1 rounded border border-slate-700 bg-onyx-bg px-2.5 py-1 text-slate-200 hover:border-amber-400 disabled:opacity-40"
          >
            <RotateCcw className="h-3 w-3" />
            Replay Stage
          </button>
          <button
            type="button"
            disabled={running || stage.id >= totalStages}
            data-testid="teleprompter-next-stage"
            onClick={onNextStage}
            className="inline-flex items-center gap-1 rounded border border-amber-500/75 bg-amber-950/70 px-2.5 py-1 font-semibold text-amber-100 hover:bg-amber-900/70 disabled:opacity-40"
          >
            Next Stage
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            data-testid="teleprompter-zen-btn"
            onClick={onToggleZenMode}
            className={`inline-flex items-center gap-1 rounded border px-2.5 py-1 font-semibold ${
              zenMode
                ? "border-amber-400 bg-amber-900/80 text-amber-100"
                : "border-slate-700 bg-onyx-bg text-slate-300 hover:border-amber-500"
            }`}
          >
            <Presentation className="h-3.5 w-3.5" />
            {zenMode ? "Exit Zen (P)" : "Zen Mode (P)"}
          </button>
        </div>
      </div>

      {/* Auto-Play Pacing Progress Bar */}
      {autoPlaying && (
        <div className="mt-2.5 space-y-1">
          <div className="flex items-center justify-between font-mono text-[10px] text-amber-300">
            <span>Auto-Play Continuous Mode — advancing automatically</span>
            <span>{remainingSec}s remaining</span>
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
            <div
              data-testid="viva-progress-bar"
              className="h-full rounded-full bg-gradient-to-r from-cyan-400 via-amber-400 to-emerald-400 transition-all duration-300"
              style={{ width: `${Math.min(100, Math.max(0, progressPct))}%` }}
            />
          </div>
        </div>
      )}

      <div className="mt-3 grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
        {/* 1. WHAT TO SAY OUT LOUD */}
        <div
          data-testid="teleprompter-script"
          className="rounded-lg border border-slate-700/80 bg-onyx-bg/90 p-3.5"
        >
          <div className="mb-2 flex items-center gap-1.5 font-mono text-[11px] font-bold uppercase tracking-wider text-amber-300">
            <Mic className="h-3.5 w-3.5" />
            [WHAT TO SAY OUT LOUD]
          </div>
          <div className="space-y-2 text-[15px] leading-relaxed text-slate-100 sm:text-base">
            {stage.sayOutLoud.map((sentence, idx) => (
              <p key={idx}>{sentence}</p>
            ))}
          </div>
        </div>

        {/* Right Stack: 2. BEFORE vs AFTER TELEMETRY DELTA + 3. UNDER THE HOOD */}
        <div className="flex flex-col gap-3">
          {/* 2. BEFORE vs AFTER TELEMETRY DELTA */}
          <div
            data-testid="teleprompter-telemetry-deltas"
            className="rounded-lg border border-slate-800 bg-onyx-bg/90 p-3"
          >
            <div className="mb-2 font-mono text-[10px] font-bold uppercase tracking-wider text-cyan-300">
              [BEFORE vs. AFTER TELEMETRY DELTA]
            </div>
            <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
              {deltas.map((d) => {
                const toneCls =
                  d.tone === "good"
                    ? "border-emerald-700/70 bg-emerald-950/40 text-emerald-200"
                    : d.tone === "bad"
                      ? "border-rose-700/70 bg-rose-950/45 text-rose-200"
                      : "border-cyan-800/70 bg-cyan-950/35 text-cyan-200";
                return (
                  <div
                    key={d.label}
                    className={`rounded border px-2.5 py-1.5 font-mono ${toneCls}`}
                  >
                    <div className="text-[9px] uppercase tracking-wider opacity-80">
                      {d.label}
                    </div>
                    <div className="mt-0.5 flex items-center gap-1.5 text-xs font-bold">
                      <span className="opacity-75">{d.before}</span>
                      {d.direction === "up" ? (
                        <ArrowUp className="h-3.5 w-3.5 shrink-0" />
                      ) : d.direction === "down" ? (
                        <ArrowDown className="h-3.5 w-3.5 shrink-0" />
                      ) : (
                        <ArrowRight className="h-3.5 w-3.5 shrink-0" />
                      )}
                      <span>{d.after}</span>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* 3. UNDER THE HOOD */}
          <div
            data-testid="teleprompter-under-the-hood"
            className="rounded-lg border border-slate-800 bg-onyx-bg/90 p-3"
          >
            <div className="mb-1.5 flex items-center gap-1.5 font-mono text-[10px] font-bold uppercase tracking-wider text-indigo-300">
              <Cpu className="h-3.5 w-3.5" />
              [UNDER THE HOOD]
            </div>
            <ul className="space-y-1 font-mono text-[11px] leading-snug text-slate-300">
              {stage.underTheHood.map((bullet, idx) => (
                <li key={idx} className="flex items-start gap-1.5">
                  <span className="mt-0.5 text-cyan-400">▸</span>
                  <span>{bullet}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>

      {/* 4. LIKELY PROFESSOR QUESTION & ANSWER (Collapsible Drawer) */}
      <div className="mt-3 rounded-lg border border-purple-700/50 bg-purple-950/20">
        <button
          type="button"
          data-testid="teleprompter-qa-toggle"
          aria-expanded={qaOpen}
          onClick={() => setQaOpen((v) => !v)}
          className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left font-mono text-xs font-semibold text-purple-200 hover:bg-purple-950/35"
        >
          <span className="inline-flex items-center gap-1.5">
            <GraduationCap className="h-4 w-4 text-purple-300" />
            <span>[LIKELY PROFESSOR QUESTION &amp; ANSWER] — {stage.professorQuestion}</span>
          </span>
          {qaOpen ? (
            <ChevronUp className="h-4 w-4 shrink-0" />
          ) : (
            <ChevronDown className="h-4 w-4 shrink-0" />
          )}
        </button>
        {qaOpen && (
          <div
            data-testid="teleprompter-qa-answer"
            className="border-t border-purple-800/40 px-3.5 py-2.5 text-sm leading-relaxed text-slate-200"
          >
            <strong className="font-mono text-xs uppercase text-emerald-300">Answer: </strong>
            {stage.professorAnswer}
          </div>
        )}
      </div>
    </section>
  );
}
