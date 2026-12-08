import { create } from "zustand";
import { NAV_SECTIONS } from "../components/navigation";
import type { EventEnvelope, FeatureCapability, SectionId, ToolProbe } from "../types/api";

function readInitialSectionFromHash(): SectionId {
  if (typeof window === "undefined") return "overview";
  const raw = window.location.hash.replace(/^#/, "").trim();
  const match = NAV_SECTIONS.find((s) => s.id === raw);
  return match ? match.id : "overview";
}

function writeSectionHash(section: SectionId): void {
  if (typeof window === "undefined" || !window.history?.replaceState) return;
  try {
    const targetHash = `#${section}`;
    if (window.location.hash !== targetHash) {
      window.history.replaceState(null, "", targetHash);
    }
  } catch {
    // ignore in restricted environments
  }
}

export type WsConnectionState = "connecting" | "connected" | "reconnecting" | "disconnected";

export type InspectorTarget =
  | { kind: "event"; event: EventEnvelope }
  | { kind: "capability"; feature: FeatureCapability }
  | { kind: "tool"; tool: ToolProbe }
  | { kind: "node"; nodeId: string };

export interface PanicFeedback {
  status: string;
  stoppedJobs: number;
  eventSeq: number;
  at: string;
}

export interface UiStoreState {
  activeSection: SectionId;
  wsStatus: WsConnectionState;
  wsReconnectAttempt: number;
  disconnectedSince: string | null;
  lastPongAt: string | null;
  authModalOpen: boolean;
  inspectorOpen: boolean;
  bottomDrawerOpen: boolean;
  selectedInspection: InspectorTarget | null;
  selectedNodeId: string | null;
  panicFeedback: PanicFeedback | null;

  setActiveSection: (section: SectionId) => void;
  setWsStatus: (status: WsConnectionState, reconnectAttempt?: number) => void;
  recordPong: (serverTime: string) => void;
  setAuthModalOpen: (open: boolean) => void;
  setInspectorOpen: (open: boolean) => void;
  setBottomDrawerOpen: (open: boolean) => void;
  selectInspection: (target: InspectorTarget | null, openPanel?: boolean) => void;
  setSelectedNodeId: (nodeId: string | null) => void;
  setPanicFeedback: (feedback: PanicFeedback | null) => void;
  reset: () => void;
}

export const useUiStore = create<UiStoreState>((set) => ({
  activeSection: readInitialSectionFromHash(),
  wsStatus: "disconnected",
  wsReconnectAttempt: 0,
  disconnectedSince: null,
  lastPongAt: null,
  authModalOpen: false,
  inspectorOpen: false,
  bottomDrawerOpen: false,
  selectedInspection: null,
  selectedNodeId: null,
  panicFeedback: null,

  setActiveSection: (section) => {
    writeSectionHash(section);
    set({ activeSection: section });
  },

  setWsStatus: (status, reconnectAttempt) =>
    set((state) => {
      const nextAttempt =
        reconnectAttempt !== undefined
          ? reconnectAttempt
          : status === "connected"
            ? 0
            : state.wsReconnectAttempt;
      let disconnectedSince = state.disconnectedSince;
      if (status === "connected") {
        disconnectedSince = null;
      } else if (
        (status === "disconnected" || status === "reconnecting") &&
        disconnectedSince === null
      ) {
        disconnectedSince = new Date().toISOString();
      }
      return {
        wsStatus: status,
        wsReconnectAttempt: nextAttempt,
        disconnectedSince,
      };
    }),

  recordPong: (serverTime) => set({ lastPongAt: serverTime }),
  setAuthModalOpen: (open) => set({ authModalOpen: open }),
  setInspectorOpen: (open) => set({ inspectorOpen: open }),
  setBottomDrawerOpen: (open) => set({ bottomDrawerOpen: open }),

  selectInspection: (target, openPanel = true) =>
    set((state) => ({
      selectedInspection: target,
      selectedNodeId: target?.kind === "node" ? target.nodeId : state.selectedNodeId,
      inspectorOpen: target ? (openPanel ? true : state.inspectorOpen) : state.inspectorOpen,
    })),

  setSelectedNodeId: (nodeId) =>
    set({
      selectedNodeId: nodeId,
      selectedInspection: nodeId ? { kind: "node", nodeId } : null,
    }),

  setPanicFeedback: (feedback) => set({ panicFeedback: feedback }),

  reset: () =>
    set({
      activeSection: "overview",
      wsStatus: "disconnected",
      wsReconnectAttempt: 0,
      disconnectedSince: null,
      lastPongAt: null,
      authModalOpen: false,
      inspectorOpen: false,
      bottomDrawerOpen: false,
      selectedInspection: null,
      selectedNodeId: null,
      panicFeedback: null,
    }),
}));
