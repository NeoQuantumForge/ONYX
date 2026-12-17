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
  | { kind: "node"; nodeId: string }
  | { kind: "link"; linkId: string }
  | { kind: "country"; countryCode: string }
  | { kind: "circuit"; circuitId: string };

export type ExperimentBuilderTab = "builder" | "runs" | "comparisons" | "catalogue";

export interface DeepLinkContext {
  nodeId?: string | null;
  linkId?: string | null;
  countryCode?: string | null;
  circuitId?: string | null;
  cableId?: string | null;
  satelliteId?: string | null;
  scenarioId?: string | null;
  experimentTab?: ExperimentBuilderTab;
  openDossier?: boolean;
}

export interface PanicFeedback {
  status: string;
  stoppedJobs: number;
  eventSeq: number;
  at: string;
}

export type MiniGlobeDock = "bottom-right" | "bottom-left" | "top-right" | "floating";
export type MiniGlobeSize = "compact" | "expanded";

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
  selectedCountryCode: string | null;
  countryDossierOpen: boolean;
  selectedCircuitId: string | null;
  selectedCableId: string | null;
  selectedSatelliteId: string | null;
  selectedScenarioId: string | null;
  experimentTab: ExperimentBuilderTab;
  panicFeedback: PanicFeedback | null;
  // Phase 15: Persistent PiP Mini-Globe & Split-View Mode
  miniGlobeOpen: boolean;
  globeSplitView: boolean;
  miniGlobeDock: MiniGlobeDock;
  miniGlobePosition: { x: number; y: number } | null;
  miniGlobeSize: MiniGlobeSize;
  // Phase 18: Zen Presentation Mode (hides sidebar & debug clutter during live Viva demo)
  zenPresentationMode: boolean;

  setActiveSection: (section: SectionId) => void;
  setWsStatus: (status: WsConnectionState, reconnectAttempt?: number) => void;
  recordPong: (serverTime: string) => void;
  setAuthModalOpen: (open: boolean) => void;
  setInspectorOpen: (open: boolean) => void;
  setBottomDrawerOpen: (open: boolean) => void;
  selectInspection: (target: InspectorTarget | null, openPanel?: boolean) => void;
  setSelectedNodeId: (nodeId: string | null) => void;
  setSelectedCountryCode: (countryCode: string | null) => void;
  openCountryDossier: (countryCode: string) => void;
  closeCountryDossier: () => void;
  setSelectedCircuitId: (circuitId: string | null) => void;
  setSelectedCableId: (cableId: string | null) => void;
  setSelectedSatelliteId: (satelliteId: string | null) => void;
  setSelectedScenarioId: (scenarioId: string | null) => void;
  setExperimentTab: (tab: ExperimentBuilderTab) => void;
  navigateWithContext: (section: SectionId, ctx?: DeepLinkContext) => void;
  setPanicFeedback: (feedback: PanicFeedback | null) => void;
  setMiniGlobeOpen: (open: boolean) => void;
  toggleMiniGlobe: () => void;
  setGlobeSplitView: (open: boolean) => void;
  toggleGlobeSplitView: () => void;
  setMiniGlobeDock: (dock: MiniGlobeDock) => void;
  setMiniGlobePosition: (pos: { x: number; y: number } | null) => void;
  setMiniGlobeSize: (size: MiniGlobeSize) => void;
  setZenPresentationMode: (enabled: boolean) => void;
  toggleZenPresentationMode: () => void;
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
  selectedCountryCode: null,
  countryDossierOpen: false,
  selectedCircuitId: null,
  selectedCableId: null,
  selectedSatelliteId: null,
  selectedScenarioId: null,
  experimentTab: "catalogue",
  panicFeedback: null,
  miniGlobeOpen: false,
  globeSplitView: false,
  miniGlobeDock: "bottom-right",
  miniGlobePosition: null,
  miniGlobeSize: "compact",
  zenPresentationMode: false,

  setActiveSection: (section) => {
    writeSectionHash(section);
    set((state) => ({
      activeSection: section,
      // Keep Split-View off when explicitly navigating to Full Globe Mode
      globeSplitView: section === "globe-mode" ? false : state.globeSplitView,
    }));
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

  setSelectedCountryCode: (countryCode) =>
    set((state) => ({
      selectedCountryCode: countryCode ? countryCode.toUpperCase() : null,
      countryDossierOpen: countryCode ? state.countryDossierOpen : false,
    })),

  openCountryDossier: (countryCode) =>
    set({
      selectedCountryCode: countryCode.toUpperCase(),
      countryDossierOpen: true,
    }),

  closeCountryDossier: () => set({ countryDossierOpen: false }),

  setSelectedCircuitId: (circuitId) => set({ selectedCircuitId: circuitId }),

  setSelectedCableId: (cableId) => set({ selectedCableId: cableId }),

  setSelectedSatelliteId: (satelliteId) => set({ selectedSatelliteId: satelliteId }),

  setSelectedScenarioId: (scenarioId) => set({ selectedScenarioId: scenarioId }),

  setExperimentTab: (experimentTab) => set({ experimentTab }),

  navigateWithContext: (section, ctx) => {
    writeSectionHash(section);
    set((state) => ({
      activeSection: section,
      globeSplitView: section === "globe-mode" ? false : state.globeSplitView,
      selectedNodeId: ctx && "nodeId" in ctx ? (ctx.nodeId ?? null) : state.selectedNodeId,
      selectedCountryCode:
        ctx && "countryCode" in ctx
          ? ctx.countryCode
            ? ctx.countryCode.toUpperCase()
            : null
          : state.selectedCountryCode,
      countryDossierOpen:
        ctx?.openDossier !== undefined ? ctx.openDossier : state.countryDossierOpen,
      selectedCircuitId:
        ctx && "circuitId" in ctx ? (ctx.circuitId ?? null) : state.selectedCircuitId,
      selectedCableId:
        ctx && "cableId" in ctx ? (ctx.cableId ?? null) : state.selectedCableId,
      selectedSatelliteId:
        ctx && "satelliteId" in ctx ? (ctx.satelliteId ?? null) : state.selectedSatelliteId,
      selectedScenarioId:
        ctx && "scenarioId" in ctx ? (ctx.scenarioId ?? null) : state.selectedScenarioId,
      experimentTab: ctx?.experimentTab ?? state.experimentTab,
    }));
  },

  setPanicFeedback: (feedback) => set({ panicFeedback: feedback }),

  setMiniGlobeOpen: (open) =>
    set((state) => ({
      miniGlobeOpen: open,
      globeSplitView: open ? false : state.globeSplitView,
    })),

  toggleMiniGlobe: () =>
    set((state) => {
      const next = !state.miniGlobeOpen;
      return {
        miniGlobeOpen: next,
        globeSplitView: next ? false : state.globeSplitView,
      };
    }),

  setGlobeSplitView: (open) =>
    set((state) => ({
      globeSplitView: open,
      miniGlobeOpen: open ? false : state.miniGlobeOpen,
    })),

  toggleGlobeSplitView: () =>
    set((state) => {
      const next = !state.globeSplitView;
      return {
        globeSplitView: next,
        miniGlobeOpen: next ? false : state.miniGlobeOpen,
      };
    }),

  setMiniGlobeDock: (dock) =>
    set({
      miniGlobeDock: dock,
      miniGlobePosition: dock === "floating" ? { x: 24, y: 80 } : null,
    }),

  setMiniGlobePosition: (pos) =>
    set({
      miniGlobePosition: pos,
      miniGlobeDock: pos ? "floating" : "bottom-right",
    }),

  setMiniGlobeSize: (size) => set({ miniGlobeSize: size }),
  setZenPresentationMode: (zenPresentationMode) =>
    set((state) => ({
      zenPresentationMode,
      inspectorOpen: zenPresentationMode ? false : state.inspectorOpen,
      bottomDrawerOpen: zenPresentationMode ? false : state.bottomDrawerOpen,
    })),
  toggleZenPresentationMode: () =>
    set((state) => {
      const next = !state.zenPresentationMode;
      return {
        zenPresentationMode: next,
        inspectorOpen: next ? false : state.inspectorOpen,
        bottomDrawerOpen: next ? false : state.bottomDrawerOpen,
      };
    }),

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
      selectedCountryCode: null,
      countryDossierOpen: false,
      selectedCircuitId: null,
      selectedCableId: null,
      selectedSatelliteId: null,
      selectedScenarioId: null,
      experimentTab: "catalogue",
      panicFeedback: null,
      miniGlobeOpen: false,
      globeSplitView: false,
      miniGlobeDock: "bottom-right",
      miniGlobePosition: null,
      miniGlobeSize: "compact",
      zenPresentationMode: false,
    }),
}));
