import { create } from "zustand";
import { onyxApi } from "../services/api";
import type {
  FailureImpactReportResponse,
  LabdStatusResponse,
  MeasurementsListResponse,
} from "../types/api";
import { useEventStore } from "./eventStore";
import { useGeoStore } from "./geoStore";
import {
  registerLabMutationHandler,
  type LabMutationMeta,
  type LabMutationSource,
} from "./labMutationBus";
import { useTopologyStore } from "./topologyStore";
import { useTorStore } from "./torStore";

export type { LabMutationMeta, LabMutationSource };

export interface ProtocolMetricSnapshot {
  rtt_ms: number;
  goodput_mbps: number;
  dpi_detect_pct: number;
  wf_top1_pct: number;
  status: string;
  execution_mode: "real" | "simulated";
}

export interface TelemetryWallSnapshot {
  snapshotId: string;
  capturedAt: string;
  topologyId: string | null;
  seq: number;
  deployed: boolean;
  deploymentId: string | null;
  activeEventsFlows: number;
  activeCircuitsAndTunnels: number;
  availabilityScorePct: number;
  meanRttShiftMs: number;
  meanBaselineRttMs: number;
  meanCurrentRttMs: number;
  severedReroutedLinks: number;
  meanPacketLossPct: number;
  legitSurvivalPct: number;
  severedCables: string[];
  activeCommands: string[];
  bgpHijackActive: boolean;
  onionFloodActive: boolean;
  powEnabled: boolean;
  paddingEnabled: boolean;
  protocolMetrics: Record<string, ProtocolMetricSnapshot>;
}

export interface TelemetryChangedField {
  id: string;
  field: string;
  label: string;
  prevValue: string;
  nextValue: string;
  deltaLabel: string;
  severity: "info" | "warning" | "critical" | "improved";
  sourceAction: string;
  changedAt: string;
  expiresAtMs: number;
}

export interface TelemetryWallStoreState {
  impactReport: FailureImpactReportResponse | null;
  labdStatus: LabdStatusResponse | null;
  measurements: MeasurementsListResponse | null;
  baselineSnapshot: TelemetryWallSnapshot | null;
  latestSnapshot: TelemetryWallSnapshot | null;
  changedFields: TelemetryChangedField[];
  highlightedKeys: Record<string, number>;
  lastMutationMeta: (LabMutationMeta & { at: string; seq: number }) | null;
  syncing: boolean;
  lastSyncAt: string | null;
  error: string | null;

  syncAllTelemetry: (topologyId?: string | null) => Promise<TelemetryWallSnapshot>;
  freezeBaseline: () => TelemetryWallSnapshot;
  onLabMutation: (actionMeta: LabMutationMeta) => void;
  pruneExpiredHighlights: () => void;
  clearDiffs: () => void;
  reset: () => void;
}

const MUTATION_DEBOUNCE_MS = 400;
const HIGHLIGHT_TTL_MS = 10_000;
const MAX_DIFF_HISTORY = 24;

let debounceTimer: ReturnType<typeof setTimeout> | null = null;
let highlightPruneTimer: ReturnType<typeof setTimeout> | null = null;
let pendingPrevSnapshot: TelemetryWallSnapshot | null = null;
let pendingActionMeta: LabMutationMeta | null = null;
let snapshotCounter = 0;

function makeSnapshotId(prefix: string, seq: number): string {
  snapshotCounter += 1;
  return `${prefix}_${seq}_${snapshotCounter}`;
}

export function buildCurrentTelemetrySnapshot(
  impactReport: FailureImpactReportResponse | null,
  prefix = "snap"
): TelemetryWallSnapshot {
  const geo = useGeoStore.getState();
  const tor = useTorStore.getState();
  const topo = useTopologyStore.getState();
  const ev = useEventStore.getState();

  const topologyId = impactReport?.topology_id ?? topo.activeTopologyId ?? geo.topologyId ?? null;
  const seq = Math.max(
    ev.lastSeq,
    geo.lastSeq,
    impactReport?.as_of_seq ?? 0,
    tor.tunnelLab?.as_of_seq ?? 0
  );
  const deployed = Boolean(tor.activeDeployment && tor.activeDeployment.status !== "stopped");
  const deploymentId = tor.activeDeployment?.id ?? tor.activeDeploymentId ?? null;

  const activeEventsFlows = ev.events.length + tor.streams.length;
  const runningTunnels = (tor.tunnelLab?.sessions ?? []).filter(
    (s) => s.status === "running" || s.status === "degraded"
  ).length;
  const activeCircuitsAndTunnels = tor.circuits.length + runningTunnels;

  const summary = impactReport?.summary;
  const availabilityScorePct = summary ? Number(summary.availability_score_pct) : 100;
  const meanBaselineRttMs = summary ? Number(summary.avg_baseline_rtt_ms) : 0;
  const meanCurrentRttMs = summary ? Number(summary.avg_current_rtt_ms) : 0;
  const meanRttShiftMs = summary ? Number(summary.latency_delta_ms) : 0;
  const severedReroutedLinks = summary
    ? Number(summary.severed_links) + Number(summary.rerouted_links)
    : 0;
  const meanPacketLossPct = summary ? Number(summary.avg_loss_pct) : 0;
  const legitSurvivalPct = Number(geo.onionPow?.legit_survival_pct ?? 100);

  const severedCables = geo.cables
    .filter((c) => c.status === "severed")
    .map((c) => c.id)
    .sort();
  const activeCommands = geo.activeCommands.map((c) => c.command_id).sort();

  const protocolMetrics: Record<string, ProtocolMetricSnapshot> = {};
  for (const s of tor.tunnelLab?.sessions ?? []) {
    protocolMetrics[s.transport] = {
      rtt_ms: Number(s.last_rtt_ms ?? 0),
      goodput_mbps: Number(s.last_goodput_mbps ?? 0),
      dpi_detect_pct: Number(s.dpi_detectability_pct ?? 0),
      wf_top1_pct: Number(s.wf_accuracy_pct ?? 0),
      status: s.status,
      execution_mode: s.execution_mode,
    };
  }

  return {
    snapshotId: makeSnapshotId(prefix, seq),
    capturedAt: new Date().toISOString(),
    topologyId,
    seq,
    deployed,
    deploymentId,
    activeEventsFlows,
    activeCircuitsAndTunnels,
    availabilityScorePct,
    meanRttShiftMs,
    meanBaselineRttMs,
    meanCurrentRttMs,
    severedReroutedLinks,
    meanPacketLossPct,
    legitSurvivalPct,
    severedCables,
    activeCommands,
    bgpHijackActive: Boolean(geo.bgpHijack?.active),
    onionFloodActive: Boolean(geo.onionPow?.flood_active),
    powEnabled: Boolean(geo.onionPow?.pow_enabled),
    paddingEnabled: Boolean(geo.circuitPadding?.enabled),
    protocolMetrics,
  };
}

function formatNumDelta(delta: number, unit: string, decimals = 1): string {
  const sign = delta > 0 ? "+" : "";
  const formatted = Math.abs(delta) < 0.05 ? "0" : delta.toFixed(decimals).replace(/\.0$/, "");
  return `${sign}${formatted}${unit ? ` ${unit}` : ""}`;
}

export function computeTelemetryDiff(
  prev: TelemetryWallSnapshot,
  next: TelemetryWallSnapshot,
  actionMeta: LabMutationMeta,
  nowMs: number = Date.now()
): { diffs: TelemetryChangedField[]; keys: string[] } {
  const diffs: TelemetryChangedField[] = [];
  const keys: string[] = [];
  const changedAt = new Date(nowMs).toISOString();
  const expiresAtMs = nowMs + HIGHLIGHT_TTL_MS;
  const sourceAction = `${actionMeta.source}:${actionMeta.action}`;

  const pushDiff = (
    field: string,
    label: string,
    prevValue: string,
    nextValue: string,
    deltaLabel: string,
    severity: TelemetryChangedField["severity"]
  ) => {
    keys.push(field);
    diffs.push({
      id: `${field}_${nowMs}_${diffs.length}`,
      field,
      label,
      prevValue,
      nextValue,
      deltaLabel,
      severity,
      sourceAction,
      changedAt,
      expiresAtMs,
    });
  };

  if (Math.abs(next.availabilityScorePct - prev.availabilityScorePct) >= 0.05) {
    const d = next.availabilityScorePct - prev.availabilityScorePct;
    pushDiff(
      "kpi.availability",
      "Availability Score",
      `${prev.availabilityScorePct.toFixed(1)}%`,
      `${next.availabilityScorePct.toFixed(1)}%`,
      formatNumDelta(d, "%"),
      d < 0 ? "warning" : "improved"
    );
  }

  if (Math.abs(next.meanRttShiftMs - prev.meanRttShiftMs) >= 0.1) {
    const d = next.meanRttShiftMs - prev.meanRttShiftMs;
    pushDiff(
      "kpi.rtt_shift",
      "Mean RTT Shift",
      `${prev.meanRttShiftMs.toFixed(1)} ms`,
      `${next.meanRttShiftMs.toFixed(1)} ms`,
      formatNumDelta(d, "ms"),
      d > 0 ? "warning" : "improved"
    );
  }

  if (next.severedReroutedLinks !== prev.severedReroutedLinks) {
    const d = next.severedReroutedLinks - prev.severedReroutedLinks;
    pushDiff(
      "kpi.severed_rerouted",
      "Severed/Rerouted Links",
      String(prev.severedReroutedLinks),
      String(next.severedReroutedLinks),
      formatNumDelta(d, "links", 0),
      d > 0 ? "critical" : "improved"
    );
  }

  if (Math.abs(next.meanPacketLossPct - prev.meanPacketLossPct) >= 0.05) {
    const d = next.meanPacketLossPct - prev.meanPacketLossPct;
    pushDiff(
      "kpi.loss_survival",
      "Mean Packet Loss",
      `${prev.meanPacketLossPct.toFixed(2)}%`,
      `${next.meanPacketLossPct.toFixed(2)}%`,
      formatNumDelta(d, "%", 2),
      d > 0 ? "warning" : "improved"
    );
  }

  if (Math.abs(next.legitSurvivalPct - prev.legitSurvivalPct) >= 0.1) {
    const d = next.legitSurvivalPct - prev.legitSurvivalPct;
    pushDiff(
      "kpi.loss_survival",
      "Legit Survival %",
      `${prev.legitSurvivalPct.toFixed(1)}%`,
      `${next.legitSurvivalPct.toFixed(1)}%`,
      formatNumDelta(d, "%"),
      d < 0 ? "critical" : "improved"
    );
  }

  if (next.activeCircuitsAndTunnels !== prev.activeCircuitsAndTunnels) {
    const d = next.activeCircuitsAndTunnels - prev.activeCircuitsAndTunnels;
    pushDiff(
      "kpi.circuits_tunnels",
      "Active Circuits & Tunnels",
      String(prev.activeCircuitsAndTunnels),
      String(next.activeCircuitsAndTunnels),
      formatNumDelta(d, "", 0),
      "info"
    );
  }

  if (next.activeEventsFlows !== prev.activeEventsFlows) {
    const d = next.activeEventsFlows - prev.activeEventsFlows;
    pushDiff(
      "kpi.events_flows",
      "Active Events/Flows",
      String(prev.activeEventsFlows),
      String(next.activeEventsFlows),
      formatNumDelta(d, "", 0),
      "info"
    );
  }

  if (prev.severedCables.join(",") !== next.severedCables.join(",")) {
    const added = next.severedCables.filter((c) => !prev.severedCables.includes(c));
    const restored = prev.severedCables.filter((c) => !next.severedCables.includes(c));
    pushDiff(
      "cables.status",
      "Subsea Cables",
      `${prev.severedCables.length} severed`,
      `${next.severedCables.length} severed`,
      added.length > 0 ? `cut: ${added.join(", ")}` : `restored: ${restored.join(", ")}`,
      added.length > 0 ? "critical" : "improved"
    );
  }

  if (prev.activeCommands.join(",") !== next.activeCommands.join(",")) {
    const added = next.activeCommands.filter((c) => !prev.activeCommands.includes(c));
    const cleared = prev.activeCommands.filter((c) => !next.activeCommands.includes(c));
    pushDiff(
      "commands.active",
      "Active Commands",
      prev.activeCommands.length ? prev.activeCommands.join(", ") : "none",
      next.activeCommands.length ? next.activeCommands.join(", ") : "none",
      added.length > 0 ? `+${added.join(", ")}` : `-${cleared.join(", ")}`,
      added.length > 0 ? "warning" : "improved"
    );
  }

  if (prev.bgpHijackActive !== next.bgpHijackActive) {
    pushDiff(
      "geo.bgp_hijack",
      "BGP Prefix Hijack",
      prev.bgpHijackActive ? "ACTIVE" : "IDLE",
      next.bgpHijackActive ? "ACTIVE" : "IDLE",
      next.bgpHijackActive ? "hijack active" : "cleared",
      next.bgpHijackActive ? "critical" : "improved"
    );
  }

  if (prev.onionFloodActive !== next.onionFloodActive || prev.powEnabled !== next.powEnabled) {
    pushDiff(
      "geo.onion_pow",
      "Onion Flood / Equi-X PoW",
      `flood=${prev.onionFloodActive ? "ON" : "OFF"} pow=${prev.powEnabled ? "ON" : "OFF"}`,
      `flood=${next.onionFloodActive ? "ON" : "OFF"} pow=${next.powEnabled ? "ON" : "OFF"}`,
      next.powEnabled ? "PoW active" : next.onionFloodActive ? "flood active" : "idle",
      next.onionFloodActive && !next.powEnabled ? "critical" : "info"
    );
  }

  if (prev.paddingEnabled !== next.paddingEnabled) {
    pushDiff(
      "geo.circuit_padding",
      "Circuit Padding",
      prev.paddingEnabled ? "ON" : "OFF",
      next.paddingEnabled ? "ON" : "OFF",
      next.paddingEnabled ? "enabled" : "disabled",
      next.paddingEnabled ? "improved" : "info"
    );
  }

  for (const transport of ["none", "obfs4", "webtunnel", "snowflake"]) {
    const pmPrev = prev.protocolMetrics[transport];
    const pmNext = next.protocolMetrics[transport];
    if (!pmNext) continue;
    if (!pmPrev) continue;
    const rttDiff = pmNext.rtt_ms - pmPrev.rtt_ms;
    const dpiDiff = pmNext.dpi_detect_pct - pmPrev.dpi_detect_pct;
    const wfDiff = pmNext.wf_top1_pct - pmPrev.wf_top1_pct;
    const statusChanged = pmNext.status !== pmPrev.status;
    if (statusChanged || Math.abs(rttDiff) >= 0.5 || Math.abs(dpiDiff) >= 0.5 || Math.abs(wfDiff) >= 0.5) {
      const parts: string[] = [];
      if (statusChanged) parts.push(`${pmPrev.status}→${pmNext.status}`);
      if (Math.abs(rttDiff) >= 0.5) parts.push(`RTT ${formatNumDelta(rttDiff, "ms")}`);
      if (Math.abs(dpiDiff) >= 0.5) parts.push(`DPI ${formatNumDelta(dpiDiff, "%")}`);
      if (Math.abs(wfDiff) >= 0.5) parts.push(`WF ${formatNumDelta(wfDiff, "%")}`);
      pushDiff(
        `protocol.${transport}`,
        `Protocol ${transport}`,
        `${pmPrev.status} (${pmPrev.rtt_ms}ms)`,
        `${pmNext.status} (${pmNext.rtt_ms}ms)`,
        parts.join(" · "),
        pmNext.status === "blocked" || dpiDiff > 0 ? "warning" : "info"
      );
    }
  }

  if (diffs.length === 0) {
    const seqDelta = next.seq - prev.seq;
    pushDiff(
      "header.seq",
      actionMeta.target ? `${actionMeta.action} (${actionMeta.target})` : actionMeta.action,
      `seq #${prev.seq}`,
      `seq #${next.seq}`,
      seqDelta > 0 ? `+${seqDelta} seq` : "synced",
      "info"
    );
  }

  return { diffs, keys };
}

export const useTelemetryWallStore = create<TelemetryWallStoreState>((set, get) => ({
  impactReport: null,
  labdStatus: null,
  measurements: null,
  baselineSnapshot: null,
  latestSnapshot: null,
  changedFields: [],
  highlightedKeys: {},
  lastMutationMeta: null,
  syncing: false,
  lastSyncAt: null,
  error: null,

  syncAllTelemetry: async (topologyId) => {
    set({ syncing: true, error: null });
    const topoId =
      topologyId ??
      useTopologyStore.getState().activeTopologyId ??
      useGeoStore.getState().topologyId ??
      null;
    const depId = useTorStore.getState().activeDeployment?.id ?? null;

    // Re-fetch /api/v1/geo/state, /api/v1/geo/impact, /api/v1/tor/circuits, /api/v1/tor/streams, /api/v1/deployments (+ tunnels, labd, measurements) together
    const [
      geoRes,
      impactRes,
      depsRes,
      circuitsRes,
      streamsRes,
      tunnelsRes,
      labdRes,
      msrRes,
    ] = await Promise.allSettled([
      Promise.resolve().then(() => onyxApi.getGeoState(topoId)),
      Promise.resolve().then(() => onyxApi.getFailureImpact(topoId)),
      Promise.resolve().then(() => onyxApi.listDeployments()),
      Promise.resolve().then(() =>
        onyxApi.listTorCircuits({ deployment_id: depId ?? undefined })
      ),
      Promise.resolve().then(() =>
        onyxApi.listTorStreams({ deployment_id: depId ?? undefined })
      ),
      Promise.resolve().then(() => onyxApi.getTunnelLabState()),
      Promise.resolve().then(() => onyxApi.getLabdStatus()),
      Promise.resolve().then(() =>
        onyxApi.listMeasurements({ deployment_id: depId ?? undefined, limit: 1000 })
      ),
    ]);

    if (geoRes.status === "fulfilled" && geoRes.value) {
      useGeoStore.getState().hydrateFromResponse(geoRes.value);
    }
    if (depsRes.status === "fulfilled" && depsRes.value) {
      const deployments = depsRes.value.deployments ?? [];
      const activeId = depsRes.value.active_deployment_id ?? null;
      const curDep = useTorStore.getState().activeDeployment;
      useTorStore.setState({
        deployments,
        activeDeploymentId: activeId,
        activeDeployment:
          activeId && curDep && curDep.id === activeId
            ? curDep
            : activeId
              ? curDep
              : null,
      });
    }
    if (circuitsRes.status === "fulfilled" && circuitsRes.value) {
      useTorStore.setState({ circuits: circuitsRes.value.circuits ?? [] });
    }
    if (streamsRes.status === "fulfilled" && streamsRes.value) {
      useTorStore.setState({ streams: streamsRes.value.streams ?? [] });
    }
    if (tunnelsRes.status === "fulfilled" && tunnelsRes.value) {
      useTorStore.setState({ tunnelLab: tunnelsRes.value });
    }

    const nextImpact =
      impactRes.status === "fulfilled" ? impactRes.value : get().impactReport;
    const nextLabd = labdRes.status === "fulfilled" ? labdRes.value : get().labdStatus;
    const nextMeasurements =
      msrRes.status === "fulfilled" ? msrRes.value : get().measurements;

    const latestSnapshot = buildCurrentTelemetrySnapshot(nextImpact, "snap");
    const existingBaseline = get().baselineSnapshot;
    const baselineSnapshot =
      existingBaseline ?? {
        ...latestSnapshot,
        snapshotId: makeSnapshotId("base", latestSnapshot.seq),
      };

    set({
      impactReport: nextImpact,
      labdStatus: nextLabd,
      measurements: nextMeasurements,
      latestSnapshot,
      baselineSnapshot,
      syncing: false,
      lastSyncAt: new Date().toISOString(),
    });
    return latestSnapshot;
  },

  freezeBaseline: () => {
    const snap = buildCurrentTelemetrySnapshot(get().impactReport, "base");
    set({
      baselineSnapshot: snap,
      latestSnapshot: snap,
      changedFields: [],
      highlightedKeys: {},
    });
    return snap;
  },

  onLabMutation: (actionMeta) => {
    if (!pendingPrevSnapshot) {
      pendingPrevSnapshot =
        get().latestSnapshot ?? buildCurrentTelemetrySnapshot(get().impactReport, "prev");
    }
    pendingActionMeta = actionMeta;

    if (debounceTimer !== null) {
      clearTimeout(debounceTimer);
    }

    debounceTimer = setTimeout(() => {
      debounceTimer = null;
      const prevSnap =
        pendingPrevSnapshot ??
        get().latestSnapshot ??
        buildCurrentTelemetrySnapshot(get().impactReport, "prev");
      const meta = pendingActionMeta ?? actionMeta;
      pendingPrevSnapshot = null;
      pendingActionMeta = null;

      void get()
        .syncAllTelemetry(meta.topologyId)
        .then((nextSnap) => {
          const nowMs = Date.now();
          const { diffs, keys } = computeTelemetryDiff(prevSnap, nextSnap, meta, nowMs);
          set((state) => {
            const nextHighlights: Record<string, number> = { ...state.highlightedKeys };
            for (const k of keys) {
              nextHighlights[k] = nowMs + HIGHLIGHT_TTL_MS;
            }
            const mergedDiffs = [...diffs, ...state.changedFields].slice(0, MAX_DIFF_HISTORY);
            return {
              changedFields: mergedDiffs,
              highlightedKeys: nextHighlights,
              lastMutationMeta: {
                ...meta,
                at: new Date(nowMs).toISOString(),
                seq: nextSnap.seq,
              },
            };
          });

          if (highlightPruneTimer !== null) {
            clearTimeout(highlightPruneTimer);
          }
          highlightPruneTimer = setTimeout(() => {
            highlightPruneTimer = null;
            get().pruneExpiredHighlights();
          }, HIGHLIGHT_TTL_MS + 100);
        });
    }, MUTATION_DEBOUNCE_MS);
  },

  pruneExpiredHighlights: () => {
    const now = Date.now();
    set((state) => {
      const next: Record<string, number> = {};
      for (const [k, exp] of Object.entries(state.highlightedKeys)) {
        if (exp > now) {
          next[k] = exp;
        }
      }
      return { highlightedKeys: next };
    });
  },

  clearDiffs: () => set({ changedFields: [], highlightedKeys: {} }),

  reset: () => {
    if (debounceTimer !== null) {
      clearTimeout(debounceTimer);
      debounceTimer = null;
    }
    if (highlightPruneTimer !== null) {
      clearTimeout(highlightPruneTimer);
      highlightPruneTimer = null;
    }
    pendingPrevSnapshot = null;
    pendingActionMeta = null;
    set({
      impactReport: null,
      labdStatus: null,
      measurements: null,
      baselineSnapshot: null,
      latestSnapshot: null,
      changedFields: [],
      highlightedKeys: {},
      lastMutationMeta: null,
      syncing: false,
      lastSyncAt: null,
      error: null,
    });
  },
}));

/** Convenience helper so any lab action can invoke the debounced global post-mutation sync & diff hook. */
export function onLabMutation(actionMeta: LabMutationMeta): void {
  useTelemetryWallStore.getState().onLabMutation(actionMeta);
}

registerLabMutationHandler(onLabMutation);
