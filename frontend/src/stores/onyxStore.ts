import { create } from "zustand";
import { onyxApi } from "../services/api";
import type {
  AuthStatusResponse,
  CapabilityReport,
  DiagnosticsSnapshot,
  EnvironmentSnapshot,
  EventEnvelope,
  HealthResponse,
  MetricWireSeries,
  ResourceProfile,
  ResourceSnapshot,
  SectionId,
} from "../types/api";

const MAX_EVENT_BUFFER = 500;
const MAX_METRIC_POINTS = 60;

export type WsConnectionState = "connecting" | "connected" | "disconnected";

export interface OnyxState {
  activeSection: SectionId;
  wsStatus: WsConnectionState;
  lastSeq: number;
  loadingInitial: boolean;
  errorBanner: string | null;
  authModalOpen: boolean;

  auth: AuthStatusResponse | null;
  health: HealthResponse | null;
  capabilities: CapabilityReport | null;
  resources: ResourceSnapshot | null;
  environment: EnvironmentSnapshot | null;
  diagnostics: DiagnosticsSnapshot | null;
  events: EventEnvelope[];

  cpuSeries: [string, number][];
  ramAvailableMibSeries: [string, number][];

  setActiveSection: (section: SectionId) => void;
  setWsStatus: (status: WsConnectionState) => void;
  setAuthModalOpen: (open: boolean) => void;
  setErrorBanner: (message: string | null) => void;

  loadFullSnapshot: () => Promise<number>;
  ingestEvent: (event: EventEnvelope) => void;
  ingestMetrics: (series: MetricWireSeries[]) => void;

  unlockWithToken: (token: string) => Promise<void>;
  logoutSession: () => Promise<void>;
  switchProfile: (profile: ResourceProfile) => Promise<void>;
  triggerEmergencyStop: () => Promise<void>;
}

export function mergeOrderedEvents(
  existing: EventEnvelope[],
  incoming: EventEnvelope[]
): EventEnvelope[] {
  const bySeq = new Map<number, EventEnvelope>();
  for (const ev of existing) {
    bySeq.set(ev.seq, ev);
  }
  for (const ev of incoming) {
    bySeq.set(ev.seq, ev);
  }
  const merged = Array.from(bySeq.values()).sort((a, b) => a.seq - b.seq);
  return merged.length > MAX_EVENT_BUFFER ? merged.slice(merged.length - MAX_EVENT_BUFFER) : merged;
}

export const useOnyxStore = create<OnyxState>((set, get) => ({
  activeSection: "overview",
  wsStatus: "disconnected",
  lastSeq: 0,
  loadingInitial: true,
  errorBanner: null,
  authModalOpen: false,

  auth: null,
  health: null,
  capabilities: null,
  resources: null,
  environment: null,
  diagnostics: null,
  events: [],

  cpuSeries: [],
  ramAvailableMibSeries: [],

  setActiveSection: (section) => set({ activeSection: section }),
  setWsStatus: (status) => set({ wsStatus: status }),
  setAuthModalOpen: (open) => set({ authModalOpen: open }),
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

      set((prev) => ({
        auth,
        health,
        capabilities,
        resources,
        environment,
        diagnostics,
        events: mergeOrderedEvents(prev.events, eventsRes.events),
        lastSeq: Math.max(prev.lastSeq, cursor),
        loadingInitial: false,
        errorBanner: null,
      }));
      return cursor;
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to reach ONYX backend";
      set({ loadingInitial: false, errorBanner: msg });
      return get().lastSeq;
    }
  },

  ingestEvent: (event) => {
    set((state) => {
      const events = mergeOrderedEvents(state.events, [event]);
      const lastSeq = Math.max(state.lastSeq, event.seq);
      let nextProfile = state.health?.active_profile;
      if (
        event.event_type === "system.profile_changed" &&
        typeof event.payload.new_profile === "string"
      ) {
        nextProfile = event.payload.new_profile as ResourceProfile;
      }
      return {
        events,
        lastSeq,
        health:
          state.health && nextProfile
            ? { ...state.health, active_profile: nextProfile, as_of_seq: lastSeq }
            : state.health,
      };
    });
  },

  ingestMetrics: (series) => {
    set((state) => {
      let cpuSeries = state.cpuSeries;
      let ramSeries = state.ramAvailableMibSeries;
      let resources = state.resources;

      for (const item of series) {
        if (item.metric === "host_cpu_percent" && item.points.length > 0) {
          cpuSeries = [...cpuSeries, ...item.points].slice(-MAX_METRIC_POINTS);
          const latestVal = item.points[item.points.length - 1][1];
          if (resources) {
            resources = { ...resources, cpu_percent: latestVal };
          }
        } else if (item.metric === "host_ram_available_mib" && item.points.length > 0) {
          ramSeries = [...ramSeries, ...item.points].slice(-MAX_METRIC_POINTS);
          const latestMib = item.points[item.points.length - 1][1];
          if (resources) {
            resources = { ...resources, ram_available_bytes: Math.round(latestMib * 1024 * 1024) };
          }
        }
      }
      return { cpuSeries, ramAvailableMibSeries: ramSeries, resources };
    });
  },

  unlockWithToken: async (token) => {
    const auth = await onyxApi.exchangeToken(token);
    set({ auth, authModalOpen: false, errorBanner: null });
  },

  logoutSession: async () => {
    await onyxApi.logout();
    const auth = await onyxApi.getAuthStatus();
    set({ auth });
  },

  switchProfile: async (profile) => {
    await onyxApi.updateProfile(profile);
    const [resources, diagnostics] = await Promise.all([
      onyxApi.getResources(),
      onyxApi.getDiagnostics(),
    ]);
    set((state) => ({
      resources,
      diagnostics,
      health: state.health ? { ...state.health, active_profile: profile } : state.health,
    }));
  },

  triggerEmergencyStop: async () => {
    await onyxApi.triggerPanic("Operator emergency stop button pressed");
    const diagnostics = await onyxApi.getDiagnostics();
    set({ diagnostics });
  },
}));
