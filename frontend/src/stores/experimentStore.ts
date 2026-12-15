import { create } from "zustand";
import type { RunPlaybackResponse } from "../types/api";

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
