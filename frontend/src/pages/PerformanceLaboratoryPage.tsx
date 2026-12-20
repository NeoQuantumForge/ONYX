import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ProvenanceBadge } from "../components/ProvenanceBadge";
import {
  DataTable,
  LiveTimeSeriesChart,
  MetricTile,
  Panel,
  StatusBadge,
  type ChartEventMarker,
  type Column,
} from "../components/ui";
import { useOperatorAuth } from "../hooks/useOperatorAuth";
import { onyxApi } from "../services/api";
import { useEventStore } from "../stores/eventStore";
import { useGeoStore } from "../stores/geoStore";
import { emitLabMutation } from "../stores/labMutationBus";
import { appendMetricPoints, MAX_METRIC_POINTS, useMetricsStore } from "../stores/metricsStore";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type {
  EmulationStateResponse,
  InterfaceCountersResponse,
  LabdSelfTestResponse,
  LabdStatusResponse,
  MeasurementsListResponse,
  PreflightResponse,
  TrafficGeneratorListResponse,
  TrafficProbeResponse,
} from "../types/api";

function parseNonNegNumber(raw: string): number {
  const n = Number(raw);
  return Number.isFinite(n) && n >= 0 ? n : 0;
}

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KiB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MiB`;
}

function medianValue(values: number[]): number | null {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 1 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

const TELEMETRY_SYNC_EVENT_PREFIXES = [
  "geo.cable_toggled",
  "geo.physics_applied",
  "geo.command_visual",
  "geo.censorship_updated",
  "geo.bgp_hijack",
  "geo.onion_pow",
  "geo.circuit_padding",
  "emulation.",
  "experiment.",
];

const PROBE_TRIGGER_EVENT_PREFIXES = [
  "geo.cable_toggled",
  "geo.physics_applied",
  "geo.censorship_updated",
  "geo.bgp_hijack",
  "geo.circuit_padding",
  "emulation.conditions_applied",
  "emulation.conditions_cleared",
];

function isTelemetrySyncEvent(eventType: string): boolean {
  return TELEMETRY_SYNC_EVENT_PREFIXES.some((prefix) => eventType.startsWith(prefix));
}

function isProbeTriggerEvent(eventType: string): boolean {
  return PROBE_TRIGGER_EVENT_PREFIXES.some((prefix) => eventType.startsWith(prefix));
}

export function PerformanceLaboratoryPage() {
  const { ensureAuthorized: requireAuth } = useOperatorAuth();
  const capabilities = useSystemStore((s) => s.capabilities);
  const wsStatus = useUiStore((s) => s.wsStatus);
  const storeSelectedNodeId = useUiStore((s) => s.selectedNodeId);
  const selectedScenarioId = useUiStore((s) => s.selectedScenarioId);

  const eventLastSeq = useEventStore((s) => s.lastSeq);
  const recentEvents = useEventStore((s) => s.events);

  const activeTopology = useTopologyStore((s) => s.activeTopology);
  const storeSelectedLinkId = useTopologyStore((s) => s.selectedLinkId);
  const setStoreSelectedLinkId = useTopologyStore((s) => s.setSelectedLinkId);
  const loadTopology = useTopologyStore((s) => s.loadTopology);
  const activeDeployment = useTorStore((s) => s.activeDeployment);
  const torCircuits = useTorStore((s) => s.circuits);
  const refreshLiveTorState = useTorStore((s) => s.refreshLiveTorState);

  const geoConflux = useGeoStore((s) => s.conflux);
  const geoLinkPhysics = useGeoStore((s) => s.linkPhysics);
  const geoMutating = useGeoStore((s) => s.mutating);
  const geoLastSeq = useGeoStore((s) => s.lastSeq);
  const loadGeoState = useGeoStore((s) => s.loadGeoState);
  const enableConflux = useGeoStore((s) => s.enableConflux);
  const disableConflux = useGeoStore((s) => s.disableConflux);
  const applyDistancePhysics = useGeoStore((s) => s.applyDistancePhysics);

  const cpuSeries = useMetricsStore((s) => s.cpuSeries);
  const ramSeries = useMetricsStore((s) => s.ramAvailableMibSeries);
  const liveSeriesByMetric = useMetricsStore((s) => s.seriesByMetric);

  const [labdStatus, setLabdStatus] = useState<LabdStatusResponse | null>(null);
  const [selfTest, setSelfTest] = useState<LabdSelfTestResponse | null>(null);
  const [preflight, setPreflight] = useState<PreflightResponse | null>(null);
  const [emulation, setEmulation] = useState<EmulationStateResponse | null>(null);
  const [measurements, setMeasurements] = useState<MeasurementsListResponse | null>(null);
  const [accumulatedMetrics, setAccumulatedMetrics] = useState<Record<string, [string, number][]>>({});
  const [accumulatedCircBuild, setAccumulatedCircBuild] = useState<[string, number][]>([]);
  const [liveProbeStream, setLiveProbeStream] = useState<boolean>(true);
  const [lastSyncInfo, setLastSyncInfo] = useState<{ seq: number; eventType: string; at: string } | null>(
    null
  );
  const [generators, setGenerators] = useState<TrafficGeneratorListResponse | null>(null);
  const [ifaceCounters, setIfaceCounters] = useState<InterfaceCountersResponse | null>(null);

  const lastProcessedSeqRef = useRef<number>(eventLastSeq);
  const lastGeoSeqRef = useRef<number>(geoLastSeq);
  const lastScenarioRef = useRef<string | null>(selectedScenarioId);
  const lastAutoProbeAtRef = useRef<number>(0);
  const autoProbeInFlightRef = useRef<boolean>(false);

  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [lastProbe, setLastProbe] = useState<TrafficProbeResponse | null>(null);

  // Link condition form state (controlled strings — zero hard-coded numeric telemetry literals)
  const [selectedLinkId, setSelectedLinkId] = useState<string>("");
  const [scope, setScope] = useState<"link" | "uplink">("link");
  const [direction, setDirection] = useState<"both" | "a_to_b" | "b_to_a">("both");
  const [delayMs, setDelayMs] = useState<string>("0");
  const [jitterMs, setJitterMs] = useState<string>("0");
  const [jitterDist, setJitterDist] = useState<"uniform" | "normal" | "pareto" | "paretonormal">("normal");
  const [lossPct, setLossPct] = useState<string>("0");
  const [lossCorrPct, setLossCorrPct] = useState<string>("0");
  const [dupPct, setDupPct] = useState<string>("0");
  const [reorderPct, setReorderPct] = useState<string>("0");
  const [corruptPct, setCorruptPct] = useState<string>("0");
  const [rateKbit, setRateKbit] = useState<string>("");

  // Partition & failure form state
  const [partNodeA, setPartNodeA] = useState<string>("");
  const [partNodeB, setPartNodeB] = useState<string>("");
  const [failNodeId, setFailNodeId] = useState<string>("");
  const [failMethod, setFailMethod] = useState<"link_down" | "sigkill" | "sigterm">("link_down");

  // Probe & traffic generator form state
  const [probeKind, setProbeKind] = useState<"tcp_rtt" | "udp_seq" | "http_download" | "tor_ttfb">("tcp_rtt");
  const [probeSourceId, setProbeSourceId] = useState<string>("");
  const [probeTargetId, setProbeTargetId] = useState<string>("");
  const [probeCount, setProbeCount] = useState<string>("10");
  const [probeRatePps, setProbeRatePps] = useState<string>("1000");
  const [probeDownloadBytes, setProbeDownloadBytes] = useState<string>("524288");

  const [genTransport, setGenTransport] = useState<"http" | "tcp" | "udp">("http");
  const [genPath, setGenPath] = useState<"direct" | "tor_socks" | "onion">("direct");
  const [genPattern, setGenPattern] = useState<"continuous" | "bursty" | "poisson">("continuous");
  const [genRateRps, setGenRateRps] = useState<string>("1");
  const [genSeed, setGenSeed] = useState<string>("42");

  useEffect(() => {
    if (storeSelectedLinkId) {
      setSelectedLinkId(storeSelectedLinkId);
    }
  }, [storeSelectedLinkId]);

  useEffect(() => {
    if (storeSelectedNodeId) {
      setProbeSourceId((prev) => prev || storeSelectedNodeId);
      setFailNodeId((prev) => prev || storeSelectedNodeId);
    }
  }, [storeSelectedNodeId]);

  const refreshAll = useCallback(async () => {
    const depId = activeDeployment?.id;
    const [labdRes, emuRes, msrRes, genRes, ifRes] = await Promise.allSettled([
      onyxApi.getLabdStatus(),
      onyxApi.getEmulationState(depId),
      onyxApi.listMeasurements({ deployment_id: depId, limit: 1000 }),
      onyxApi.listTrafficGenerators(),
      onyxApi.getInterfaceCounters(depId),
    ]);
    if (labdRes.status === "fulfilled") setLabdStatus(labdRes.value);
    if (emuRes.status === "fulfilled") setEmulation(emuRes.value);
    if (msrRes.status === "fulfilled") {
      const payload = msrRes.value;
      setMeasurements(payload);
      // Append newly polled points into the local chronological buffer instead of replacing with a static slice
      setAccumulatedMetrics((prev) => {
        const grouped: Record<string, [string, number][]> = {};
        for (const item of payload.measurements ?? []) {
          if (!grouped[item.metric]) grouped[item.metric] = [];
          grouped[item.metric].push([item.ts, item.value]);
        }
        const next: Record<string, [string, number][]> = { ...prev };
        for (const [metricName, incoming] of Object.entries(grouped)) {
          next[metricName] = appendMetricPoints(prev[metricName] ?? [], incoming, MAX_METRIC_POINTS);
        }
        return next;
      });
      const incomingCirc: [string, number][] = [];
      for (const item of payload.circuit_build_times ?? []) {
        if (typeof item.ts === "string" && typeof item.build_time_ms === "number") {
          incomingCirc.push([item.ts, item.build_time_ms]);
        }
      }
      if (incomingCirc.length > 0) {
        setAccumulatedCircBuild((prev) => appendMetricPoints(prev, incomingCirc, MAX_METRIC_POINTS));
      }
    }
    if (genRes.status === "fulfilled") setGenerators(genRes.value);
    if (ifRes.status === "fulfilled") setIfaceCounters(ifRes.value);
  }, [activeDeployment?.id]);

  // Reset local probe accumulation buffer only when switching between distinct deployments
  const prevDepIdRef = useRef<string | undefined>(activeDeployment?.id);
  useEffect(() => {
    if (prevDepIdRef.current !== activeDeployment?.id) {
      prevDepIdRef.current = activeDeployment?.id;
      setAccumulatedMetrics({});
      setAccumulatedCircBuild([]);
    }
  }, [activeDeployment?.id]);

  const triggerLiveProbeRefresh = useCallback(
    async (reason: string, seqHint?: number) => {
      const now = Date.now();
      if (autoProbeInFlightRef.current || now - lastAutoProbeAtRef.current < 2500) {
        return;
      }
      autoProbeInFlightRef.current = true;
      lastAutoProbeAtRef.current = now;
      try {
        await onyxApi.runBaselineTelemetrySuite({
          topology_id: activeTopology?.id ?? null,
          deployment_id: activeDeployment?.id ?? null,
        });
        setLastSyncInfo({
          seq: seqHint ?? Math.max(eventLastSeq, geoLastSeq, measurements?.as_of_seq ?? 0),
          eventType: reason,
          at: new Date().toISOString(),
        });
        await refreshAll();
      } catch {
        // Silently ignore background probe errors (e.g. auth token not yet entered)
      } finally {
        autoProbeInFlightRef.current = false;
      }
    },
    [activeTopology?.id, activeDeployment?.id, eventLastSeq, geoLastSeq, measurements?.as_of_seq, refreshAll]
  );

  useEffect(() => {
    void refreshLiveTorState();
    void loadGeoState(activeTopology?.id ?? null);
    const kickoff = window.setTimeout(() => {
      void refreshAll();
    }, 0);
    return () => window.clearTimeout(kickoff);
  }, [refreshLiveTorState, refreshAll, loadGeoState, activeTopology?.id]);

  useEffect(() => {
    if (activeDeployment?.topology_id && activeTopology?.id !== activeDeployment.topology_id) {
      void loadTopology(activeDeployment.topology_id);
    }
  }, [activeDeployment?.topology_id, activeTopology?.id, loadTopology]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      void refreshAll();
    }, 4000);
    return () => window.clearInterval(timer);
  }, [refreshAll]);

  // React immediately to seq #, geo.cable_toggled, geo.physics_applied, showcase runs, and emulation events
  useEffect(() => {
    const newEvents = recentEvents.filter((ev) => ev.seq > lastProcessedSeqRef.current);
    const syncEvents = newEvents.filter((ev) => isTelemetrySyncEvent(ev.event_type));
    const geoSeqAdvanced = geoLastSeq > lastGeoSeqRef.current;
    const scenarioChanged = selectedScenarioId !== lastScenarioRef.current;

    if (eventLastSeq > lastProcessedSeqRef.current) {
      lastProcessedSeqRef.current = eventLastSeq;
    }
    if (geoSeqAdvanced) {
      lastGeoSeqRef.current = geoLastSeq;
    }
    if (scenarioChanged) {
      lastScenarioRef.current = selectedScenarioId;
    }

    if (syncEvents.length === 0 && !geoSeqAdvanced && !scenarioChanged) {
      return;
    }

    const latestEv = syncEvents[syncEvents.length - 1];
    const reason =
      latestEv?.event_type ??
      (scenarioChanged && selectedScenarioId ? `showcase:${selectedScenarioId}` : "geo.state_synced");
    const seqNum = Math.max(latestEv?.seq ?? 0, eventLastSeq, geoLastSeq);
    setLastSyncInfo({ seq: seqNum, eventType: reason, at: new Date().toISOString() });

    const shouldProbe = syncEvents.some((ev) => isProbeTriggerEvent(ev.event_type));
    const timer = window.setTimeout(() => {
      if (shouldProbe) {
        void triggerLiveProbeRefresh(reason, seqNum);
      } else {
        void refreshAll();
      }
    }, 200);
    return () => window.clearTimeout(timer);
  }, [
    eventLastSeq,
    recentEvents,
    geoLastSeq,
    selectedScenarioId,
    refreshAll,
    triggerLiveProbeRefresh,
  ]);

  // Keep probe charts continuously advancing alongside Host CPU/RAM during live connected sessions
  useEffect(() => {
    if (!liveProbeStream || wsStatus !== "connected") return;
    const timer = window.setInterval(() => {
      if (busyAction === null) {
        void triggerLiveProbeRefresh("live_probe");
      }
    }, 6000);
    return () => window.clearInterval(timer);
  }, [liveProbeStream, wsStatus, busyAction, triggerLiveProbeRefresh]);

  const deployedNodes = useMemo(() => activeDeployment?.nodes ?? [], [activeDeployment]);
  const deployableLinks = useMemo(
    () => (activeTopology?.links ?? []).filter((l) => l.kind !== "logical"),
    [activeTopology]
  );

  const nodeNameMap = useMemo(() => {
    const map: Record<string, string> = {};
    for (const n of deployedNodes) {
      map[n.node_id] = n.node_name;
    }
    for (const n of activeTopology?.nodes ?? []) {
      map[n.id] = n.name;
    }
    return map;
  }, [deployedNodes, activeTopology]);

  const effectiveLinkId = selectedLinkId || deployableLinks[0]?.id || "";
  const clientNodes = useMemo(
    () => deployedNodes.filter((n) => n.kind === "tor_client"),
    [deployedNodes]
  );
  const serverNodes = useMemo(
    () => deployedNodes.filter((n) => n.kind === "server" || n.kind === "onion_service"),
    [deployedNodes]
  );
  const effectiveProbeSource = probeSourceId || clientNodes[0]?.node_id || deployedNodes[0]?.node_id || "";
  const effectiveProbeTarget = probeTargetId || serverNodes[0]?.node_id || "";
  const effectivePartA = partNodeA || clientNodes[0]?.node_id || deployedNodes[0]?.node_id || "";
  const effectivePartB = partNodeB || serverNodes[0]?.node_id || deployedNodes[1]?.node_id || "";
  const effectiveFailNode = failNodeId || deployedNodes[0]?.node_id || "";

  const isNamespaced = activeDeployment?.tor_backend === "namespaced";
  const emulationSupported = Boolean(emulation?.emulation_supported && isNamespaced);
  const anyConditionsActive = Boolean(
    (emulation?.conditions?.length ?? 0) > 0 || (emulation?.partitions?.length ?? 0) > 0
  );

  // Merge accumulated chronological probe measurements with live WebSocket series
  const buildSeries = useCallback(
    (metricName: string, transform?: (v: number) => number): [string, number][] => {
      const accumulated = (accumulatedMetrics[metricName] ?? []).map(
        ([ts, v]): [string, number] => [ts, transform ? transform(v) : v]
      );
      const wsPts = (liveSeriesByMetric[metricName] ?? []).map(
        ([ts, v]): [string, number] => [ts, transform ? transform(v) : v]
      );
      const merged = appendMetricPoints(accumulated, wsPts, MAX_METRIC_POINTS);
      return merged;
    },
    [accumulatedMetrics, liveSeriesByMetric]
  );

  const rttSeries = useMemo(() => buildSeries("rtt_ms"), [buildSeries]);
  const torTtfbSeries = useMemo(() => buildSeries("tor_ttfb_ms"), [buildSeries]);
  const goodputMbpsSeries = useMemo(
    () => buildSeries("goodput_bps", (bps) => Number((bps / 1_000_000).toFixed(3))),
    [buildSeries]
  );
  const lossSeries = useMemo(() => buildSeries("loss_pct"), [buildSeries]);
  const jitterSeries = useMemo(() => buildSeries("jitter_ms"), [buildSeries]);
  const circBuildSeries = useMemo<[string, number][]>(() => {
    let merged = appendMetricPoints(accumulatedCircBuild, buildSeries("circ_build_ms"), MAX_METRIC_POINTS);
    const torPts: [string, number][] = [];
    for (const c of torCircuits) {
      if (c.built_at && typeof c.build_time_ms === "number") {
        torPts.push([c.built_at, c.build_time_ms]);
      }
    }
    if (torPts.length > 0) {
      merged = appendMetricPoints(merged, torPts, MAX_METRIC_POINTS);
    }
    return merged;
  }, [accumulatedCircBuild, buildSeries, torCircuits]);

  const effectiveTelemetrySeq = Math.max(
    eventLastSeq,
    geoLastSeq,
    measurements?.as_of_seq ?? 0,
    lastSyncInfo?.seq ?? 0
  );
  const latestProbeTs = useMemo(() => {
    const tails = [
      rttSeries[rttSeries.length - 1]?.[0],
      torTtfbSeries[torTtfbSeries.length - 1]?.[0],
      goodputMbpsSeries[goodputMbpsSeries.length - 1]?.[0],
      lossSeries[lossSeries.length - 1]?.[0],
      jitterSeries[jitterSeries.length - 1]?.[0],
      circBuildSeries[circBuildSeries.length - 1]?.[0],
    ].filter((t): t is string => Boolean(t));
    if (tails.length === 0) return null;
    tails.sort((a, b) => a.localeCompare(b));
    return tails[tails.length - 1];
  }, [rttSeries, torTtfbSeries, goodputMbpsSeries, lossSeries, jitterSeries, circBuildSeries]);

  const handleRunBaselineSuite = async () => {
    if (!requireAuth()) return;
    setBusyAction("baseline");
    setBanner(null);
    try {
      await onyxApi.runBaselineTelemetrySuite({
        topology_id: activeTopology?.id ?? null,
        deployment_id: activeDeployment?.id ?? null,
      });
      await refreshAll();
      emitLabMutation({
        source: "performance_lab",
        action: "run_baseline_suite",
        topologyId: activeTopology?.id ?? null,
      });
      setBanner({
        kind: "ok",
        text: "Executed live RTT, HTTP TTFB/Goodput, UDP Sequence Loss, RFC 3550 Jitter, and Circuit Build probes.",
      });
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Baseline telemetry suite failed",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const chartMarkers: ChartEventMarker[] = useMemo(
    () =>
      (measurements?.emulation_markers ?? []).map((m) => ({
        ts: m.timestamp,
        label: m.label,
        color: m.event_type.includes("cleared") || m.event_type.includes("healed") || m.event_type.includes("recovered")
          ? "#10b981"
          : "#f59e0b",
      })),
    [measurements]
  );

  const latestRtt = rttSeries.length > 0 ? rttSeries[rttSeries.length - 1][1] : null;
  const latestTorTtfb = torTtfbSeries.length > 0 ? torTtfbSeries[torTtfbSeries.length - 1][1] : null;
  const latestGoodput = goodputMbpsSeries.length > 0 ? goodputMbpsSeries[goodputMbpsSeries.length - 1][1] : null;
  const latestLoss = lossSeries.length > 0 ? lossSeries[lossSeries.length - 1][1] : null;
  const latestJitter = jitterSeries.length > 0 ? jitterSeries[jitterSeries.length - 1][1] : null;
  const medianCircBuild = useMemo(
    () => medianValue(circBuildSeries.map(([, v]) => v)),
    [circBuildSeries]
  );

  const handleRunSelfTest = async () => {
    if (!requireAuth()) return;
    setBusyAction("selftest");
    setBanner(null);
    try {
      const res = await onyxApi.runLabdSelfTest();
      setSelfTest(res);
      setBanner({
        kind: res.passed ? "ok" : "error",
        text: res.passed
          ? "onyx-labd self-test passed (ns, bridge/veth, tc netem read-back, nftables lockdown, cleanup)."
          : "onyx-labd self-test reported failures.",
      });
    } catch (err) {
      setBanner({ kind: "error", text: err instanceof Error ? err.message : "Self-test failed" });
    } finally {
      setBusyAction(null);
    }
  };

  const handleRunPreflight = async () => {
    if (!requireAuth()) return;
    const topoId = activeDeployment?.topology_id ?? activeTopology?.id;
    if (!topoId) {
      setBanner({ kind: "error", text: "Select or deploy a topology first to run Preflight Checks 1–7." });
      return;
    }
    setBusyAction("preflight");
    setBanner(null);
    try {
      const res = await onyxApi.runDeploymentPreflight(topoId, activeDeployment?.revision ?? null, true);
      setPreflight(res);
      setBanner({
        kind: res.passed ? "ok" : "error",
        text: res.passed
          ? `Preflight checks passed (${res.tor_backend}, ${res.isolation_level}).`
          : "One or more mandatory preflight checks failed.",
      });
    } catch (err) {
      setBanner({ kind: "error", text: err instanceof Error ? err.message : "Preflight failed" });
    } finally {
      setBusyAction(null);
    }
  };

  const handleApplyConditions = async () => {
    if (!requireAuth() || !effectiveLinkId) return;
    setBusyAction("apply-tc");
    setBanner(null);
    try {
      const parsedRate = rateKbit.trim() ? Math.round(parseNonNegNumber(rateKbit)) : null;
      const res = await onyxApi.applyLinkConditions(effectiveLinkId, {
        deployment_id: activeDeployment?.id ?? null,
        scope,
        conditions: {
          delay_ms: parseNonNegNumber(delayMs),
          jitter_ms: parseNonNegNumber(jitterMs),
          jitter_distribution: jitterDist,
          loss_pct: parseNonNegNumber(lossPct),
          loss_correlation_pct: parseNonNegNumber(lossCorrPct),
          duplicate_pct: parseNonNegNumber(dupPct),
          reorder_pct: parseNonNegNumber(reorderPct),
          corrupt_pct: parseNonNegNumber(corruptPct),
          rate_kbit: parsedRate,
          direction,
        },
      });
      setBanner({
        kind: "ok",
        text: `Applied kernel tc conditions on ${res.node_a_name} ↔ ${res.node_b_name} (read-back verified).`,
      });
      await refreshAll();
      emitLabMutation({
        source: "performance_lab",
        action: "apply_link_conditions",
        target: effectiveLinkId,
        topologyId: activeTopology?.id ?? null,
      });
    } catch (err) {
      setBanner({ kind: "error", text: err instanceof Error ? err.message : "Failed to apply tc conditions" });
    } finally {
      setBusyAction(null);
    }
  };

  const handleClearConditions = async (linkId: string) => {
    if (!requireAuth()) return;
    setBusyAction(`clear-${linkId}`);
    setBanner(null);
    try {
      await onyxApi.clearLinkConditions(linkId, activeDeployment?.id);
      setBanner({ kind: "ok", text: `Cleared kernel tc conditions on link ${linkId}.` });
      await refreshAll();
      emitLabMutation({
        source: "performance_lab",
        action: "clear_link_conditions",
        target: linkId,
        topologyId: activeTopology?.id ?? null,
      });
    } catch (err) {
      setBanner({ kind: "error", text: err instanceof Error ? err.message : "Failed to clear conditions" });
    } finally {
      setBusyAction(null);
    }
  };

  const handleCreatePartition = async () => {
    if (!requireAuth() || !effectivePartA || !effectivePartB) return;
    setBusyAction("partition");
    setBanner(null);
    try {
      const res = await onyxApi.createPartition({
        deployment_id: activeDeployment?.id ?? null,
        set_a: [effectivePartA],
        set_b: [effectivePartB],
      });
      setBanner({
        kind: "ok",
        text: `Applied nftables partition ${res.partition_id} (${res.rules_added} drop rules).`,
      });
      await refreshAll();
      emitLabMutation({
        source: "performance_lab",
        action: "create_partition",
        target: res.partition_id,
        topologyId: activeTopology?.id ?? null,
      });
    } catch (err) {
      setBanner({ kind: "error", text: err instanceof Error ? err.message : "Partition failed" });
    } finally {
      setBusyAction(null);
    }
  };

  const handleHealPartition = async (partitionId: string) => {
    if (!requireAuth()) return;
    setBusyAction(`heal-${partitionId}`);
    setBanner(null);
    try {
      const res = await onyxApi.healPartition(partitionId, activeDeployment?.id);
      setBanner({
        kind: "ok",
        text: `Healed partition ${partitionId} (${res.rules_removed} nftables rules removed).`,
      });
      await refreshAll();
      emitLabMutation({
        source: "performance_lab",
        action: "heal_partition",
        target: partitionId,
        topologyId: activeTopology?.id ?? null,
      });
    } catch (err) {
      setBanner({ kind: "error", text: err instanceof Error ? err.message : "Heal failed" });
    } finally {
      setBusyAction(null);
    }
  };

  const handleFailNode = async () => {
    if (!requireAuth() || !effectiveFailNode) return;
    setBusyAction("fail-node");
    setBanner(null);
    try {
      const res = await onyxApi.failNode(effectiveFailNode, {
        deployment_id: activeDeployment?.id ?? null,
        method: failMethod,
      });
      setBanner({
        kind: "ok",
        text: `Injected '${res.method}' failure on node ${res.node_name}.`,
      });
      await refreshAll();
      emitLabMutation({
        source: "performance_lab",
        action: "fail_node",
        target: res.node_name,
        topologyId: activeTopology?.id ?? null,
      });
    } catch (err) {
      setBanner({ kind: "error", text: err instanceof Error ? err.message : "Failure injection failed" });
    } finally {
      setBusyAction(null);
    }
  };

  const handleRecoverNode = async (nodeId: string) => {
    if (!requireAuth()) return;
    setBusyAction(`recover-${nodeId}`);
    setBanner(null);
    try {
      const res = await onyxApi.recoverNode(nodeId, activeDeployment?.id);
      setBanner({
        kind: "ok",
        text: `Recovered node ${res.node_name} (measured recovery time: ${res.recovery_ms.toFixed(1)} ms).`,
      });
      await refreshAll();
      emitLabMutation({
        source: "performance_lab",
        action: "recover_node",
        target: res.node_name,
        topologyId: activeTopology?.id ?? null,
      });
    } catch (err) {
      setBanner({ kind: "error", text: err instanceof Error ? err.message : "Recovery failed" });
    } finally {
      setBusyAction(null);
    }
  };

  const handleRunProbe = async () => {
    if (!requireAuth() || !effectiveProbeSource) return;
    setBusyAction("probe");
    setBanner(null);
    try {
      const res = await onyxApi.runTrafficProbe({
        deployment_id: activeDeployment?.id ?? null,
        probe_kind: probeKind,
        source_node_id: effectiveProbeSource,
        target_node_id: effectiveProbeTarget || null,
        count: Math.max(1, Math.round(parseNonNegNumber(probeCount))),
        rate_pps: Math.max(1, Math.round(parseNonNegNumber(probeRatePps))),
        download_bytes: Math.max(1024, Math.round(parseNonNegNumber(probeDownloadBytes))),
        http_path: "/",
      });
      setLastProbe(res);
      setBanner({
        kind: res.result.ok ? "ok" : "error",
        text: res.result.ok
          ? `Probe '${probeKind}' succeeded and persisted ${res.measurements?.length ?? 0} real measurement(s).`
          : `Probe '${probeKind}' failed: ${String(res.result.error ?? "unreachable")}`,
      });
      await refreshAll();
      emitLabMutation({
        source: "performance_lab",
        action: `run_probe:${probeKind}`,
        target: effectiveProbeSource,
        topologyId: activeTopology?.id ?? null,
      });
    } catch (err) {
      setBanner({ kind: "error", text: err instanceof Error ? err.message : "Probe execution failed" });
    } finally {
      setBusyAction(null);
    }
  };

  const handleStartGenerator = async () => {
    if (!requireAuth() || !effectiveProbeSource) return;
    setBusyAction("start-gen");
    setBanner(null);
    try {
      const res = await onyxApi.startTrafficGenerator({
        deployment_id: activeDeployment?.id ?? null,
        source_node_id: effectiveProbeSource,
        target_node_id: effectiveProbeTarget || null,
        transport: genTransport,
        path: genPath,
        pattern: genPattern,
        rate_rps: Math.max(0.1, parseNonNegNumber(genRateRps)),
        payload_bytes: Math.max(64, Math.round(parseNonNegNumber(probeDownloadBytes))),
        duration_s: 120,
        seed: Math.round(parseNonNegNumber(genSeed)),
      });
      setBanner({
        kind: "ok",
        text: `Started deterministic traffic generator ${res.id} (${res.transport} over ${res.path}, seed=${res.seed}).`,
      });
      await refreshAll();
    } catch (err) {
      setBanner({ kind: "error", text: err instanceof Error ? err.message : "Generator start failed" });
    } finally {
      setBusyAction(null);
    }
  };

  const handleStopGenerator = async (genId: string) => {
    if (!requireAuth()) return;
    setBusyAction(`stop-gen-${genId}`);
    setBanner(null);
    try {
      await onyxApi.stopTrafficGenerator(genId);
      setBanner({ kind: "ok", text: `Stopped traffic generator ${genId}.` });
      await refreshAll();
    } catch (err) {
      setBanner({ kind: "error", text: err instanceof Error ? err.message : "Failed to stop generator" });
    } finally {
      setBusyAction(null);
    }
  };

  const displayedPreflight = preflight ?? (activeDeployment?.preflight as PreflightResponse | null) ?? null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">Performance Laboratory</h2>
          <p className="mt-0.5 text-xs text-slate-400">
            Kernel network emulation (Linux namespaces, tc netem/tbf/htb, nftables partitions), active
            RTT/loss/goodput probes, deterministic traffic generators, and live measurement charts.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={busyAction !== null}
            data-testid="perf-run-baseline-suite-btn"
            onClick={() => void handleRunBaselineSuite()}
            className="rounded border border-emerald-500/80 bg-emerald-950/60 px-3 py-1.5 text-xs font-semibold text-emerald-200 hover:bg-emerald-900/70 disabled:opacity-50"
          >
            {busyAction === "baseline" ? "Probing…" : "Run Baseline Telemetry Suite"}
          </button>
          <button
            type="button"
            disabled={busyAction !== null}
            onClick={() => void handleRunPreflight()}
            className="rounded border border-onyx-border bg-onyx-surface px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:border-onyx-accent disabled:opacity-50"
          >
            {busyAction === "preflight" ? "Checking…" : "Run Preflight 1–7"}
          </button>
          <button
            type="button"
            disabled={!capabilities?.labd_reachable || busyAction !== null}
            onClick={() => void handleRunSelfTest()}
            className="rounded border border-cyan-700/70 bg-cyan-950/40 px-2.5 py-1.5 text-xs font-medium text-cyan-200 hover:border-cyan-400 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {busyAction === "selftest" ? "Testing…" : "Run labd Self-Test"}
          </button>
          <button
            type="button"
            onClick={() => void refreshAll()}
            className="rounded border border-onyx-border bg-onyx-surface px-2.5 py-1.5 text-xs font-medium text-slate-300 hover:border-slate-500"
          >
            Refresh
          </button>
        </div>
      </div>

      {banner && (
        <div
          className={`flex items-center justify-between rounded-md border px-3 py-2 text-xs ${
            banner.kind === "error"
              ? "border-rose-700/70 bg-rose-950/60 text-rose-200"
              : "border-cyan-700/60 bg-cyan-950/50 text-cyan-200"
          }`}
        >
          <span>{banner.text}</span>
          <button
            type="button"
            onClick={() => setBanner(null)}
            className="ml-3 text-[11px] underline opacity-80 hover:opacity-100"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Environment & Preflight 1–7 Banner */}
      <Panel
        title="Kernel Emulation Environment & Preflight Isolation Status"
        subtitle={
          emulationSupported
            ? `Active namespaced deployment ${activeDeployment?.id} (${activeDeployment?.lab_cidr}) connected to onyx-labd.`
            : emulation?.reason ??
              capabilities?.features?.traffic_emulation?.reason ??
              "Start onyx-labd and deploy a namespaced topology to enable kernel tc/netem and nftables emulation."
        }
        mode="real"
        source="api:/system/labd + /emulation/state"
        actions={
          <div className="flex items-center gap-2">
            <StatusBadge
              variant={labdStatus?.reachable ? "connected" : "unavailable"}
              label={labdStatus?.reachable ? "LABD ONLINE" : "LABD OFFLINE"}
            />
            <StatusBadge
              variant={emulationSupported ? "running" : "warning"}
              label={emulationSupported ? "NAMESPACED EMULATION" : "EMULATION GATED"}
            />
          </div>
        }
      >
        <div className="grid grid-cols-1 gap-3 text-xs md:grid-cols-3">
          <div className="rounded border border-slate-800 bg-onyx-bg p-3 font-mono">
            <div className="text-[11px] text-slate-400">Active Deployment</div>
            <div className="mt-1 text-slate-200">
              {activeDeployment ? `${activeDeployment.topology_name} (${activeDeployment.tor_backend})` : "—"}
            </div>
            <div className="mt-1 text-[11px] text-slate-500">
              Isolation: {activeDeployment?.isolation_level ?? "—"}
            </div>
          </div>

          <div className="rounded border border-slate-800 bg-onyx-bg p-3 font-mono">
            <div className="text-[11px] text-slate-400">onyx-labd Socket & Inventory</div>
            <div className="mt-1 truncate text-slate-200" title={labdStatus?.socket ?? ""}>
              {labdStatus?.socket ?? capabilities?.labd_socket ?? "—"}
            </div>
            <div className="mt-1 text-[11px] text-slate-400">
              Namespaces: {Array.isArray(labdStatus?.inventory?.namespaces) ? labdStatus.inventory.namespaces.length : "—"} ·
              Processes: {Array.isArray(labdStatus?.inventory?.processes) ? labdStatus.inventory.processes.length : "—"}
            </div>
          </div>

          <div className="rounded border border-slate-800 bg-onyx-bg p-3 font-mono">
            <div className="text-[11px] text-slate-400">Active Kernel Conditions</div>
            <div className="mt-1 text-slate-200">
              {emulation?.conditions?.length ?? 0} shaped link(s) · {emulation?.partitions?.length ?? 0} partition(s)
            </div>
            <div className="mt-1 text-[11px] text-slate-400">
              Failed nodes: {emulation?.failed_nodes?.length ?? 0}
            </div>
          </div>
        </div>

        {displayedPreflight && (
          <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {displayedPreflight.checks.map((chk) => (
              <div
                key={chk.check_number}
                className="rounded border border-slate-800 bg-onyx-bg p-2.5 text-[11px]"
              >
                <div className="flex items-center justify-between gap-1 font-mono">
                  <span className="text-slate-300">
                    #{chk.check_number} {chk.name}
                  </span>
                  <StatusBadge
                    variant={
                      chk.status === "pass"
                        ? "ok"
                        : chk.status === "fail"
                          ? "failed"
                          : chk.status === "pending"
                            ? "warning"
                            : "info"
                    }
                    label={chk.status.toUpperCase()}
                  />
                </div>
                <p className="mt-1 text-slate-400">{chk.summary}</p>
              </div>
            ))}
          </div>
        )}

        {selfTest && (
          <div className="mt-3 rounded border border-slate-800 bg-onyx-bg p-2.5 font-mono text-[11px]">
            <div className="flex items-center justify-between">
              <span className="text-slate-300">Latest labd Self-Test ({selfTest.timestamp})</span>
              <StatusBadge
                variant={selfTest.passed ? "ok" : "failed"}
                label={selfTest.passed ? "PASSED" : "FAILED"}
              />
            </div>
            <div className="mt-1.5 flex flex-wrap gap-2">
              {(selfTest.checks ?? []).map((c, idx) => (
                <span
                  key={idx}
                  className={`rounded px-1.5 py-0.5 ${
                    c.passed ? "bg-emerald-950 text-emerald-300" : "bg-rose-950 text-rose-300"
                  }`}
                >
                  {String(c.check)}: {c.passed ? "ok" : "fail"}
                </span>
              ))}
            </div>
          </div>
        )}
      </Panel>

      {/* KPI Metric Tiles — Always "—" when no measurement exists */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
        <MetricTile
          label="Direct RTT"
          value={latestRtt !== null ? `${latestRtt.toFixed(2)} ms` : "—"}
          source="probe:tcp_rtt"
          mode="real"
          conditionsEmulated={anyConditionsActive}
        />
        <MetricTile
          label="Tor TTFB"
          value={latestTorTtfb !== null ? `${latestTorTtfb.toFixed(1)} ms` : "—"}
          source="probe:tor_ttfb"
          mode="real"
          conditionsEmulated={anyConditionsActive}
        />
        <MetricTile
          label="Goodput"
          value={latestGoodput !== null ? `${latestGoodput.toFixed(2)} Mbit/s` : "—"}
          source="probe:http_download"
          mode="real"
          conditionsEmulated={anyConditionsActive}
        />
        <MetricTile
          label="UDP Loss"
          value={latestLoss !== null ? `${latestLoss.toFixed(2)} %` : "—"}
          source="probe:udp_seq"
          mode="real"
          conditionsEmulated={anyConditionsActive}
        />
        <MetricTile
          label="RFC 3550 Jitter"
          value={latestJitter !== null ? `${latestJitter.toFixed(2)} ms` : "—"}
          source="probe:udp_seq"
          mode="real"
          conditionsEmulated={anyConditionsActive}
        />
        <MetricTile
          label="Median Circuit Build"
          value={medianCircBuild !== null ? `${medianCircBuild.toFixed(1)} ms` : "—"}
          source="tor.control:CIRC"
          mode="real"
          conditionsEmulated={anyConditionsActive}
        />
      </div>

      {/* Telemetry Continuity & Event Sync Bar */}
      <div
        data-testid="perf-telemetry-sync-bar"
        className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-slate-800 bg-onyx-panel/80 px-3 py-2 font-mono text-[11px] text-slate-300"
      >
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className="inline-flex items-center gap-1.5 font-semibold text-cyan-300">
            <span
              className={`inline-block h-2 w-2 rounded-full ${
                wsStatus === "connected" ? "animate-pulse bg-emerald-400" : "bg-amber-400"
              }`}
            />
            Telemetry Sync
          </span>
          <span className="text-slate-400">
            seq <strong className="text-slate-200">#{effectiveTelemetrySeq}</strong>
          </span>
          {latestProbeTs && (
            <span className="text-slate-400">
              latest sample{" "}
              <strong className="text-emerald-300">{latestProbeTs.slice(11, 19)} UTC</strong>
            </span>
          )}
          {lastSyncInfo && (
            <span className="text-slate-400">
              last trigger <strong className="text-amber-300">{lastSyncInfo.eventType}</strong>
            </span>
          )}
        </div>
        <button
          type="button"
          data-testid="perf-toggle-auto-probe-btn"
          onClick={() => setLiveProbeStream((v) => !v)}
          className={`rounded border px-2 py-0.5 text-[10px] font-semibold transition ${
            liveProbeStream
              ? "border-emerald-600/70 bg-emerald-950/60 text-emerald-200 hover:bg-emerald-900/60"
              : "border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200"
          }`}
        >
          Live Probe Stream: {liveProbeStream ? "ON (6s)" : "PAUSED"}
        </button>
      </div>

      {/* Live & Historical Telemetry Charts with Emulation Event Reference Lines */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <LiveTimeSeriesChart
          title="Direct RTT (TCP / UDP Echo)"
          source="probe:tcp_rtt"
          unit="ms"
          mode="real"
          points={rttSeries}
          strokeColor="#22d3ee"
          conditionsEmulated={anyConditionsActive}
          disconnected={wsStatus !== "connected"}
          markers={chartMarkers}
        />
        <LiveTimeSeriesChart
          title="Tor HTTP TTFB (SOCKS5h)"
          source="probe:tor_ttfb"
          unit="ms"
          mode="real"
          points={torTtfbSeries}
          strokeColor="#a78bfa"
          conditionsEmulated={anyConditionsActive}
          disconnected={wsStatus !== "connected"}
          markers={chartMarkers}
        />
        <LiveTimeSeriesChart
          title="Application Goodput (HTTP Download)"
          source="probe:http_download"
          unit="Mbit/s"
          mode="real"
          points={goodputMbpsSeries}
          strokeColor="#34d399"
          conditionsEmulated={anyConditionsActive}
          disconnected={wsStatus !== "connected"}
          markers={chartMarkers}
        />
        <LiveTimeSeriesChart
          title="Packet Loss (UDP Sequence Probes)"
          source="probe:udp_seq"
          unit="%"
          mode="real"
          points={lossSeries}
          strokeColor="#f43f5e"
          conditionsEmulated={anyConditionsActive}
          disconnected={wsStatus !== "connected"}
          markers={chartMarkers}
        />
        <LiveTimeSeriesChart
          title="RFC 3550 Interarrival Jitter"
          source="probe:udp_seq"
          unit="ms"
          mode="real"
          points={jitterSeries}
          strokeColor="#f59e0b"
          conditionsEmulated={anyConditionsActive}
          disconnected={wsStatus !== "connected"}
          markers={chartMarkers}
        />
        <LiveTimeSeriesChart
          title="Tor Circuit Build Time"
          source="tor.control:CIRC"
          unit="ms"
          mode="real"
          points={circBuildSeries}
          strokeColor="#38bdf8"
          conditionsEmulated={anyConditionsActive}
          disconnected={wsStatus !== "connected"}
          markers={chartMarkers}
        />
        <LiveTimeSeriesChart
          title="Host CPU Utilization"
          source="monitor:psutil"
          unit="%"
          mode="real"
          points={cpuSeries}
          yDomain={[0, 100]}
          strokeColor="#60a5fa"
          disconnected={wsStatus !== "connected"}
        />
        <LiveTimeSeriesChart
          title="Host Available RAM"
          source="monitor:psutil"
          unit="MiB"
          mode="real"
          points={ramSeries}
          strokeColor="#2dd4bf"
          disconnected={wsStatus !== "connected"}
        />
      </div>

      {/* Synced Per-Link Geo-Physics & Shaping Overview Matrix */}
      {deployableLinks.length > 0 && (
        <Panel
          title={`Synced Per-Link Geo-Physics & Netem Shaping Matrix (${deployableLinks.length} links)`}
          subtitle="Click any link row to bind it directly into the Link Shaper & Globe selection."
          mode="real"
          source="geo.physics + emulation.netem"
        >
          <DataTable
            rows={deployableLinks}
            rowKey={(l) => l.id}
            selectedKey={effectiveLinkId}
            onRowClick={(l) => {
              setSelectedLinkId(l.id);
              setStoreSelectedLinkId(l.id);
            }}
            searchPlaceholder="Filter link endpoints, cable, satellite, or medium…"
            searchFilter={(l, q) => {
              const phys = geoLinkPhysics[l.id];
              return `${nodeNameMap[l.a] ?? l.a} ${nodeNameMap[l.b] ?? l.b} ${phys?.transport_medium ?? ""} ${phys?.cable_name ?? ""} ${phys?.satellite_name ?? ""}`
                .toLowerCase()
                .includes(q);
            }}
            maxHeightClassName="max-h-56"
            columns={
              [
                {
                  key: "endpoints",
                  header: "Link",
                  sortValue: (l) => `${nodeNameMap[l.a] ?? l.a}-${nodeNameMap[l.b] ?? l.b}`,
                  render: (l) => (
                    <span className="font-mono font-semibold text-cyan-200">
                      {nodeNameMap[l.a] ?? l.a} ↔ {nodeNameMap[l.b] ?? l.b}
                    </span>
                  ),
                },
                {
                  key: "medium",
                  header: "Physical Medium / Binding",
                  sortValue: (l) => geoLinkPhysics[l.id]?.transport_medium ?? l.conditions?.medium ?? "auto",
                  render: (l) => {
                    const phys = geoLinkPhysics[l.id];
                    return (
                      <span className="font-mono text-slate-200">
                        {phys?.transport_medium ?? l.conditions?.medium ?? l.kind}
                        {phys?.cable_name ? ` (${phys.cable_name})` : ""}
                        {phys?.satellite_name ? ` (${phys.satellite_name})` : ""}
                      </span>
                    );
                  },
                },
                {
                  key: "geo_rtt",
                  header: "Geo RTT",
                  align: "right",
                  sortValue: (l) => geoLinkPhysics[l.id]?.rtt_ms ?? 0,
                  render: (l) => (
                    <span className="font-mono text-cyan-300">
                      {geoLinkPhysics[l.id]?.rtt_ms ?? 0} ms
                    </span>
                  ),
                },
                {
                  key: "netem",
                  header: "Configured Shaping",
                  render: (l) => (
                    <span className="font-mono text-[11px] text-amber-300">
                      delay {l.conditions?.delay_ms ?? 0}ms · jitter {l.conditions?.jitter_ms ?? 0}ms · loss{" "}
                      {l.conditions?.loss_pct ?? 0}%
                      {l.conditions?.rate_kbit ? ` · ${l.conditions.rate_kbit}kbit` : ""}
                    </span>
                  ),
                },
              ] as Column<(typeof deployableLinks)[number]>[]
            }
          />
        </Panel>
      )}

      {/* Sortable Persisted & Live Measurements Ledger */}
      <Panel
        title="Live & Persisted Telemetry Ledger"
        subtitle="Sortable per-sample measurement feed across RTT, TTFB, Goodput, Packet Loss, RFC 3550 Jitter, and Circuit Build Time."
        mode="real"
        source="traffic.measurements"
      >
        <DataTable
          rows={(measurements?.measurements ?? []).slice(-120).reverse()}
          rowKey={(r) => r.id}
          searchPlaceholder="Filter metric, phase, or source…"
          searchFilter={(r, q) =>
            `${r.metric} ${r.unit} ${r.source ?? ""} ${r.method ?? ""}`.toLowerCase().includes(q)
          }
          maxHeightClass="max-h-64"
          columns={
            [
              {
                key: "ts",
                header: "UTC Timestamp",
                sortValue: (r) => r.ts,
                render: (r) => <span className="font-mono text-[11px] text-slate-300">{r.ts.slice(11, 19)}</span>,
              },
              {
                key: "metric",
                header: "Metric",
                sortValue: (r) => r.metric,
                render: (r) => <span className="font-mono font-semibold text-cyan-300">{r.metric}</span>,
              },
              {
                key: "value",
                header: "Value",
                align: "right",
                sortValue: (r) => r.value,
                render: (r) => (
                  <span className="font-mono text-emerald-300">
                    {r.metric.includes("bps")
                      ? `${(r.value / 1_000_000).toFixed(3)} Mbit/s`
                      : `${r.value.toFixed(2)} ${r.unit}`}
                  </span>
                ),
              },
              {
                key: "conditions_emulated",
                header: "Shaped",
                sortValue: (r) => (r.conditions_emulated ? 1 : 0),
                render: (r) => (
                  <StatusBadge
                    variant={r.conditions_emulated ? "degraded" : "ok"}
                    label={r.conditions_emulated ? "EMULATED" : "BASELINE"}
                  />
                ),
              },
              {
                key: "mode",
                header: "Mode",
                sortValue: (r) => r.mode,
                render: (r) => (
                  <ProvenanceBadge mode={(r.mode as "real" | "simulated" | "inferred") ?? "real"} />
                ),
              },
            ] as Column<NonNullable<MeasurementsListResponse["measurements"]>[number]>[]
          }
        />
      </Panel>

      {/* Kernel Link Condition Emulator (tc netem / tbf / htb) */}
      <Panel
        title="Kernel Link Condition Emulator (tc netem / tbf / htb)"
        subtitle="Applies kernel traffic control via onyx-labd and reads back `tc -j qdisc show`. Symmetric `both` splits delay/loss cleanly so RTT and round-trip loss match requested totals."
        mode="real"
        source="api:/emulation/links/{link_id}/conditions"
      >
        <div className="grid grid-cols-2 gap-3 text-xs md:grid-cols-4 lg:grid-cols-6">
          <div className="col-span-2">
            <label htmlFor="emu-link-select" className="block text-[11px] text-slate-400">
              Target Deployable Link
            </label>
            <select
              id="emu-link-select"
              disabled={!emulationSupported}
              value={effectiveLinkId}
              onChange={(e) => setSelectedLinkId(e.target.value)}
              className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-xs text-slate-100 disabled:opacity-40"
            >
              {deployableLinks.length === 0 && <option value="">No deployable WAN/LAN links</option>}
              {deployableLinks.map((lnk) => (
                <option key={lnk.id} value={lnk.id}>
                  {nodeNameMap[lnk.a] ?? lnk.a} ↔ {nodeNameMap[lnk.b] ?? lnk.b} ({lnk.kind})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="emu-scope" className="block text-[11px] text-slate-400">
              Scope
            </label>
            <select
              id="emu-scope"
              disabled={!emulationSupported}
              value={scope}
              onChange={(e) => setScope(e.target.value as "link" | "uplink")}
              className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-xs text-slate-100 disabled:opacity-40"
            >
              <option value="link">Pairwise (u32 dst)</option>
              <option value="uplink">Full Uplink (eth0)</option>
            </select>
          </div>

          <div>
            <label htmlFor="emu-dir" className="block text-[11px] text-slate-400">
              Direction
            </label>
            <select
              id="emu-dir"
              disabled={!emulationSupported}
              value={direction}
              onChange={(e) => setDirection(e.target.value as "both" | "a_to_b" | "b_to_a")}
              className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-xs text-slate-100 disabled:opacity-40"
            >
              <option value="both">Both (symmetric)</option>
              <option value="a_to_b">A → B only</option>
              <option value="b_to_a">B → A only</option>
            </select>
          </div>

          <div>
            <label htmlFor="emu-delay" className="block text-[11px] text-slate-400">
              Delay (ms)
            </label>
            <input
              id="emu-delay"
              type="number"
              min="0"
              max="10000"
              step="1"
              disabled={!emulationSupported}
              value={delayMs}
              onChange={(e) => setDelayMs(e.target.value)}
              className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-xs text-slate-100 disabled:opacity-40"
            />
          </div>

          <div>
            <label htmlFor="emu-jitter" className="block text-[11px] text-slate-400">
              Jitter (ms)
            </label>
            <input
              id="emu-jitter"
              type="number"
              min="0"
              max="5000"
              step="1"
              disabled={!emulationSupported}
              value={jitterMs}
              onChange={(e) => setJitterMs(e.target.value)}
              className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-xs text-slate-100 disabled:opacity-40"
            />
          </div>

          <div>
            <label htmlFor="emu-dist" className="block text-[11px] text-slate-400">
              Jitter Distribution
            </label>
            <select
              id="emu-dist"
              disabled={!emulationSupported}
              value={jitterDist}
              onChange={(e) =>
                setJitterDist(e.target.value as "uniform" | "normal" | "pareto" | "paretonormal")
              }
              className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-xs text-slate-100 disabled:opacity-40"
            >
              <option value="normal">normal</option>
              <option value="uniform">uniform</option>
              <option value="pareto">pareto</option>
              <option value="paretonormal">paretonormal</option>
            </select>
          </div>

          <div>
            <label htmlFor="emu-loss" className="block text-[11px] text-slate-400">
              Loss (%)
            </label>
            <input
              id="emu-loss"
              type="number"
              min="0"
              max="100"
              step="0.5"
              disabled={!emulationSupported}
              value={lossPct}
              onChange={(e) => setLossPct(e.target.value)}
              className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-xs text-slate-100 disabled:opacity-40"
            />
          </div>

          <div>
            <label htmlFor="emu-loss-corr" className="block text-[11px] text-slate-400">
              Loss Corr (%)
            </label>
            <input
              id="emu-loss-corr"
              type="number"
              min="0"
              max="100"
              step="1"
              disabled={!emulationSupported}
              value={lossCorrPct}
              onChange={(e) => setLossCorrPct(e.target.value)}
              className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-xs text-slate-100 disabled:opacity-40"
            />
          </div>

          <div>
            <label htmlFor="emu-rate" className="block text-[11px] text-slate-400">
              Rate Cap (kbit/s)
            </label>
            <input
              id="emu-rate"
              type="number"
              min="8"
              placeholder="unlimited"
              disabled={!emulationSupported}
              value={rateKbit}
              onChange={(e) => setRateKbit(e.target.value)}
              className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-xs text-slate-100 disabled:opacity-40"
            />
          </div>

          <div>
            <label htmlFor="emu-dup" className="block text-[11px] text-slate-400">
              Duplicate (%)
            </label>
            <input
              id="emu-dup"
              type="number"
              min="0"
              max="100"
              step="0.5"
              disabled={!emulationSupported}
              value={dupPct}
              onChange={(e) => setDupPct(e.target.value)}
              className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-xs text-slate-100 disabled:opacity-40"
            />
          </div>

          <div>
            <label htmlFor="emu-reorder" className="block text-[11px] text-slate-400">
              Reorder (%)
            </label>
            <input
              id="emu-reorder"
              type="number"
              min="0"
              max="100"
              step="0.5"
              disabled={!emulationSupported}
              value={reorderPct}
              onChange={(e) => setReorderPct(e.target.value)}
              className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-xs text-slate-100 disabled:opacity-40"
            />
          </div>

          <div>
            <label htmlFor="emu-corrupt" className="block text-[11px] text-slate-400">
              Corrupt (%)
            </label>
            <input
              id="emu-corrupt"
              type="number"
              min="0"
              max="100"
              step="0.5"
              disabled={!emulationSupported}
              value={corruptPct}
              onChange={(e) => setCorruptPct(e.target.value)}
              className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-xs text-slate-100 disabled:opacity-40"
            />
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={!emulationSupported || !effectiveLinkId || busyAction !== null}
            onClick={() => void handleApplyConditions()}
            className="rounded bg-onyx-accent px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-300 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {busyAction === "apply-tc" ? "Applying…" : "Apply Kernel Conditions"}
          </button>
          <button
            type="button"
            disabled={!emulationSupported || !effectiveLinkId || busyAction !== null}
            onClick={() => void handleClearConditions(effectiveLinkId)}
            className="rounded border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-40"
          >
            Clear Selected Link
          </button>
        </div>

        {(emulation?.conditions?.length ?? 0) > 0 && (
          <div className="mt-4 space-y-2">
            <div className="font-mono text-[11px] uppercase tracking-wider text-slate-400">
              Active Conditions & Live `tc -j` Read-Back
            </div>
            {(emulation?.conditions ?? []).map((item) => {
              const linkId = String(item.link_id ?? "");
              return (
                <div
                  key={linkId}
                  className="rounded border border-amber-700/50 bg-onyx-bg p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 font-mono text-amber-200">
                      <span>
                        {String(item.node_a_name ?? item.node_a)} ↔{" "}
                        {String(item.node_b_name ?? item.node_b)}
                      </span>
                      <ProvenanceBadge mode="real" conditionsEmulated />
                    </div>
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={() => void handleClearConditions(linkId)}
                      className="rounded border border-slate-700 bg-slate-800 px-2 py-0.5 font-mono text-[11px] text-slate-200 hover:bg-slate-700"
                    >
                      Clear
                    </button>
                  </div>
                  <pre className="mt-2 max-h-36 overflow-auto rounded border border-slate-800 bg-slate-950/80 p-2 font-mono text-[10px] text-slate-300">
                    {JSON.stringify(item.readback, null, 2)}
                  </pre>
                </div>
              );
            })}
          </div>
        )}
      </Panel>

      {/* Network Partitions & Node Failure / Recovery */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Panel
          title="Network Partitions (nftables bridge onyx)"
          subtitle="Drops bidirectional IPv4 frames between node sets on the core L2 bridge; Architect and Globe sever affected arcs live."
          mode="real"
          source="api:/emulation/partitions"
        >
          <div className="grid grid-cols-2 gap-2 text-xs">
            <div>
              <label htmlFor="part-a" className="block text-[11px] text-slate-400">
                Group A Node
              </label>
              <select
                id="part-a"
                disabled={!emulationSupported}
                value={effectivePartA}
                onChange={(e) => setPartNodeA(e.target.value)}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-xs text-slate-100 disabled:opacity-40"
              >
                {deployedNodes.map((n) => (
                  <option key={n.node_id} value={n.node_id}>
                    {n.node_name} ({n.addresses?.[0] ?? n.kind})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="part-b" className="block text-[11px] text-slate-400">
                Group B Node
              </label>
              <select
                id="part-b"
                disabled={!emulationSupported}
                value={effectivePartB}
                onChange={(e) => setPartNodeB(e.target.value)}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-xs text-slate-100 disabled:opacity-40"
              >
                {deployedNodes.map((n) => (
                  <option key={n.node_id} value={n.node_id}>
                    {n.node_name} ({n.addresses?.[0] ?? n.kind})
                  </option>
                ))}
              </select>
            </div>
          </div>

          <button
            type="button"
            disabled={!emulationSupported || !effectivePartA || !effectivePartB || busyAction !== null}
            onClick={() => void handleCreatePartition()}
            className="mt-3 rounded border border-amber-600/80 bg-amber-950/60 px-3 py-1.5 text-xs font-semibold text-amber-200 hover:bg-amber-900/60 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {busyAction === "partition" ? "Applying…" : "Apply Partition"}
          </button>

          <div className="mt-3 space-y-1.5">
            {(emulation?.partitions ?? []).length === 0 ? (
              <div className="font-mono text-[11px] text-slate-500">No active network partitions.</div>
            ) : (
              (emulation?.partitions ?? []).map((p) => {
                const pid = String(p.partition_id ?? "");
                return (
                  <div
                    key={pid}
                    className="flex items-center justify-between rounded border border-amber-800/60 bg-onyx-bg px-2.5 py-2 font-mono text-[11px]"
                  >
                    <span className="text-amber-200">
                      {pid}: [{(p.ips_a as string[] | undefined)?.join(", ")}] ✕ [
                      {(p.ips_b as string[] | undefined)?.join(", ")}]
                    </span>
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={() => void handleHealPartition(pid)}
                      className="rounded border border-emerald-700 bg-emerald-950 px-2 py-0.5 text-emerald-200 hover:bg-emerald-900"
                    >
                      Heal
                    </button>
                  </div>
                );
              })
            )}
          </div>
        </Panel>

        <Panel
          title="Node Failure & Recovery Injection"
          subtitle="Injects kernel link-down or process SIGKILL/SIGTERM faults and measures real recovery time (ms)."
          mode="real"
          source="api:/emulation/nodes/{node_id}/fail"
        >
          <div className="grid grid-cols-2 gap-2 text-xs">
            <div>
              <label htmlFor="fail-node" className="block text-[11px] text-slate-400">
                Target Node
              </label>
              <select
                id="fail-node"
                disabled={!activeDeployment}
                value={effectiveFailNode}
                onChange={(e) => setFailNodeId(e.target.value)}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-xs text-slate-100 disabled:opacity-40"
              >
                {deployedNodes.map((n) => (
                  <option key={n.node_id} value={n.node_id}>
                    {n.node_name} ({n.status})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="fail-method" className="block text-[11px] text-slate-400">
                Fault Method
              </label>
              <select
                id="fail-method"
                disabled={!activeDeployment}
                value={failMethod}
                onChange={(e) => setFailMethod(e.target.value as "link_down" | "sigkill" | "sigterm")}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-xs text-slate-100 disabled:opacity-40"
              >
                <option value="link_down" disabled={!emulationSupported}>
                  link_down (eth0 down)
                </option>
                <option value="sigkill">SIGKILL (process crash)</option>
                <option value="sigterm">SIGTERM (process stop)</option>
              </select>
            </div>
          </div>

          <div className="mt-3 flex flex-wrap gap-2">
            <button
              type="button"
              disabled={!activeDeployment || !effectiveFailNode || busyAction !== null}
              onClick={() => void handleFailNode()}
              className="rounded border border-rose-700 bg-rose-950/70 px-3 py-1.5 text-xs font-semibold text-rose-200 hover:bg-rose-900/70 disabled:cursor-not-allowed disabled:opacity-40"
            >
              Inject Failure
            </button>
            <button
              type="button"
              disabled={!activeDeployment || !effectiveFailNode || busyAction !== null}
              onClick={() => void handleRecoverNode(effectiveFailNode)}
              className="rounded border border-emerald-700 bg-emerald-950/70 px-3 py-1.5 text-xs font-semibold text-emerald-200 hover:bg-emerald-900/70 disabled:cursor-not-allowed disabled:opacity-40"
            >
              Recover Node
            </button>
          </div>

          <div className="mt-3 space-y-1.5">
            {(emulation?.failed_nodes ?? []).length === 0 ? (
              <div className="font-mono text-[11px] text-slate-500">No injected node failures.</div>
            ) : (
              (emulation?.failed_nodes ?? []).map((fn) => {
                const nid = String(fn.node_id ?? "");
                return (
                  <div
                    key={nid}
                    className="flex items-center justify-between rounded border border-rose-800/60 bg-onyx-bg px-2.5 py-2 font-mono text-[11px]"
                  >
                    <span className="text-rose-200">
                      {String(fn.node_name ?? nid)} — {String(fn.method)}
                    </span>
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={() => void handleRecoverNode(nid)}
                      className="rounded border border-emerald-700 bg-emerald-950 px-2 py-0.5 text-emerald-200 hover:bg-emerald-900"
                    >
                      Recover
                    </button>
                  </div>
                );
              })
            )}
          </div>
        </Panel>
      </div>

      {/* Active Probes & Deterministic Traffic Generators */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Panel
          title="Active Measurement Probes (`onyx-probe`)"
          subtitle="Runs real TCP RTT, sequenced UDP loss/jitter, HTTP goodput, or Tor SOCKS5h TTFB probes and persists measurements."
          mode="real"
          source="api:/traffic/probes"
        >
          <div className="grid grid-cols-2 gap-2 text-xs">
            <div>
              <label htmlFor="probe-kind" className="block text-[11px] text-slate-400">
                Probe Type
              </label>
              <select
                id="probe-kind"
                disabled={!activeDeployment}
                value={probeKind}
                onChange={(e) =>
                  setProbeKind(e.target.value as "tcp_rtt" | "udp_seq" | "http_download" | "tor_ttfb")
                }
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-xs text-slate-100 disabled:opacity-40"
              >
                <option value="tcp_rtt">Direct TCP RTT (echo)</option>
                <option value="udp_seq" disabled={!emulationSupported}>
                  UDP Loss & RFC 3550 Jitter
                </option>
                <option value="http_download">HTTP Goodput Download</option>
                <option value="tor_ttfb">Tor SOCKS5h TTFB</option>
              </select>
            </div>
            <div>
              <label htmlFor="probe-src" className="block text-[11px] text-slate-400">
                Source Node
              </label>
              <select
                id="probe-src"
                disabled={!activeDeployment}
                value={effectiveProbeSource}
                onChange={(e) => setProbeSourceId(e.target.value)}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-xs text-slate-100 disabled:opacity-40"
              >
                {deployedNodes.map((n) => (
                  <option key={n.node_id} value={n.node_id}>
                    {n.node_name} ({n.kind})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="probe-dst" className="block text-[11px] text-slate-400">
                Target Server / Onion
              </label>
              <select
                id="probe-dst"
                disabled={!activeDeployment}
                value={effectiveProbeTarget}
                onChange={(e) => setProbeTargetId(e.target.value)}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-xs text-slate-100 disabled:opacity-40"
              >
                {serverNodes.map((n) => (
                  <option key={n.node_id} value={n.node_id}>
                    {n.node_name} ({n.onion_address ?? n.addresses?.[0] ?? n.kind})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="probe-count" className="block text-[11px] text-slate-400">
                Probe Count / Bytes
              </label>
              {probeKind === "http_download" ? (
                <input
                  id="probe-count"
                  type="number"
                  min="1024"
                  value={probeDownloadBytes}
                  onChange={(e) => setProbeDownloadBytes(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-xs text-slate-100"
                />
              ) : (
                <div className="mt-1 flex gap-1.5">
                  <input
                    id="probe-count"
                    type="number"
                    min="1"
                    max="5000"
                    value={probeCount}
                    onChange={(e) => setProbeCount(e.target.value)}
                    className="w-1/2 rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-xs text-slate-100"
                    title="Count"
                  />
                  {probeKind === "udp_seq" && (
                    <input
                      type="number"
                      min="1"
                      max="5000"
                      value={probeRatePps}
                      onChange={(e) => setProbeRatePps(e.target.value)}
                      className="w-1/2 rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-xs text-slate-100"
                      title="Rate (pps)"
                    />
                  )}
                </div>
              )}
            </div>
          </div>

          <button
            type="button"
            disabled={!activeDeployment || !effectiveProbeSource || busyAction !== null}
            onClick={() => void handleRunProbe()}
            className="mt-3 rounded bg-onyx-accent px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-300 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {busyAction === "probe" ? "Probing…" : "Run Active Probe"}
          </button>

          {lastProbe && (
            <pre className="mt-3 max-h-44 overflow-auto rounded border border-slate-800 bg-onyx-bg p-2.5 font-mono text-[10px] text-slate-300">
              {JSON.stringify(lastProbe.result, null, 2)}
            </pre>
          )}
        </Panel>

        <Panel
          title="Deterministic Traffic Generators (`onyx-trafficgen`)"
          subtitle="Runs seeded continuous, bursty, or Poisson traffic inside client namespaces. UDP is restricted to the direct path."
          mode="real"
          source="api:/traffic/generators"
        >
          <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-3">
            <div>
              <label htmlFor="gen-transport" className="block text-[11px] text-slate-400">
                Transport
              </label>
              <select
                id="gen-transport"
                disabled={!emulationSupported}
                value={genTransport}
                onChange={(e) => setGenTransport(e.target.value as "http" | "tcp" | "udp")}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-xs text-slate-100 disabled:opacity-40"
              >
                <option value="http">HTTP</option>
                <option value="tcp">TCP Echo</option>
                <option value="udp" disabled={genPath !== "direct"}>
                  UDP (direct only)
                </option>
              </select>
            </div>
            <div>
              <label htmlFor="gen-path" className="block text-[11px] text-slate-400">
                Path
              </label>
              <select
                id="gen-path"
                disabled={!emulationSupported}
                value={genPath}
                onChange={(e) => {
                  const next = e.target.value as "direct" | "tor_socks" | "onion";
                  setGenPath(next);
                  if (next !== "direct" && genTransport === "udp") {
                    setGenTransport("http");
                  }
                }}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-xs text-slate-100 disabled:opacity-40"
              >
                <option value="direct">Direct (Lab IP)</option>
                <option value="tor_socks">Tor SOCKS5h</option>
                <option value="onion">v3 Onion (.onion)</option>
              </select>
            </div>
            <div>
              <label htmlFor="gen-pattern" className="block text-[11px] text-slate-400">
                Pattern
              </label>
              <select
                id="gen-pattern"
                disabled={!emulationSupported}
                value={genPattern}
                onChange={(e) => setGenPattern(e.target.value as "continuous" | "bursty" | "poisson")}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-xs text-slate-100 disabled:opacity-40"
              >
                <option value="continuous">Continuous</option>
                <option value="bursty">Bursty</option>
                <option value="poisson">Poisson</option>
              </select>
            </div>
            <div>
              <label htmlFor="gen-rate" className="block text-[11px] text-slate-400">
                Rate (req/s)
              </label>
              <input
                id="gen-rate"
                type="number"
                min="0.1"
                max="50"
                step="0.5"
                disabled={!emulationSupported}
                value={genRateRps}
                onChange={(e) => setGenRateRps(e.target.value)}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-xs text-slate-100 disabled:opacity-40"
              />
            </div>
            <div>
              <label htmlFor="gen-seed" className="block text-[11px] text-slate-400">
                Seed
              </label>
              <input
                id="gen-seed"
                type="number"
                min="0"
                disabled={!emulationSupported}
                value={genSeed}
                onChange={(e) => setGenSeed(e.target.value)}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-xs text-slate-100 disabled:opacity-40"
              />
            </div>
          </div>

          <button
            type="button"
            disabled={!emulationSupported || !effectiveProbeSource || busyAction !== null}
            onClick={() => void handleStartGenerator()}
            className="mt-3 rounded border border-cyan-600 bg-cyan-950/70 px-3 py-1.5 text-xs font-semibold text-cyan-200 hover:bg-cyan-900 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {busyAction === "start-gen" ? "Starting…" : "Start Traffic Generator"}
          </button>

          <div className="mt-3 space-y-1.5">
            {(generators?.generators ?? []).length === 0 ? (
              <div className="font-mono text-[11px] text-slate-500">No active traffic generators.</div>
            ) : (
              (generators?.generators ?? []).map((g) => (
                <div
                  key={g.id}
                  className="flex items-center justify-between rounded border border-slate-800 bg-onyx-bg px-2.5 py-2 font-mono text-[11px]"
                >
                  <div className="text-slate-200">
                    {g.id} · {g.transport}/{g.path} ({g.pattern}, seed={g.seed}) · {g.samples_recorded}{" "}
                    samples
                  </div>
                  <button
                    type="button"
                    disabled={busyAction !== null}
                    onClick={() => void handleStopGenerator(g.id)}
                    className="rounded border border-rose-700 bg-rose-950 px-2 py-0.5 text-rose-200 hover:bg-rose-900"
                  >
                    Stop
                  </button>
                </div>
              ))
            )}
          </div>
        </Panel>
      </div>

      {/* Phase 14: Conflux Multipath (Proposal 329) Live Throughput Gains & Geo-Physics */}
      <Panel
        title="Conflux Multipath (Proposal 329) — Dual-Leg Throughput Gains"
        subtitle="Two disjoint Guard→Middle paths converging on a shared Exit node, with live single-leg vs. combined throughput and fiber/orbital propagation physics."
        mode={geoConflux.mode ?? "simulated"}
        source="api:/geo/conflux"
      >
        <div className="space-y-3" data-testid="perf-conflux-panel">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              {geoConflux.enabled ? (
                <button
                  type="button"
                  disabled={geoMutating}
                  data-testid="perf-conflux-disable-btn"
                  onClick={() => {
                    if (!requireAuth()) return;
                    void disableConflux();
                  }}
                  className="rounded border border-rose-600 bg-rose-950/60 px-3 py-1.5 font-mono text-xs font-semibold text-rose-200 hover:bg-rose-900 disabled:opacity-40"
                >
                  Disable Conflux Dual-Leg
                </button>
              ) : (
                <button
                  type="button"
                  disabled={geoMutating || !activeTopology}
                  data-testid="perf-conflux-enable-btn"
                  onClick={() => {
                    if (!requireAuth()) return;
                    void enableConflux(activeTopology?.id ?? null).then(() => void refreshAll());
                  }}
                  className="rounded border border-fuchsia-500 bg-fuchsia-950/70 px-3 py-1.5 font-mono text-xs font-semibold text-fuchsia-100 hover:bg-fuchsia-900 disabled:opacity-40"
                >
                  Enable Conflux Multipath (2× Disjoint Legs)
                </button>
              )}
              {activeTopology && (
                <button
                  type="button"
                  disabled={geoMutating}
                  onClick={() => {
                    if (!requireAuth()) return;
                    void applyDistancePhysics(activeTopology.id).then(() => void refreshAll());
                  }}
                  className="rounded border border-cyan-600 bg-cyan-950/60 px-3 py-1.5 font-mono text-xs font-semibold text-cyan-200 hover:bg-cyan-900 disabled:opacity-40"
                >
                  Enforce Geo Distance Physics (tc netem)
                </button>
              )}
            </div>
            <StatusBadge
              variant={geoConflux.enabled ? "running" : "defined"}
              label={geoConflux.enabled ? "CONFLUX ACTIVE" : "SINGLE-PATH"}
            />
          </div>

          {geoConflux.enabled ? (
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
              <MetricTile
                label="Leg A Throughput"
                value={
                  geoConflux.leg_a_throughput_mbps !== undefined
                    ? `${geoConflux.leg_a_throughput_mbps} Mbps`
                    : null
                }
                subtitle={
                  geoConflux.leg_a_rtt_ms !== undefined ? `RTT ${geoConflux.leg_a_rtt_ms} ms` : undefined
                }
                source="geo.conflux:leg_a"
                mode={geoConflux.mode ?? "simulated"}
                accent="cyan"
              />
              <MetricTile
                label="Leg B Throughput"
                value={
                  geoConflux.leg_b_throughput_mbps !== undefined
                    ? `${geoConflux.leg_b_throughput_mbps} Mbps`
                    : null
                }
                subtitle={
                  geoConflux.leg_b_rtt_ms !== undefined ? `RTT ${geoConflux.leg_b_rtt_ms} ms` : undefined
                }
                source="geo.conflux:leg_b"
                mode={geoConflux.mode ?? "simulated"}
                accent="cyan"
              />
              <MetricTile
                label="Combined Conflux"
                value={
                  geoConflux.combined_throughput_mbps !== undefined
                    ? `${geoConflux.combined_throughput_mbps} Mbps`
                    : null
                }
                subtitle="Dual-leg aggregated"
                source="geo.conflux:combined"
                mode={geoConflux.mode ?? "simulated"}
                accent="emerald"
              />
              <MetricTile
                label="Multipath Gain"
                value={geoConflux.gain_pct !== undefined ? `+${geoConflux.gain_pct}%` : null}
                subtitle="vs. single best leg"
                source="geo.conflux:gain"
                mode={geoConflux.mode ?? "simulated"}
                accent="emerald"
              />
            </div>
          ) : (
            <div className="font-mono text-xs text-slate-500">
              Enable Conflux Multipath above (or from Globe Mode) to split traffic across two
              disjoint Guard→Middle paths converging on a shared Exit and measure dual-leg
              throughput gains.
            </div>
          )}
        </div>
      </Panel>

      {/* Live Namespace Interface Counters */}
      <Panel
        title="Namespace Interface Counters (`labd.iface:counters`)"
        subtitle="Kernel RX/TX byte, packet, and drop counters read from each deployed namespace's `eth0` interface."
        mode="real"
        source="api:/traffic/interface-counters"
      >
        {(ifaceCounters?.interfaces ?? []).length === 0 ? (
          <div className="font-mono text-xs text-slate-500">
            {ifaceCounters?.supported
              ? "No interfaces reported yet."
              : "Interface counters require an active namespaced deployment via onyx-labd."}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left font-mono text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-[11px] text-slate-400">
                  <th className="py-1.5 pr-3">Node</th>
                  <th className="py-1.5 pr-3">Namespace</th>
                  <th className="py-1.5 pr-3">IPv4</th>
                  <th className="py-1.5 pr-3">State</th>
                  <th className="py-1.5 pr-3">RX</th>
                  <th className="py-1.5 pr-3">TX</th>
                  <th className="py-1.5">Drops</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70 text-slate-200">
                {(ifaceCounters?.interfaces ?? []).map((row) => (
                  <tr key={row.node_id}>
                    <td className="py-1.5 pr-3">{row.node_name}</td>
                    <td className="py-1.5 pr-3 text-slate-400">{row.netns}</td>
                    <td className="py-1.5 pr-3 text-cyan-300">{row.address}</td>
                    <td className="py-1.5 pr-3">
                      <StatusBadge
                        variant={row.operstate === "UP" ? "running" : "failed"}
                        label={row.operstate}
                      />
                    </td>
                    <td className="py-1.5 pr-3">
                      {formatBytes(row.rx_bytes)} ({row.rx_packets} pkt)
                    </td>
                    <td className="py-1.5 pr-3">
                      {formatBytes(row.tx_bytes)} ({row.tx_packets} pkt)
                    </td>
                    <td className="py-1.5 text-slate-400">
                      {row.rx_dropped} / {row.tx_dropped}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}
