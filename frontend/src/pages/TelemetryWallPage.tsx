import { useEffect, useMemo } from "react";
import {
  Anchor,
  Columns2,
  Cpu,
  Globe2,
  Layers,
  Lock,
  Radar,
  RefreshCw,
  Satellite,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ProvenanceBadge } from "../components/ProvenanceBadge";
import { Panel, StatusBadge } from "../components/ui";
import { useEventStore } from "../stores/eventStore";
import { useGeoStore } from "../stores/geoStore";
import { useMetricsStore } from "../stores/metricsStore";
import { useSystemStore } from "../stores/systemStore";
import { useTelemetryWallStore } from "../stores/telemetryWallStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type { ProvenanceMode, TunnelTransportId } from "../types/api";

function formatSignedDelta(delta: number, unit: string, decimals = 1): string {
  if (!Number.isFinite(delta) || Math.abs(delta) < 0.01) {
    return `±0${unit ? ` ${unit}` : ""}`;
  }
  const sign = delta > 0 ? "+" : "";
  const txt = delta.toFixed(decimals).replace(/\.0+$/, "");
  return `${sign}${txt}${unit ? ` ${unit}` : ""}`;
}

function formatUtcTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso.slice(11, 19) || iso;
  return `${parsed.toISOString().slice(11, 19)} UTC`;
}

function shortMarkerLabel(eventType: string): string {
  if (eventType.includes("cable_toggled")) return "geo_cable_toggled";
  if (eventType.includes("physics_applied")) return "geo_physics_applied";
  if (eventType.includes("bgp_hijack")) return "bgp_hijack";
  if (eventType.includes("onion_pow") || eventType.includes("onion_intro_flood")) return "equix_pow";
  return eventType.replace("emulation.", "").replace("geo.", "");
}

const PROTOCOL_TRACK_SPECS: Array<{
  id: TunnelTransportId;
  title: string;
}> = [
  { id: "none", title: "Plain Tor Bridge" },
  { id: "obfs4", title: "obfs4" },
  { id: "webtunnel", title: "WebTunnel" },
  { id: "snowflake", title: "Snowflake" },
];

const ROLE_ORDER = ["client", "guard", "middle", "exit", "bridge", "onion_service"] as const;

export function TelemetryWallPage() {
  const capabilities = useSystemStore((s) => s.capabilities);
  const wsStatus = useUiStore((s) => s.wsStatus);
  const globeSplitView = useUiStore((s) => s.globeSplitView);
  const toggleGlobeSplitView = useUiStore((s) => s.toggleGlobeSplitView);
  const selectInspection = useUiStore((s) => s.selectInspection);
  const setSelectedCircuitId = useUiStore((s) => s.setSelectedCircuitId);
  const setSelectedCableId = useUiStore((s) => s.setSelectedCableId);
  const setSelectedSatelliteId = useUiStore((s) => s.setSelectedSatelliteId);

  const activeTopology = useTopologyStore((s) => s.activeTopology);
  const activeTopologyId = useTopologyStore((s) => s.activeTopologyId);
  const nodesMap = useTopologyStore((s) => s.nodes);
  const setSelectedLinkId = useTopologyStore((s) => s.setSelectedLinkId);

  const activeDeployment = useTorStore((s) => s.activeDeployment);
  const torCircuits = useTorStore((s) => s.circuits);
  const torStreams = useTorStore((s) => s.streams);
  const tunnelLab = useTorStore((s) => s.tunnelLab);
  const transports = useTorStore((s) => s.transports);

  const geoCables = useGeoStore((s) => s.cables);
  const geoSatellites = useGeoStore((s) => s.satellites);
  const geoNodes = useGeoStore((s) => s.nodes);
  const geoLinkPhysics = useGeoStore((s) => s.linkPhysics);
  const geoOnionPow = useGeoStore((s) => s.onionPow);
  const geoCircuitPadding = useGeoStore((s) => s.circuitPadding);
  const focusCamera = useGeoStore((s) => s.focusCamera);

  const events = useEventStore((s) => s.events);
  const eventLastSeq = useEventStore((s) => s.lastSeq);
  const liveSeriesByMetric = useMetricsStore((s) => s.seriesByMetric);

  const impactReport = useTelemetryWallStore((s) => s.impactReport);
  const labdStatus = useTelemetryWallStore((s) => s.labdStatus);
  const measurements = useTelemetryWallStore((s) => s.measurements);
  const baselineSnapshot = useTelemetryWallStore((s) => s.baselineSnapshot);
  const latestSnapshot = useTelemetryWallStore((s) => s.latestSnapshot);
  const changedFields = useTelemetryWallStore((s) => s.changedFields);
  const highlightedKeys = useTelemetryWallStore((s) => s.highlightedKeys);
  const lastMutationMeta = useTelemetryWallStore((s) => s.lastMutationMeta);
  const syncing = useTelemetryWallStore((s) => s.syncing);
  const syncAllTelemetry = useTelemetryWallStore((s) => s.syncAllTelemetry);
  const freezeBaseline = useTelemetryWallStore((s) => s.freezeBaseline);
  const clearDiffs = useTelemetryWallStore((s) => s.clearDiffs);

  // Initial sync + periodic read-only refresh every 6s
  useEffect(() => {
    void syncAllTelemetry(activeTopologyId);
    const timer = window.setInterval(() => {
      void syncAllTelemetry(activeTopologyId);
    }, 6000);
    return () => window.clearInterval(timer);
  }, [activeTopologyId, syncAllTelemetry]);

  const isHighlighted = (key: string): boolean => Boolean(highlightedKeys[key]);

  const isDeployed = Boolean(activeDeployment && activeDeployment.status !== "stopped");
  const isNamespaced = Boolean(isDeployed && activeDeployment?.tor_backend === "namespaced");
  const primaryNetworkMode: ProvenanceMode = isNamespaced ? "real" : "simulated";
  const namespaceCount = Array.isArray(labdStatus?.inventory?.namespaces)
    ? labdStatus.inventory.namespaces.length
    : 0;
  const processCount = Array.isArray(labdStatus?.inventory?.processes)
    ? labdStatus.inventory.processes.length
    : activeDeployment?.nodes?.length ?? 0;

  const effectiveTopoId =
    impactReport?.topology_id ?? activeTopologyId ?? latestSnapshot?.topologyId ?? null;
  const effectiveSeq = Math.max(
    eventLastSeq,
    impactReport?.as_of_seq ?? 0,
    latestSnapshot?.seq ?? 0
  );
  const deltaSeq = baselineSnapshot ? effectiveSeq - baselineSnapshot.seq : 0;

  // Section 2: 6 KPI values + delta_vs_baseline
  const activeEventsFlows = events.length + torStreams.length;
  const runningTunnels = (tunnelLab?.sessions ?? []).filter(
    (s) => s.status === "running" || s.status === "degraded"
  ).length;
  const activeCircuitsAndTunnels = torCircuits.length + runningTunnels;
  const availabilityScorePct = impactReport?.summary
    ? Number(impactReport.summary.availability_score_pct)
    : latestSnapshot?.availabilityScorePct ?? 100;
  const meanRttShiftMs = impactReport?.summary
    ? Number(impactReport.summary.latency_delta_ms)
    : latestSnapshot?.meanRttShiftMs ?? 0;
  const severedReroutedLinks = impactReport?.summary
    ? Number(impactReport.summary.severed_links) + Number(impactReport.summary.rerouted_links)
    : latestSnapshot?.severedReroutedLinks ?? 0;
  const meanPacketLossPct = impactReport?.summary
    ? Number(impactReport.summary.avg_loss_pct)
    : latestSnapshot?.meanPacketLossPct ?? 0;
  const legitSurvivalPct = Number(geoOnionPow?.legit_survival_pct ?? 100);

  const kpiCards = useMemo(
    () => [
      {
        key: "kpi.events_flows",
        label: "Active Events / Flows",
        value: `${activeEventsFlows}`,
        sub: `${events.length} evts · ${torStreams.length} streams`,
        delta: baselineSnapshot
          ? formatSignedDelta(activeEventsFlows - baselineSnapshot.activeEventsFlows, "", 0)
          : "baseline",
        mode: "real" as ProvenanceMode,
        source: "eventStore + api:/tor/streams",
      },
      {
        key: "kpi.circuits_tunnels",
        label: "Active Circuits & Tunnels",
        value: `${activeCircuitsAndTunnels}`,
        sub: `${torCircuits.length} circs · ${runningTunnels} tunnels`,
        delta: baselineSnapshot
          ? formatSignedDelta(
              activeCircuitsAndTunnels - baselineSnapshot.activeCircuitsAndTunnels,
              "",
              0
            )
          : "baseline",
        mode: (isDeployed ? "real" : "simulated") as ProvenanceMode,
        source: "api:/tor/circuits + /protocols/tunnels/state",
      },
      {
        key: "kpi.availability",
        label: "Availability Score",
        value: `${availabilityScorePct.toFixed(1)}%`,
        sub: `${impactReport?.summary?.affected_countries ?? 0} countries tracked`,
        delta: baselineSnapshot
          ? formatSignedDelta(availabilityScorePct - baselineSnapshot.availabilityScorePct, "%", 1)
          : "baseline",
        mode: "inferred" as ProvenanceMode,
        source: "api:/geo/impact",
      },
      {
        key: "kpi.rtt_shift",
        label: "Mean RTT Shift",
        value: `${meanRttShiftMs >= 0 ? "+" : ""}${meanRttShiftMs.toFixed(1)} ms`,
        sub: `base ${(impactReport?.summary?.avg_baseline_rtt_ms ?? 0).toFixed(1)} → cur ${(impactReport?.summary?.avg_current_rtt_ms ?? 0).toFixed(1)} ms`,
        delta: baselineSnapshot
          ? formatSignedDelta(meanRttShiftMs - baselineSnapshot.meanRttShiftMs, "ms", 1)
          : "baseline",
        mode: primaryNetworkMode,
        source: "api:/geo/impact + geo.physics",
      },
      {
        key: "kpi.severed_rerouted",
        label: "Severed / Rerouted Links",
        value: `${severedReroutedLinks}`,
        sub: `${impactReport?.summary?.severed_links ?? 0} cut · ${impactReport?.summary?.rerouted_links ?? 0} rerouted`,
        delta: baselineSnapshot
          ? formatSignedDelta(
              severedReroutedLinks - baselineSnapshot.severedReroutedLinks,
              "",
              0
            )
          : "baseline",
        mode: primaryNetworkMode,
        source: "api:/geo/impact",
      },
      {
        key: "kpi.loss_survival",
        label: "Packet Loss / Legit Survival",
        value: `${meanPacketLossPct.toFixed(1)}% / ${legitSurvivalPct.toFixed(0)}%`,
        sub: geoOnionPow?.flood_active
          ? `Onion flood active · PoW ${geoOnionPow.pow_enabled ? "ON" : "OFF"}`
          : "Nominal intro queue",
        delta: baselineSnapshot
          ? `loss ${formatSignedDelta(meanPacketLossPct - baselineSnapshot.meanPacketLossPct, "%", 1)} · surv ${formatSignedDelta(legitSurvivalPct - baselineSnapshot.legitSurvivalPct, "%", 0)}`
          : "baseline",
        mode: "inferred" as ProvenanceMode,
        source: "api:/geo/impact + onion.pow",
      },
    ],
    [
      activeEventsFlows,
      events.length,
      torStreams.length,
      activeCircuitsAndTunnels,
      torCircuits.length,
      runningTunnels,
      availabilityScorePct,
      impactReport,
      meanRttShiftMs,
      severedReroutedLinks,
      meanPacketLossPct,
      legitSurvivalPct,
      geoOnionPow,
      baselineSnapshot,
      isDeployed,
      primaryNetworkMode,
    ]
  );

  // Section 3: Breakdown charts (Country/ISO, ASN/Role mix, Protocol/Cell class)
  const countryShareData = useMemo(() => {
    const rows = impactReport?.countries ?? [];
    if (rows.length > 0) {
      return [...rows]
        .sort((a, b) => b.node_count - a.node_count)
        .slice(0, 8)
        .map((c) => ({
          iso: c.country_code,
          nodes: c.node_count,
          links: c.link_count,
        }));
    }
    const counts = new Map<string, number>();
    for (const meta of Object.values(geoNodes)) {
      const cc = meta.country_code || "UN";
      counts.set(cc, (counts.get(cc) ?? 0) + 1);
    }
    return Array.from(counts.entries())
      .map(([iso, nodes]) => ({ iso, nodes, links: 0 }))
      .sort((a, b) => b.nodes - a.nodes)
      .slice(0, 8);
  }, [impactReport, geoNodes]);

  const roleMixData = useMemo(() => {
    const counts = new Map<string, number>();
    for (const r of ROLE_ORDER) counts.set(r, 0);
    const topoNodes = activeTopology?.nodes ?? Object.values(nodesMap);
    for (const n of topoNodes) {
      const normalized = n.kind === "tor_client" ? "client" : n.kind;
      if (counts.has(normalized)) {
        counts.set(normalized, (counts.get(normalized) ?? 0) + 1);
      }
    }
    return ROLE_ORDER.map((role) => ({
      role,
      count: counts.get(role) ?? 0,
    }));
  }, [activeTopology, nodesMap]);

  const distinctAsnCount = useMemo(() => {
    const asns = new Set<string>();
    for (const meta of Object.values(geoNodes)) {
      if (meta.as_number) asns.add(meta.as_number);
    }
    return asns.size;
  }, [geoNodes]);

  const protocolClassData = useMemo(() => {
    const sessions = tunnelLab?.sessions ?? [];
    if (sessions.length > 0) {
      const baseRows = sessions.map((s) => ({
        label: s.transport === "none" ? "Plain Tor" : s.transport,
        share: s.status === "running" ? Math.max(1, s.probes_run + 2) : s.status === "degraded" ? 2 : 1,
      }));
      if (geoCircuitPadding?.enabled) {
        baseRows.push({
          label: "CIRCPAD",
          share: Math.max(1, Math.round(geoCircuitPadding.padding_overhead_pct / 5)),
        });
      }
      return baseRows;
    }
    return transports.map((t) => ({
      label: t.id === "none" ? "Plain Tor" : t.id,
      share: t.available ? 3 : 1,
    }));
  }, [tunnelLab, transports, geoCircuitPadding]);

  // Section 4A: Top Circuits / Links table rows
  const topCircuitsAndLinks = useMemo(() => {
    type Row = {
      id: string;
      kind: "circuit" | "link";
      displayId: string;
      pathRoles: string;
      asnChain: string;
      rttMs: number;
      jitterMs: number;
      lossPct: number;
      state: string;
      focusNodeId?: string;
      focusLinkId?: string;
      focusCircuitId?: string;
      lat?: number;
      lon?: number;
    };

    const rows: Row[] = [];

    for (const circ of torCircuits.slice(0, 8)) {
      const hops = circ.path ?? [];
      const hopIds = hops
        .map((h) => h.node_id)
        .filter((id): id is string => Boolean(id));
      const roles = hops
        .map((h) => h.configured_role || h.kind || h.nickname || "hop")
        .join(" → ");
      const asns = hopIds
        .map((nid) => geoNodes[nid]?.as_number || geoNodes[nid]?.country_code || "AS?")
        .join(" → ");
      const firstGeo = hopIds[0] ? geoNodes[hopIds[0]] : undefined;
      rows.push({
        id: `circ:${circ.id}`,
        kind: "circuit",
        displayId: `CIRC ${circ.id.slice(-8)}`,
        pathRoles: roles || circ.purpose || "GENERAL",
        asnChain: asns || "Local TestingTor",
        rttMs: Number(circ.build_time_ms ?? 0),
        jitterMs: 0,
        lossPct: 0,
        state: circ.status,
        focusCircuitId: circ.id,
        focusNodeId: hopIds[0],
        lat: firstGeo?.lat,
        lon: firstGeo?.lon,
      });
    }

    const impactLinks = impactReport?.links ?? [];
    for (const lnk of impactLinks) {
      const metaA = geoNodes[lnk.a];
      const metaB = geoNodes[lnk.b];
      const phys = geoLinkPhysics[lnk.link_id];
      const nodeA = nodesMap[lnk.a];
      const nodeB = nodesMap[lnk.b];
      const state = lnk.severed
        ? "SEVERED"
        : lnk.failover_active
          ? "REROUTED"
          : lnk.degraded
            ? "DEGRADED"
            : "NOMINAL";
      rows.push({
        id: `link:${lnk.link_id}`,
        kind: "link",
        displayId: `${lnk.a_name} ↔ ${lnk.b_name}`,
        pathRoles: `${nodeA?.kind ?? "node"} → ${nodeB?.kind ?? "node"}`,
        asnChain: `${metaA?.as_number ?? lnk.country_a} → ${metaB?.as_number ?? lnk.country_b}`,
        rttMs: Number(lnk.current_rtt_ms ?? 0),
        jitterMs: Number(phys?.jitter_ms ?? 0),
        lossPct: Number(lnk.loss_pct ?? 0),
        state,
        focusLinkId: lnk.link_id,
        focusNodeId: lnk.a,
        lat: metaA?.lat,
        lon: metaA?.lon,
      });
    }

    return rows
      .sort((a, b) => {
        const rank = (s: string) =>
          s === "SEVERED" ? 4 : s === "REROUTED" ? 3 : s === "DEGRADED" ? 2 : s === "BUILT" ? 1 : 0;
        const diff = rank(b.state) - rank(a.state);
        if (diff !== 0) return diff;
        return b.rttMs - a.rttMs;
      })
      .slice(0, 10);
  }, [torCircuits, impactReport, geoNodes, geoLinkPhysics, nodesMap]);

  // Section 4B: Submarine Cables / Satellites table rows
  const topInfraAssets = useMemo(() => {
    type AssetRow = {
      id: string;
      assetKind: "cable" | "satellite";
      rawId: string;
      name: string;
      capacityLabel: string;
      boundRerouted: string;
      rttDeltaMs: number;
      status: string;
      lat?: number;
      lon?: number;
    };

    const cableById = new Map(geoCables.map((c) => [c.id, c]));
    const satById = new Map(geoSatellites.map((s) => [s.id, s]));
    const rows: AssetRow[] = [];

    if ((impactReport?.cables ?? []).length > 0) {
      for (const c of impactReport!.cables) {
        const full = cableById.get(c.cable_id);
        rows.push({
          id: `cable:${c.cable_id}`,
          assetKind: "cable",
          rawId: c.cable_id,
          name: c.name,
          capacityLabel: `${c.capacity_tbps.toFixed(0)} Tbps`,
          boundRerouted: `${c.bound_links} / ${c.rerouted_links}`,
          rttDeltaMs: Number(c.avg_latency_delta_ms ?? 0),
          status: c.status.toUpperCase(),
          lat: full?.midpoint?.lat,
          lon: full?.midpoint?.lon,
        });
      }
    } else {
      for (const c of geoCables.slice(0, 8)) {
        rows.push({
          id: `cable:${c.id}`,
          assetKind: "cable",
          rawId: c.id,
          name: c.name,
          capacityLabel: `${c.capacity_tbps.toFixed(0)} Tbps`,
          boundRerouted: "0 / 0",
          rttDeltaMs: 0,
          status: c.status.toUpperCase(),
          lat: c.midpoint?.lat,
          lon: c.midpoint?.lon,
        });
      }
    }

    if ((impactReport?.satellites ?? []).length > 0) {
      for (const s of impactReport!.satellites) {
        const full = satById.get(s.satellite_id);
        rows.push({
          id: `sat:${s.satellite_id}`,
          assetKind: "satellite",
          rawId: s.satellite_id,
          name: `${s.name} (${s.shell})`,
          capacityLabel: `${s.altitude_km} km`,
          boundRerouted: `${s.bound_links} / ${s.failover_links}`,
          rttDeltaMs: Number(s.base_rtt_ms ?? 0),
          status: s.status.toUpperCase(),
          lat: full?.base_lat_deg,
          lon: full?.base_lon_deg,
        });
      }
    } else {
      for (const s of geoSatellites.slice(0, 6)) {
        rows.push({
          id: `sat:${s.id}`,
          assetKind: "satellite",
          rawId: s.id,
          name: `${s.name} (${s.shell})`,
          capacityLabel: `${s.altitude_km} km`,
          boundRerouted: "0 / 0",
          rttDeltaMs: Number(s.rtt_ms ?? 0),
          status: s.status.toUpperCase(),
          lat: s.base_lat_deg,
          lon: s.base_lon_deg,
        });
      }
    }

    return rows
      .sort((a, b) => {
        const badA = a.status !== "OPERATIONAL" ? 1 : 0;
        const badB = b.status !== "OPERATIONAL" ? 1 : 0;
        if (badA !== badB) return badB - badA;
        return Math.abs(b.rttDeltaMs) - Math.abs(a.rttDeltaMs);
      })
      .slice(0, 12);
  }, [impactReport, geoCables, geoSatellites]);

  // Section 5: Time-Series & Outlier Chart (overlaid baseline_rtt, current_rtt, ttfb_ms, goodput_mbps + event markers)
  const { timeSeriesData, eventMarkers, outlierCount } = useMemo(() => {
    const baselineRef =
      impactReport?.summary?.avg_baseline_rtt_ms ??
      baselineSnapshot?.meanBaselineRttMs ??
      null;

    const buckets = new Map<
      string,
      {
        ts: string;
        label: string;
        baseline_rtt: number | null;
        current_rtt: number | null;
        ttfb_ms: number | null;
        goodput_mbps: number | null;
      }
    >();

    const ensureBucket = (ts: string) => {
      const label = ts.slice(11, 19) || ts;
      let entry = buckets.get(label);
      if (!entry) {
        entry = {
          ts,
          label,
          baseline_rtt: baselineRef !== null ? Number(baselineRef.toFixed(1)) : null,
          current_rtt: null,
          ttfb_ms: null,
          goodput_mbps: null,
        };
        buckets.set(label, entry);
      }
      return entry;
    };

    for (const m of measurements?.measurements ?? []) {
      const b = ensureBucket(m.ts);
      if (m.metric === "rtt_ms") b.current_rtt = Number(m.value.toFixed(2));
      else if (m.metric === "tor_ttfb_ms") b.ttfb_ms = Number(m.value.toFixed(1));
      else if (m.metric === "goodput_bps") b.goodput_mbps = Number((m.value / 1_000_000).toFixed(3));
    }

    for (const [ts, val] of liveSeriesByMetric.rtt_ms ?? []) {
      ensureBucket(ts).current_rtt = Number(val.toFixed(2));
    }
    for (const [ts, val] of liveSeriesByMetric.tor_ttfb_ms ?? []) {
      ensureBucket(ts).ttfb_ms = Number(val.toFixed(1));
    }
    for (const [ts, val] of liveSeriesByMetric.goodput_bps ?? []) {
      ensureBucket(ts).goodput_mbps = Number((val / 1_000_000).toFixed(3));
    }

    const sorted = Array.from(buckets.values())
      .sort((a, b) => a.ts.localeCompare(b.ts))
      .slice(-60);

    // Fill baseline_rtt from first measured current_rtt if impact summary wasn't loaded
    const firstRtt = sorted.find((p) => p.current_rtt !== null)?.current_rtt ?? null;
    for (const pt of sorted) {
      if (pt.baseline_rtt === null && firstRtt !== null) {
        pt.baseline_rtt = firstRtt;
      }
    }

    // Outlier count: points where current_rtt > mean + 2 * std
    const rtts = sorted
      .map((p) => p.current_rtt)
      .filter((v): v is number => typeof v === "number");
    let outliers = 0;
    if (rtts.length >= 4) {
      const mean = rtts.reduce((acc, v) => acc + v, 0) / rtts.length;
      const variance = rtts.reduce((acc, v) => acc + (v - mean) ** 2, 0) / rtts.length;
      const std = Math.sqrt(variance);
      if (std > 0.1) {
        outliers = rtts.filter((v) => v > mean + 2 * std).length;
      }
    }

    const labelsSet = new Set(sorted.map((d) => d.label));
    const markers: Array<{ xLabel: string; label: string; color: string }> = [];
    const seenMarkerKey = new Set<string>();

    const addMarker = (ts: string, eventType: string) => {
      const xLabel = ts.slice(11, 19) || ts;
      if (!labelsSet.has(xLabel)) return;
      const lbl = shortMarkerLabel(eventType);
      const dedup = `${xLabel}:${lbl}`;
      if (seenMarkerKey.has(dedup)) return;
      seenMarkerKey.add(dedup);
      const color =
        lbl === "bgp_hijack" || lbl === "geo_cable_toggled"
          ? "#f43f5e"
          : lbl === "equix_pow"
            ? "#a855f7"
            : "#f59e0b";
      markers.push({ xLabel, label: lbl, color });
    };

    for (const em of measurements?.emulation_markers ?? []) {
      addMarker(em.timestamp, em.event_type);
    }
    for (const ev of events) {
      if (
        ev.event_type.includes("cable_toggled") ||
        ev.event_type.includes("physics_applied") ||
        ev.event_type.includes("bgp_hijack") ||
        ev.event_type.includes("onion_pow") ||
        ev.event_type.includes("onion_intro_flood")
      ) {
        addMarker(ev.timestamp, ev.event_type);
      }
    }

    return { timeSeriesData: sorted, eventMarkers: markers.slice(-10), outlierCount: outliers };
  }, [measurements, liveSeriesByMetric, impactReport, baselineSnapshot, events]);

  // Section 6: Protocol Laboratory Live Row (Plain Tor Bridge, obfs4, WebTunnel, Snowflake)
  const protocolCards = useMemo(() => {
    const sessById = new Map((tunnelLab?.sessions ?? []).map((s) => [s.transport, s]));
    const specById = new Map(transports.map((t) => [t.id, t]));
    return PROTOCOL_TRACK_SPECS.map((item) => {
      const sess = sessById.get(item.id);
      const spec = specById.get(item.id);
      const isLiveBinary = Boolean(sess?.binary_installed ?? spec?.available);
      const base = baselineSnapshot?.protocolMetrics?.[item.id];
      const rtt = sess?.last_rtt_ms ?? null;
      const goodput = sess?.last_goodput_mbps ?? null;
      const dpi = sess?.dpi_detectability_pct ?? null;
      const wf = sess?.wf_accuracy_pct ?? null;
      return {
        id: item.id,
        title: item.title,
        status: sess?.status ?? (isLiveBinary ? "ready" : "idle"),
        isLiveBinary,
        mode: (sess?.execution_mode ?? (isLiveBinary ? "real" : "simulated")) as ProvenanceMode,
        rtt,
        goodput,
        dpi,
        wf,
        rttDelta: rtt !== null && base ? rtt - base.rtt_ms : null,
        goodputDelta: goodput !== null && base ? goodput - base.goodput_mbps : null,
        dpiDelta: dpi !== null && base ? dpi - base.dpi_detect_pct : null,
        wfDelta: wf !== null && base ? wf - base.wf_top1_pct : null,
      };
    });
  }, [tunnelLab, transports, baselineSnapshot]);

  const handleFocusCircuitOrLink = (row: (typeof topCircuitsAndLinks)[number]) => {
    if (row.kind === "circuit" && row.focusCircuitId) {
      setSelectedCircuitId(row.focusCircuitId);
      selectInspection({ kind: "circuit", circuitId: row.focusCircuitId }, true);
    } else if (row.focusLinkId) {
      setSelectedLinkId(row.focusLinkId);
      selectInspection({ kind: "link", linkId: row.focusLinkId }, true);
    }
    if (typeof row.lat === "number" && typeof row.lon === "number") {
      focusCamera(row.lat, row.lon, row.displayId);
    }
  };

  const handleFocusAsset = (row: (typeof topInfraAssets)[number]) => {
    if (row.assetKind === "cable") {
      setSelectedCableId(row.rawId);
    } else {
      setSelectedSatelliteId(row.rawId);
    }
    if (typeof row.lat === "number" && typeof row.lon === "number") {
      focusCamera(row.lat, row.lon, row.name);
    }
  };

  return (
    <div data-testid="telemetry-wall-page" className="space-y-4">
      {/* SECTION 1: Sync & Provenance Header */}
      <div
        data-testid="telemetry-wall-header"
        className="rounded-lg border border-cyan-500/40 bg-onyx-panel/95 p-3.5"
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Radar className="h-4 w-4 text-cyan-300" />
              <h1 className="text-base font-semibold text-slate-100">
                Telemetry Wall — Read-Only SOC &amp; Traffic Insight
              </h1>
              <ProvenanceBadge mode="real" />
              <ProvenanceBadge mode="simulated" />
              <ProvenanceBadge mode="inferred" />
              <StatusBadge
                variant={isDeployed ? "running" : "warning"}
                label={isDeployed ? "DEPLOYED" : "NO_DEPLOY"}
              />
            </div>
            <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[11px] text-slate-300">
              <span>
                topology_id:{" "}
                <strong className="text-cyan-300">{effectiveTopoId ?? "none"}</strong>
              </span>
              <span>
                seq <strong className="text-slate-100">#{effectiveSeq}</strong>
              </span>
              <span>
                delta_seq:{" "}
                <strong className={deltaSeq > 0 ? "text-amber-300" : "text-slate-300"}>
                  {deltaSeq >= 0 ? `+${deltaSeq}` : deltaSeq}
                </strong>
              </span>
              <span>
                baseline_snapshot_id:{" "}
                <strong className="text-emerald-300">
                  {baselineSnapshot?.snapshotId ?? "uninitialized"}
                </strong>
              </span>
              <span>
                captured_at:{" "}
                <strong className="text-slate-200">
                  {formatUtcTime(latestSnapshot?.capturedAt)}
                </strong>
              </span>
              <span className="inline-flex items-center gap-1 text-slate-400">
                <Cpu className="h-3 w-3 text-cyan-400" />
                Namespaces: <strong className="text-slate-200">{namespaceCount}</strong> · Processes:{" "}
                <strong className="text-slate-200">{processCount}</strong>
              </span>
              {capabilities?.labd_reachable && (
                <span className="text-emerald-300">labd: online</span>
              )}
              <span className="text-slate-500">ws: {wsStatus}</span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              data-testid="telemetry-wall-freeze-baseline-btn"
              onClick={() => freezeBaseline()}
              className="inline-flex items-center gap-1.5 rounded border border-emerald-500/80 bg-emerald-950/60 px-2.5 py-1.5 font-mono text-[11px] font-semibold text-emerald-200 hover:bg-emerald-900/70"
            >
              <Lock className="h-3.5 w-3.5" />
              Freeze Baseline
            </button>
            <button
              type="button"
              data-testid="telemetry-wall-split-globe-btn"
              aria-pressed={globeSplitView}
              onClick={() => toggleGlobeSplitView()}
              className={`inline-flex items-center gap-1.5 rounded border px-2.5 py-1.5 font-mono text-[11px] font-semibold transition ${
                globeSplitView
                  ? "border-indigo-400 bg-indigo-950/80 text-indigo-100"
                  : "border-cyan-600/70 bg-cyan-950/60 text-cyan-200 hover:bg-cyan-900/70"
              }`}
            >
              <Columns2 className="h-3.5 w-3.5" />
              {globeSplitView ? "Exit Split with Globe" : "Split with Globe"}
            </button>
            <button
              type="button"
              disabled={syncing}
              onClick={() => void syncAllTelemetry(activeTopologyId)}
              className="inline-flex items-center gap-1 rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-[11px] text-slate-200 hover:border-cyan-500/70 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
              Sync
            </button>
          </div>
        </div>

        {/* Live Post-Mutation Diff Ticker (changed_fields[]) */}
        <div
          data-testid="telemetry-wall-diff-strip"
          className="mt-3 rounded border border-slate-800 bg-onyx-bg/90 px-3 py-2 font-mono text-[11px]"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-cyan-300">
              <Sparkles className="h-3.5 w-3.5" />
              <span className="font-semibold uppercase tracking-wider text-[10px]">
                Post-Mutation Diff Feed (changed_fields: {changedFields.length})
              </span>
              {lastMutationMeta && (
                <span className="text-[10px] text-slate-400">
                  last: {lastMutationMeta.source}:{lastMutationMeta.action} @ seq #{lastMutationMeta.seq}
                </span>
              )}
            </div>
            {changedFields.length > 0 && (
              <button
                type="button"
                onClick={() => clearDiffs()}
                className="text-[10px] text-slate-400 underline hover:text-slate-200"
              >
                Clear diffs
              </button>
            )}
          </div>
          {changedFields.length === 0 ? (
            <div className="mt-1 text-[10px] text-slate-500">
              No mutations recorded since baseline. Toggle any cable, attack, defence, protocol, or shaper to stream live diffs here.
            </div>
          ) : (
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {changedFields.slice(0, 8).map((df) => {
                const activeGlow = isHighlighted(df.field);
                const tone =
                  df.severity === "critical"
                    ? "border-rose-500/80 bg-rose-950/60 text-rose-200"
                    : df.severity === "warning"
                      ? "border-amber-500/80 bg-amber-950/60 text-amber-200"
                      : df.severity === "improved"
                        ? "border-emerald-500/80 bg-emerald-950/60 text-emerald-200"
                        : "border-cyan-600/70 bg-cyan-950/50 text-cyan-200";
                return (
                  <span
                    key={df.id}
                    data-testid={`diff-chip-${df.field}`}
                    className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[10px] ${tone} ${
                      activeGlow ? "ring-1 ring-cyan-300/70" : "opacity-80"
                    }`}
                  >
                    <strong>{df.label}</strong>
                    <span className="text-slate-400">
                      {df.prevValue} → {df.nextValue}
                    </span>
                    <span className="font-semibold">({df.deltaLabel})</span>
                  </span>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* SECTION 2: KPI Strip (6 compact cards with delta_vs_baseline) */}
      <div
        data-testid="telemetry-wall-kpi-strip"
        className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6"
      >
        {kpiCards.map((card) => {
          const glowing = isHighlighted(card.key);
          return (
            <div
              key={card.key}
              title={`Source: ${card.source}`}
              data-testid={`tw-kpi-${card.key}`}
              className={`rounded-lg border p-3 transition ${
                glowing
                  ? "border-cyan-400 bg-cyan-950/40 ring-1 ring-cyan-400/60"
                  : "border-onyx-border bg-onyx-panel"
              }`}
            >
              <div className="flex items-center justify-between gap-1">
                <span className="truncate font-mono text-[10px] uppercase tracking-wider text-slate-400">
                  {card.label}
                </span>
                <ProvenanceBadge mode={card.mode} />
              </div>
              <div className="mt-1.5 font-mono text-lg font-bold text-slate-100">{card.value}</div>
              <div className="mt-1 flex items-center justify-between gap-1 font-mono text-[10px]">
                <span className="truncate text-slate-400">{card.sub}</span>
                <span className="shrink-0 rounded bg-slate-900/90 px-1.5 py-0.5 text-cyan-300">
                  Δ {card.delta}
                </span>
              </div>
            </div>
          );
        })}
      </div>

      {/* SECTION 3: Breakdown Row (3 compact charts) */}
      <div
        data-testid="telemetry-wall-breakdown-row"
        className="grid grid-cols-1 gap-4 lg:grid-cols-3"
      >
        <Panel
          title="Country / ISO Share"
          subtitle={`${countryShareData.length} countries represented`}
          mode={primaryNetworkMode}
          source="api:/geo/impact + geo.nodes"
        >
          <div className="h-44 w-full">
            {countryShareData.length === 0 ? (
              <div className="flex h-full items-center justify-center font-mono text-xs text-slate-500">
                No geographic nodes assigned yet.
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%" minWidth={0} initialDimension={{ width: 320, height: 160 }}>
                <BarChart data={countryShareData} margin={{ top: 6, right: 8, left: -16, bottom: 0 }}>
                  <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="iso" stroke="#94a3b8" fontSize={10} />
                  <YAxis stroke="#94a3b8" fontSize={10} allowDecimals={false} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f172a",
                      border: "1px solid #334155",
                      fontSize: "11px",
                      fontFamily: "monospace",
                    }}
                  />
                  <Bar dataKey="nodes" name="Nodes" fill="#22d3ee" radius={[3, 3, 0, 0]} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </Panel>

        <Panel
          title="ASN / Role Mix"
          subtitle={`${distinctAsnCount} distinct ASNs across 6 Tor roles`}
          mode="real"
          source="topology.nodes + geo.nodes"
        >
          <div className="h-44 w-full">
            <ResponsiveContainer width="100%" height="100%" minWidth={0} initialDimension={{ width: 320, height: 160 }}>
              <BarChart data={roleMixData} margin={{ top: 6, right: 8, left: -16, bottom: 0 }}>
                <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="role" stroke="#94a3b8" fontSize={9} />
                <YAxis stroke="#94a3b8" fontSize={10} allowDecimals={false} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0f172a",
                    border: "1px solid #334155",
                    fontSize: "11px",
                    fontFamily: "monospace",
                  }}
                />
                <Bar dataKey="count" name="Nodes" fill="#a78bfa" radius={[3, 3, 0, 0]} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>

        <Panel
          title="Protocol / Cell Class Share"
          subtitle={
            geoCircuitPadding?.enabled
              ? `CIRCPAD active (+${geoCircuitPadding.padding_overhead_pct.toFixed(1)}% cells)`
              : "Active transport & pluggable transport mix"
          }
          mode="inferred"
          source="api:/protocols/tunnels/state + circuit_padding"
        >
          <div className="h-44 w-full">
            {protocolClassData.length === 0 ? (
              <div className="flex h-full items-center justify-center font-mono text-xs text-slate-500">
                Loading transport catalogue…
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%" minWidth={0} initialDimension={{ width: 320, height: 160 }}>
                <BarChart data={protocolClassData} margin={{ top: 6, right: 8, left: -16, bottom: 0 }}>
                  <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="label" stroke="#94a3b8" fontSize={10} />
                  <YAxis stroke="#94a3b8" fontSize={10} allowDecimals={false} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f172a",
                      border: "1px solid #334155",
                      fontSize: "11px",
                      fontFamily: "monospace",
                    }}
                  />
                  <Bar dataKey="share" name="Weight" fill="#34d399" radius={[3, 3, 0, 0]} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </Panel>
      </div>

      {/* SECTION 4: Top-N Tables (2 side-by-side, clickable rows focus Globe/Inspector) */}
      <div
        data-testid="telemetry-wall-topn-tables"
        className="grid grid-cols-1 gap-4 xl:grid-cols-2"
      >
        <Panel
          title={`Top Circuits & Links (${topCircuitsAndLinks.length})`}
          subtitle="Click any row to focus the circuit or link in Globe Mode & Inspector."
          mode={primaryNetworkMode}
          source="api:/tor/circuits + /geo/impact"
        >
          <div className="max-h-64 overflow-auto">
            <table className="w-full text-left font-mono text-[11px]">
              <thead className="border-b border-onyx-border text-[10px] uppercase text-slate-400">
                <tr>
                  <th className="py-1.5 pr-2">circuit_or_link_id</th>
                  <th className="py-1.5 pr-2">path_roles</th>
                  <th className="py-1.5 pr-2">asn_chain</th>
                  <th className="py-1.5 pr-2 text-right">rtt_ms</th>
                  <th className="py-1.5 pr-2 text-right">jitter_ms</th>
                  <th className="py-1.5 pr-2 text-right">loss_pct</th>
                  <th className="py-1.5">state</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {topCircuitsAndLinks.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="py-4 text-center text-slate-500">
                      No active circuits or links in current topology.
                    </td>
                  </tr>
                ) : (
                  topCircuitsAndLinks.map((row) => (
                    <tr
                      key={row.id}
                      onClick={() => handleFocusCircuitOrLink(row)}
                      className="cursor-pointer text-slate-200 transition hover:bg-cyan-950/40"
                    >
                      <td className="py-1.5 pr-2 font-semibold text-cyan-300">{row.displayId}</td>
                      <td className="max-w-[140px] truncate py-1.5 pr-2 text-slate-300" title={row.pathRoles}>
                        {row.pathRoles}
                      </td>
                      <td className="max-w-[130px] truncate py-1.5 pr-2 text-slate-400" title={row.asnChain}>
                        {row.asnChain}
                      </td>
                      <td className="py-1.5 pr-2 text-right">{row.rttMs.toFixed(1)}</td>
                      <td className="py-1.5 pr-2 text-right">{row.jitterMs.toFixed(1)}</td>
                      <td className="py-1.5 pr-2 text-right">{row.lossPct.toFixed(1)}%</td>
                      <td className="py-1.5">
                        <StatusBadge
                          variant={
                            row.state === "SEVERED"
                              ? "failed"
                              : row.state === "REROUTED" || row.state === "DEGRADED"
                                ? "warning"
                                : "ok"
                          }
                          label={row.state}
                        />
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </Panel>

        <Panel
          title={`Submarine Cables & Satellites (${topInfraAssets.length})`}
          subtitle="Click any subsea cable or orbital shell asset to focus it on the Globe."
          mode={primaryNetworkMode}
          source="api:/geo/impact + /geo/state"
        >
          <div className="max-h-64 overflow-auto">
            <table className="w-full text-left font-mono text-[11px]">
              <thead className="border-b border-onyx-border text-[10px] uppercase text-slate-400">
                <tr>
                  <th className="py-1.5 pr-2">asset_name</th>
                  <th className="py-1.5 pr-2 text-right">capacity_tbps</th>
                  <th className="py-1.5 pr-2 text-right">bound/rerouted</th>
                  <th className="py-1.5 pr-2 text-right">rtt_delta_ms</th>
                  <th className="py-1.5">status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {topInfraAssets.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-4 text-center text-slate-500">
                      No cable or satellite telemetry loaded.
                    </td>
                  </tr>
                ) : (
                  topInfraAssets.map((row) => (
                    <tr
                      key={row.id}
                      onClick={() => handleFocusAsset(row)}
                      className={`cursor-pointer text-slate-200 transition hover:bg-cyan-950/40 ${
                        isHighlighted("cables.status") && row.status !== "OPERATIONAL"
                          ? "bg-rose-950/30"
                          : ""
                      }`}
                    >
                      <td className="py-1.5 pr-2 font-semibold text-slate-100">
                        <span className="inline-flex items-center gap-1.5">
                          {row.assetKind === "cable" ? (
                            <Anchor className="h-3 w-3 text-cyan-400" />
                          ) : (
                            <Satellite className="h-3 w-3 text-violet-400" />
                          )}
                          {row.name}
                        </span>
                      </td>
                      <td className="py-1.5 pr-2 text-right text-slate-300">{row.capacityLabel}</td>
                      <td className="py-1.5 pr-2 text-right text-cyan-300">{row.boundRerouted}</td>
                      <td className="py-1.5 pr-2 text-right">
                        {row.rttDeltaMs >= 0 ? `+${row.rttDeltaMs.toFixed(1)}` : row.rttDeltaMs.toFixed(1)}
                      </td>
                      <td className="py-1.5">
                        <StatusBadge
                          variant={row.status === "OPERATIONAL" ? "ok" : "failed"}
                          label={row.status}
                        />
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>

      {/* SECTION 5: Time-Series & Outlier Chart */}
      <Panel
        title="Time-Series & Outlier Overlay (baseline_rtt · current_rtt · ttfb_ms · goodput_mbps)"
        subtitle={`${timeSeriesData.length} time buckets · ${eventMarkers.length} event markers · ${outlierCount} RTT outlier(s) > 2σ`}
        mode="real"
        source="api:/traffic/measurements + metricsStore + eventStore"
        actions={
          <div className="flex items-center gap-2">
            <ProvenanceBadge mode="inferred" />
            {outlierCount > 0 && (
              <StatusBadge variant="warning" label={`${outlierCount} OUTLIER${outlierCount === 1 ? "" : "S"}`} />
            )}
          </div>
        }
      >
        <div data-testid="telemetry-wall-timeseries-chart" className="h-60 w-full">
          {timeSeriesData.length === 0 ? (
            <div className="flex h-full items-center justify-center font-mono text-xs text-slate-500">
              No measurement series available yet — run a baseline probe or showcase scenario.
            </div>
          ) : (
            <ResponsiveContainer width="100%" height="100%" minWidth={0} initialDimension={{ width: 640, height: 220 }}>
              <ComposedChart data={timeSeriesData} margin={{ top: 10, right: 12, left: -8, bottom: 0 }}>
                <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="label" stroke="#94a3b8" fontSize={10} minTickGap={24} />
                <YAxis yAxisId="ms" stroke="#94a3b8" fontSize={10} unit="ms" width={54} />
                <YAxis
                  yAxisId="mbps"
                  orientation="right"
                  stroke="#34d399"
                  fontSize={10}
                  unit="Mb"
                  width={48}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0f172a",
                    border: "1px solid #334155",
                    fontSize: "11px",
                    fontFamily: "monospace",
                  }}
                />
                <Legend wrapperStyle={{ fontSize: "11px", fontFamily: "monospace" }} />
                {eventMarkers.map((m, idx) => (
                  <ReferenceLine
                    key={`${m.xLabel}-${m.label}-${idx}`}
                    yAxisId="ms"
                    x={m.xLabel}
                    stroke={m.color}
                    strokeDasharray="4 3"
                    label={{
                      value: m.label,
                      position: "insideTopRight",
                      fill: m.color,
                      fontSize: 9,
                    }}
                  />
                ))}
                <Line
                  yAxisId="ms"
                  type="monotone"
                  dataKey="baseline_rtt"
                  name="baseline_rtt (ms)"
                  stroke="#64748b"
                  strokeDasharray="5 4"
                  dot={false}
                  strokeWidth={1.5}
                  connectNulls
                  isAnimationActive={false}
                />
                <Line
                  yAxisId="ms"
                  type="monotone"
                  dataKey="current_rtt"
                  name="current_rtt (ms)"
                  stroke="#22d3ee"
                  dot={false}
                  strokeWidth={2}
                  connectNulls
                  isAnimationActive={false}
                />
                <Line
                  yAxisId="ms"
                  type="monotone"
                  dataKey="ttfb_ms"
                  name="ttfb_ms (ms)"
                  stroke="#a78bfa"
                  dot={false}
                  strokeWidth={2}
                  connectNulls
                  isAnimationActive={false}
                />
                <Line
                  yAxisId="mbps"
                  type="monotone"
                  dataKey="goodput_mbps"
                  name="goodput_mbps"
                  stroke="#34d399"
                  dot={false}
                  strokeWidth={2}
                  connectNulls
                  isAnimationActive={false}
                />
              </ComposedChart>
            </ResponsiveContainer>
          )}
        </div>
      </Panel>

      {/* SECTION 6: Protocol Laboratory Live Row */}
      <Panel
        title="Protocol Laboratory Live Row (Plain Tor Bridge · obfs4 · WebTunnel · Snowflake)"
        subtitle="Live binary vs. lab simulation comparison with delta vs. frozen baseline."
        mode="real"
        source="api:/protocols/tunnels/state + /protocols/transports"
        actions={
          <div className="flex items-center gap-1.5">
            <ProvenanceBadge mode="simulated" />
            <Globe2 className="h-3.5 w-3.5 text-cyan-400" />
          </div>
        }
      >
        <div
          data-testid="telemetry-wall-protocol-row"
          className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4"
        >
          {protocolCards.map((card) => {
            const glowing = isHighlighted(`protocol.${card.id}`);
            return (
              <div
                key={card.id}
                data-testid={`tw-protocol-${card.id}`}
                className={`rounded-lg border p-3 font-mono text-[11px] transition ${
                  glowing
                    ? "border-cyan-400 bg-cyan-950/40 ring-1 ring-cyan-400/60"
                    : "border-slate-800 bg-onyx-bg/90"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  <span className="inline-flex items-center gap-1.5 font-semibold text-slate-100">
                    {card.isLiveBinary ? (
                      <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
                    ) : (
                      <Layers className="h-3.5 w-3.5 text-amber-400" />
                    )}
                    {card.title}
                  </span>
                  <ProvenanceBadge mode={card.mode} />
                </div>

                <div className="mt-1.5 flex items-center justify-between gap-1">
                  <span
                    className={`rounded border px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wider ${
                      card.isLiveBinary
                        ? "border-emerald-700/70 bg-emerald-950/60 text-emerald-300"
                        : "border-amber-700/70 bg-amber-950/60 text-amber-300"
                    }`}
                  >
                    {card.isLiveBinary ? "LIVE BINARY" : "LAB SIMULATION"}
                  </span>
                  <StatusBadge
                    variant={
                      card.status === "blocked"
                        ? "failed"
                        : card.status === "degraded"
                          ? "warning"
                          : "ok"
                    }
                    label={card.status.toUpperCase()}
                  />
                </div>

                <div className="mt-2.5 grid grid-cols-2 gap-1.5 text-[10px]">
                  <div className="rounded border border-slate-800/80 bg-onyx-panel/60 p-1.5">
                    <div className="text-slate-400">rtt_ms</div>
                    <div className="font-semibold text-cyan-300">
                      {card.rtt !== null ? `${card.rtt.toFixed(1)} ms` : "—"}
                    </div>
                    {card.rttDelta !== null && (
                      <div className="text-[9px] text-slate-400">
                        Δ {formatSignedDelta(card.rttDelta, "ms")}
                      </div>
                    )}
                  </div>
                  <div className="rounded border border-slate-800/80 bg-onyx-panel/60 p-1.5">
                    <div className="text-slate-400">goodput_mbps</div>
                    <div className="font-semibold text-emerald-300">
                      {card.goodput !== null ? `${card.goodput.toFixed(2)} Mb` : "—"}
                    </div>
                    {card.goodputDelta !== null && (
                      <div className="text-[9px] text-slate-400">
                        Δ {formatSignedDelta(card.goodputDelta, "Mb", 2)}
                      </div>
                    )}
                  </div>
                  <div className="rounded border border-slate-800/80 bg-onyx-panel/60 p-1.5">
                    <div className="text-slate-400">dpi_detect_pct</div>
                    <div className="font-semibold text-amber-300">
                      {card.dpi !== null ? `${card.dpi.toFixed(1)}%` : "—"}
                    </div>
                    {card.dpiDelta !== null && (
                      <div className="text-[9px] text-slate-400">
                        Δ {formatSignedDelta(card.dpiDelta, "%")}
                      </div>
                    )}
                  </div>
                  <div className="rounded border border-slate-800/80 bg-onyx-panel/60 p-1.5">
                    <div className="text-slate-400">wf_top1_pct</div>
                    <div className="font-semibold text-violet-300">
                      {card.wf !== null ? `${card.wf.toFixed(1)}%` : "—"}
                    </div>
                    {card.wfDelta !== null && (
                      <div className="text-[9px] text-slate-400">
                        Δ {formatSignedDelta(card.wfDelta, "%")}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </Panel>
    </div>
  );
}
