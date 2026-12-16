import { create } from "zustand";
import type { EventEnvelope, RunPlaybackResponse } from "../types/api";

/**
 * Experiment execution and recorded timeline playback store (Phase 12).
 */
export interface ExperimentStoreState {
  activeExperimentId: string | null;
  activeExperimentName: string | null;
  activeRunId: string | null;
  activePhase: string | null;
  playback: RunPlaybackResponse | null;
  playbackTimeMs: number;
  playbackPlaying: boolean;
  setActiveExperiment: (id: string | null, name: string | null) => void;
  setActiveRun: (runId: string | null, phase: string | null) => void;
  setPlayback: (pb: RunPlaybackResponse | null) => void;
  setPlaybackTimeMs: (tMs: number) => void;
  setPlaybackPlaying: (playing: boolean) => void;
  applyExperimentEvent: (event: EventEnvelope) => void;
  reset: () => void;
}

export const useExperimentStore = create<ExperimentStoreState>((set) => ({
  activeExperimentId: null,
  activeExperimentName: null,
  activeRunId: null,
  activePhase: null,
  playback: null,
  playbackTimeMs: 0,
  playbackPlaying: false,
  setActiveExperiment: (id, name) => set({ activeExperimentId: id, activeExperimentName: name }),
  setActiveRun: (runId, phase) => set({ activeRunId: runId, activePhase: phase }),
  setPlayback: (pb) => set({ playback: pb, playbackTimeMs: 0, playbackPlaying: false }),
  setPlaybackTimeMs: (tMs) => set({ playbackTimeMs: tMs }),
  setPlaybackPlaying: (playing) => set({ playbackPlaying: playing }),
  applyExperimentEvent: (event) => {
    if (!event.event_type.startsWith("experiment.")) return;
    const payload = (event.payload ?? {}) as Record<string, unknown>;
    const expId = event.experiment_id ?? (typeof payload.experiment_id === "string" ? payload.experiment_id : null);
    const runId = event.run_id ?? (typeof payload.run_id === "string" ? payload.run_id : null);
    const phase = event.phase ?? (typeof payload.phase === "string" ? payload.phase : null);
    const expName = typeof payload.experiment_name === "string" ? payload.experiment_name : null;
    set((state) => ({
      activeExperimentId: expId ?? state.activeExperimentId,
      activeExperimentName: expName ?? state.activeExperimentName,
      activeRunId: runId ?? state.activeRunId,
      activePhase:
        event.event_type === "experiment.run_completed" || event.event_type === "experiment.run_failed"
          ? event.event_type === "experiment.run_completed"
            ? "completed"
            : "failed"
          : (phase ?? state.activePhase),
    }));
  },
  reset: () =>
    set({
      activeExperimentId: null,
      activeExperimentName: null,
      activeRunId: null,
      activePhase: null,
      playback: null,
      playbackTimeMs: 0,
      playbackPlaying: false,
    }),
}));
