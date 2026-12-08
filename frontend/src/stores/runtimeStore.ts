import { create } from "zustand";
import type { NodeRuntimeStatus } from "../types/api";

/**
 * Live deployment & Tor runtime projection store (populated in Phases 6–8).
 * Never stores synthetic placeholder values when no deployment is active.
 */
export interface NodeRuntimeRecord {
  nodeId: string;
  status: NodeRuntimeStatus;
  pid: number | null;
  torFingerprint: string | null;
  simulatedCompromise: boolean;
}

export interface RuntimeStoreState {
  activeDeploymentId: string | null;
  nodeRuntime: Record<string, NodeRuntimeRecord>;
  activeCircuitCount: number | null;
  activeCaptureCount: number | null;
  reset: () => void;
}

export const useRuntimeStore = create<RuntimeStoreState>((set) => ({
  activeDeploymentId: null,
  nodeRuntime: {},
  activeCircuitCount: null,
  activeCaptureCount: null,
  reset: () =>
    set({
      activeDeploymentId: null,
      nodeRuntime: {},
      activeCircuitCount: null,
      activeCaptureCount: null,
    }),
}));
