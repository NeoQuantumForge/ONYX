import { create } from "zustand";

/**
 * Normalized topology state container (populated by Network Architect in Phase 4
 * and shared with Globe Mode in Phase 5). Remains empty until a topology is loaded.
 */
export interface TopologyNodeSummary {
  id: string;
  name: string;
  kind: string;
  execution: "tor_process" | "lab_host" | "simulated";
}

export interface TopologyLinkSummary {
  id: string;
  a: string;
  b: string;
  kind: "lan" | "wan" | "logical";
}

export interface TopologyStoreState {
  activeTopologyId: string | null;
  activeTopologyName: string | null;
  version: number | null;
  nodes: Record<string, TopologyNodeSummary>;
  links: Record<string, TopologyLinkSummary>;
  reset: () => void;
}

export const useTopologyStore = create<TopologyStoreState>((set) => ({
  activeTopologyId: null,
  activeTopologyName: null,
  version: null,
  nodes: {},
  links: {},
  reset: () =>
    set({
      activeTopologyId: null,
      activeTopologyName: null,
      version: null,
      nodes: {},
      links: {},
    }),
}));
