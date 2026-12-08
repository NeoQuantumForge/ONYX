import { create } from "zustand";

/**
 * Experiment execution state store (populated by Experiment Management in Phase 12).
 */
export interface ExperimentStoreState {
  activeExperimentId: string | null;
  activeExperimentName: string | null;
  activeRunId: string | null;
  activePhase: string | null;
  reset: () => void;
}

export const useExperimentStore = create<ExperimentStoreState>((set) => ({
  activeExperimentId: null,
  activeExperimentName: null,
  activeRunId: null,
  activePhase: null,
  reset: () =>
    set({
      activeExperimentId: null,
      activeExperimentName: null,
      activeRunId: null,
      activePhase: null,
    }),
}));
