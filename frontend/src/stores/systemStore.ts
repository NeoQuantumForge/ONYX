import { create } from "zustand";
import { onyxApi } from "../services/api";
import type {
  AuthStatusResponse,
  CapabilityReport,
  DiagnosticsSnapshot,
  EnvironmentSnapshot,
  EventEnvelope,
  HealthResponse,
  PanicResponse,
  ResourceProfile,
  ResourceSnapshot,
} from "../types/api";
import { useEventStore } from "./eventStore";
import { useMetricsStore } from "./metricsStore";
import { useUiStore } from "./uiStore";

export interface SystemStoreState {
  auth: AuthStatusResponse | null;
  health: HealthResponse | null;
  capabilities: CapabilityReport | null;
  resources: ResourceSnapshot | null;
  environment: EnvironmentSnapshot | null;
  diagnostics: DiagnosticsSnapshot | null;
  loadingInitial: boolean;
  errorBanner: string | null;
  lastSnapshotAt: string | null;

  setErrorBanner: (message: string | null) => void;
  loadFullSnapshot: () => Promise<number>;
  applySystemEvent: (event: EventEnvelope) => void;
  updateLiveResources: (patch: {
    cpuPercent?: number | null;
    ramAvailableBytes?: number | null;
  }) => void;
  unlockWithToken: (token: string) => Promise<void>;
  rotateBootstrapToken: () => Promise<string>;
  logoutSession: () => Promise<void>;
  switchProfile: (profile: ResourceProfile) => Promise<void>;
  triggerEmergencyStop: (reason?: string) => Promise<PanicResponse>;
  reset: () => void;
}

export const useSystemStore = create<SystemStoreState>((set) => ({
  auth: null,
  health: null,
  capabilities: null,
  resources: null,
  environment: null,
  diagnostics: null,
  loadingInitial: true,
  errorBanner: null,
  lastSnapshotAt: null,

  setErrorBanner: (message) => set({ errorBanner: message }),

  loadFullSnapshot: async () => {
    try {
      // Check URL hash `#token=...` for one-step startup exchange
      if (typeof window !== "undefined" && window.location.hash.startsWith("#token=")) {
        const hashToken = decodeURIComponent(window.location.hash.slice("#token=".length));
        window.history.replaceState(null, "", window.location.pathname + window.location.search);
        if (hashToken) {
          await onyxApi.exchangeToken(hashToken);
        }
      }

      const [auth, health, capabilities, resources, environment, diagnostics, eventsRes] =
        await Promise.all([
          onyxApi.getAuthStatus(),
          onyxApi.getHealth(),
          onyxApi.getCapabilities(),
          onyxApi.getResources(),
          onyxApi.getEnvironment(),
          onyxApi.getDiagnostics(),
          onyxApi.getEvents({ limit: 150 }),
        ]);

      const cursor = Math.max(
        health.as_of_seq,
        capabilities.as_of_seq,
        resources.as_of_seq,
        eventsRes.as_of_seq
      );

      useEventStore.getState().ingestEvents(eventsRes.events, cursor);
      useMetricsStore.getState().seedFromResourceSnapshot(resources);

      set({
        auth,
        health,
        capabilities,
        resources,
        environment,
        diagnostics,
        loadingInitial: false,
        errorBanner: null,
        lastSnapshotAt: new Date().toISOString(),
      });
      return Math.max(useEventStore.getState().lastSeq, cursor);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to reach ONYX backend";
      set({ loadingInitial: false, errorBanner: msg });
      return useEventStore.getState().lastSeq;
    }
  },

  applySystemEvent: (event) => {
    set((state) => {
      if (!state.health) return state;
      let nextProfile = state.health.active_profile;
      if (
        event.event_type === "system.profile_changed" &&
        typeof event.payload.new_profile === "string"
      ) {
        nextProfile = event.payload.new_profile as ResourceProfile;
      }
      return {
        health: {
          ...state.health,
          active_profile: nextProfile,
          as_of_seq: Math.max(state.health.as_of_seq, event.seq),
        },
      };
    });
  },

  updateLiveResources: ({ cpuPercent, ramAvailableBytes }) => {
    set((state) => {
      if (!state.resources) return state;
      let updated = state.resources;
      if (typeof cpuPercent === "number") {
        updated = { ...updated, cpu_percent: cpuPercent };
      }
      if (typeof ramAvailableBytes === "number") {
        const usedBytes = Math.max(0, updated.ram_total_bytes - ramAvailableBytes);
        const ramPercent =
          updated.ram_total_bytes > 0
            ? Math.round((usedBytes / updated.ram_total_bytes) * 1000) / 10
            : updated.ram_percent;
        updated = {
          ...updated,
          ram_available_bytes: ramAvailableBytes,
          ram_used_bytes: usedBytes,
          ram_percent: ramPercent,
        };
      }
      return { resources: updated };
    });
  },

  unlockWithToken: async (token) => {
    const auth = await onyxApi.exchangeToken(token);
    set({ auth, errorBanner: null });
    useUiStore.getState().setAuthModalOpen(false);
  },

  rotateBootstrapToken: async () => {
    const res = await onyxApi.rotateBootstrapToken();
    const auth = await onyxApi.getAuthStatus();
    set({ auth, errorBanner: null });
    return res.token_file_hint;
  },

  logoutSession: async () => {
    await onyxApi.logout();
    const auth = await onyxApi.getAuthStatus();
    set({ auth });
  },

  switchProfile: async (profile) => {
    const updated = await onyxApi.updateProfile(profile);
    const [resources, diagnostics, environment] = await Promise.all([
      onyxApi.getResources(),
      onyxApi.getDiagnostics(),
      onyxApi.getEnvironment(),
    ]);
    useMetricsStore.getState().seedFromResourceSnapshot(resources);
    set((state) => ({
      resources,
      diagnostics,
      environment,
      health: state.health
        ? {
            ...state.health,
            active_profile: updated.profile,
            as_of_seq: Math.max(state.health.as_of_seq, updated.as_of_seq),
          }
        : state.health,
    }));
  },

  triggerEmergencyStop: async (reason = "Operator emergency stop button pressed") => {
    const res = await onyxApi.triggerPanic(reason);
    const diagnostics = await onyxApi.getDiagnostics();
    set({ diagnostics });
    useUiStore.getState().setPanicFeedback({
      status: res.status,
      stoppedJobs: res.stopped_jobs,
      eventSeq: res.event_seq,
      at: new Date().toISOString(),
    });
    return res;
  },

  reset: () =>
    set({
      auth: null,
      health: null,
      capabilities: null,
      resources: null,
      environment: null,
      diagnostics: null,
      loadingInitial: true,
      errorBanner: null,
      lastSnapshotAt: null,
    }),
}));
