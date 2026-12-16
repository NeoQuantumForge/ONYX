import { create } from "zustand";
import { onyxApi } from "../services/api";
import {
  clearSavedOperatorToken,
  getAutoUnlockEnabled,
  getSavedOperatorToken,
  maskTokenPreview,
  setAutoUnlockEnabled as persistAutoUnlockEnabled,
  setSavedOperatorToken,
} from "../services/operatorTokenStorage";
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
  savedTokenPresent: boolean;
  savedTokenPreview: string | null;
  autoUnlockEnabled: boolean;
  autoUnlockNote: string | null;

  setErrorBanner: (message: string | null) => void;
  loadFullSnapshot: () => Promise<number>;
  applySystemEvent: (event: EventEnvelope) => void;
  updateLiveResources: (patch: {
    cpuPercent?: number | null;
    ramAvailableBytes?: number | null;
  }) => void;
  unlockWithToken: (token: string, options?: { remember?: boolean }) => Promise<void>;
  saveOperatorToken: (token: string, remember?: boolean) => Promise<void>;
  setAutoUnlockEnabled: (enabled: boolean) => void;
  clearSavedToken: () => void;
  rotateBootstrapToken: () => Promise<string>;
  logoutSession: () => Promise<void>;
  switchProfile: (profile: ResourceProfile) => Promise<void>;
  triggerEmergencyStop: (reason?: string) => Promise<PanicResponse>;
  reset: () => void;
}

export const useSystemStore = create<SystemStoreState>((set, get) => ({
  auth: null,
  health: null,
  capabilities: null,
  resources: null,
  environment: null,
  diagnostics: null,
  loadingInitial: true,
  errorBanner: null,
  lastSnapshotAt: null,
  savedTokenPresent: Boolean(getSavedOperatorToken()),
  savedTokenPreview: maskTokenPreview(getSavedOperatorToken()),
  autoUnlockEnabled: getAutoUnlockEnabled(),
  autoUnlockNote: null,

  setErrorBanner: (message) => set({ errorBanner: message }),

  loadFullSnapshot: async () => {
    try {
      let autoUnlockNote: string | null = null;
      // Check URL hash `#token=...` for one-step startup exchange
      if (typeof window !== "undefined" && window.location.hash.startsWith("#token=")) {
        const hashToken = decodeURIComponent(window.location.hash.slice("#token=".length));
        window.history.replaceState(null, "", window.location.pathname + window.location.search);
        if (hashToken) {
          try {
            await onyxApi.exchangeToken(hashToken);
            if (getAutoUnlockEnabled()) {
              setSavedOperatorToken(hashToken);
            }
          } catch {
            // Ignore stale hash tokens; local mode auto-authenticates via /auth/status
          }
        }
      }

      const [initialAuth, health, capabilities, resources, environment, diagnostics, eventsRes] =
        await Promise.all([
          onyxApi.getAuthStatus(),
          onyxApi.getHealth(),
          onyxApi.getCapabilities(),
          onyxApi.getResources(),
          onyxApi.getEnvironment(),
          onyxApi.getDiagnostics(),
          onyxApi.getEvents({ limit: 150 }),
        ]);

      let auth = initialAuth;
      const savedToken = getSavedOperatorToken();
      const autoUnlock = getAutoUnlockEnabled();
      if (!auth.authenticated && auth.auth_mode !== "local" && autoUnlock && savedToken) {
        try {
          const exchanged = await onyxApi.exchangeToken(savedToken);
          auth = {
            ...auth,
            authenticated: exchanged.authenticated,
            actor: exchanged.actor,
            csrf_token: exchanged.csrf_token,
          };
          autoUnlockNote = "Auto-unlocked operator session from saved browser token.";
        } catch {
          autoUnlockNote =
            "Saved operator token was rejected by backend (token may have rotated). Paste the current token in Settings.";
        }
      }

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
        savedTokenPresent: Boolean(getSavedOperatorToken()),
        savedTokenPreview: maskTokenPreview(getSavedOperatorToken()),
        autoUnlockEnabled: autoUnlock,
        autoUnlockNote,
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

  unlockWithToken: async (token, options) => {
    const trimmed = token.trim();
    const auth = await onyxApi.exchangeToken(trimmed);
    const shouldRemember = options?.remember ?? get().autoUnlockEnabled;
    persistAutoUnlockEnabled(shouldRemember);
    if (shouldRemember) {
      setSavedOperatorToken(trimmed);
    }
    set({
      auth,
      errorBanner: null,
      autoUnlockEnabled: shouldRemember,
      savedTokenPresent: Boolean(getSavedOperatorToken()),
      savedTokenPreview: maskTokenPreview(getSavedOperatorToken()),
      autoUnlockNote: shouldRemember
        ? "Operator token saved locally for automatic unlock on reload."
        : null,
    });
    useUiStore.getState().setAuthModalOpen(false);
  },

  saveOperatorToken: async (token, remember = true) => {
    await get().unlockWithToken(token, { remember });
  },

  setAutoUnlockEnabled: (enabled) => {
    persistAutoUnlockEnabled(enabled);
    set({ autoUnlockEnabled: enabled });
  },

  clearSavedToken: () => {
    clearSavedOperatorToken();
    set({
      savedTokenPresent: false,
      savedTokenPreview: null,
      autoUnlockNote: "Saved operator token cleared from local browser storage.",
    });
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
      savedTokenPresent: Boolean(getSavedOperatorToken()),
      savedTokenPreview: maskTokenPreview(getSavedOperatorToken()),
      autoUnlockEnabled: getAutoUnlockEnabled(),
      autoUnlockNote: null,
    }),
}));
