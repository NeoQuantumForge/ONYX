import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ProvenanceBadge } from "../components/ProvenanceBadge";
import { MetricTile, Panel, StatusBadge, type StatusVariant } from "../components/ui";
import { ResearchBundleExportButton } from "../features/geo-lab";
import { onyxApi } from "../services/api";
import { useEventStore } from "../stores/eventStore";
import { useSystemStore } from "../stores/systemStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type {
  CaptureFlowsResponse,
  CaptureListResponse,
  CapturePacketsResponse,
  CaptureRecordResponse,
  CaptureSummaryResponse,
  CaptureTimelineResponse,
  SizeHistogramLayer,
} from "../types/api";

type AnalysisTab = "histograms" | "flows" | "protocol-timing" | "packets" | "timeline";
type VantageOption =
  | "client_uplink"
  | "relay_interfaces"
  | "server_uplink"
  | "exit_egress"
  | "bridge_port"
  | "link";

const VANTAGE_OPTIONS: { value: VantageOption; label: string; hint: string }[] = [
  {
    value: "client_uplink",
    label: "Client Uplink (eth0)",
    hint: "Client namespace eth0 — sees client <-> guard/bridge TLS channel metadata",
  },
  {
    value: "relay_interfaces",
    label: "Relay Interfaces (eth0)",
    hint: "Relay namespace eth0 — both upstream and downstream OR channels",
  },
  {
    value: "server_uplink",
    label: "Server Uplink (eth0)",
    hint: "Lab server namespace eth0 — exit <-> lab server or onion local target",
  },
  {
    value: "exit_egress",
    label: "Exit Egress (filtered)",
    hint: "Exit namespace eth0 — auto-filtered to lab server hosts when BPF is empty",
  },
  {
    value: "bridge_port",
    label: "Bridge Port (eth0)",
    hint: "Bridge namespace eth0 — pluggable transport (obfs4) and upstream OR traffic",
  },
  {
    value: "link",
    label: "Bridge-Side Link Peer (ox*)",
    hint: "Core bridge veth peer for the selected node inside onyx-*-core",
  },
];

const HISTOGRAM_LAYERS: { key: string; title: string; color: string }[] = [
  { key: "frame.len", title: "Ethernet Frame Length (frame.len)", color: "#22d3ee" },
  { key: "ip.len", title: "IP Packet Length (ip.len)", color: "#38bdf8" },
  { key: "tcp.len", title: "TCP Segment Payload (tcp.len)", color: "#a78bfa" },
  { key: "tls.record.length", title: "TLS Record Length (tls.record.length)", color: "#34d399" },
];

const PACKET_PAGE_SIZE = 50;

function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined || !Number.isFinite(bytes)) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KiB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MiB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GiB`;
}

function formatBps(bps: number | null | undefined): string {
  if (bps === null || bps === undefined || !Number.isFinite(bps)) return "—";
  if (bps < 1000) return `${bps.toFixed(0)} bit/s`;
  if (bps < 1_000_000) return `${(bps / 1000).toFixed(1)} kbit/s`;
  return `${(bps / 1_000_000).toFixed(2)} Mbit/s`;
}

function formatClock(iso: string | null | undefined): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleTimeString([], {
      hour12: false,
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  } catch {
    return iso;
  }
}

function formatEpochTime(epoch: number): string {
  if (!Number.isFinite(epoch) || epoch <= 0) return "—";
  const d = new Date(epoch * 1000);
  const ms = String(d.getUTCMilliseconds()).padStart(3, "0");
  return `${d.toISOString().slice(11, 19)}.${ms}`;
}

function captureStatusVariant(status: string): StatusVariant {
  if (status === "completed") return "ok";
  if (status === "capturing") return "info";
  if (status === "analyzing" || status === "limit_reached") return "warning";
  if (status === "failed") return "failed";
  return "defined";
}

function HistogramCard({
  title,
  color,
  layer,
}: {
  title: string;
  color: string;
  layer: SizeHistogramLayer | undefined;
}) {
  const bins = layer?.bins ?? [];
  return (
    <div className="rounded border border-onyx-border bg-onyx-bg/60 p-3 space-y-2">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h4 className="text-xs font-semibold text-onyx-text">{title}</h4>
          <p className="text-[11px] text-onyx-muted mt-0.5">{layer?.layer_note ?? "No data"}</p>
        </div>
        <span className="font-mono text-[11px] text-onyx-cyan shrink-0">
          n={layer?.count ?? 0}
        </span>
      </div>

      <div className="grid grid-cols-5 gap-1.5 text-[11px] font-mono bg-onyx-surface/70 rounded px-2 py-1.5 border border-onyx-border/60">
        <div>
          <span className="text-onyx-muted block text-[10px]">min</span>
          <span className="text-onyx-text">
            {layer?.min !== null && layer?.min !== undefined ? `${layer.min}` : "—"}
          </span>
        </div>
        <div>
          <span className="text-onyx-muted block text-[10px]">med</span>
          <span className="text-onyx-text">
            {layer?.median !== null && layer?.median !== undefined ? `${layer.median}` : "—"}
          </span>
        </div>
        <div>
          <span className="text-onyx-muted block text-[10px]">mean</span>
          <span className="text-onyx-text">
            {layer?.mean !== null && layer?.mean !== undefined ? `${layer.mean}` : "—"}
          </span>
        </div>
        <div>
          <span className="text-onyx-muted block text-[10px]">p95</span>
          <span className="text-onyx-text">
            {layer?.p95 !== null && layer?.p95 !== undefined ? `${layer.p95}` : "—"}
          </span>
        </div>
        <div>
          <span className="text-onyx-muted block text-[10px]">max</span>
          <span className="text-onyx-text">
            {layer?.max !== null && layer?.max !== undefined ? `${layer.max}` : "—"}
          </span>
        </div>
      </div>

      <div className="h-44 w-full">
        {bins.length === 0 ? (
          <div className="h-full flex items-center justify-center text-xs text-onyx-muted">
            No {layer?.layer ?? "layer"} observations in this capture.
          </div>
        ) : (
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <BarChart data={bins} margin={{ top: 6, right: 8, bottom: 20, left: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis
                dataKey="range_label"
                tick={{ fill: "#94a3b8", fontSize: 10 }}
                angle={-25}
                textAnchor="end"
                height={42}
              />
              <YAxis tick={{ fill: "#94a3b8", fontSize: 10 }} width={40} allowDecimals={false} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  border: "1px solid #1e293b",
                  fontSize: "11px",
                }}
              />
              <Bar dataKey="count" fill={color} radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        )}
      </div>
    </div>
  );
}

export function PacketIntelligencePage() {
  const auth = useSystemStore((s) => s.auth);
  const capabilities = useSystemStore((s) => s.capabilities);
  const setAuthModalOpen = useUiStore((s) => s.setAuthModalOpen);
  const storeSelectedNodeId = useUiStore((s) => s.selectedNodeId);
  const activeDeployment = useTorStore((s) => s.activeDeployment);
  const liveEvents = useEventStore((s) => s.events);

  const [captureList, setCaptureList] = useState<CaptureListResponse | null>(null);
  const [selectedId, setSelectedId] = useState<string>("");
  const [selectedCapture, setSelectedCapture] = useState<CaptureRecordResponse | null>(null);
  const [summary, setSummary] = useState<CaptureSummaryResponse | null>(null);
  const [flowsData, setFlowsData] = useState<CaptureFlowsResponse | null>(null);
  const [packetsData, setPacketsData] = useState<CapturePacketsResponse | null>(null);
  const [timelineData, setTimelineData] = useState<CaptureTimelineResponse | null>(null);

  const [activeTab, setActiveTab] = useState<AnalysisTab>("histograms");
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  // Live capture form state
  const [nodeId, setNodeId] = useState<string>(storeSelectedNodeId ?? "");

  useEffect(() => {
    if (storeSelectedNodeId) {
      setNodeId(storeSelectedNodeId);
    }
  }, [storeSelectedNodeId]);
  const [vantage, setVantage] = useState<VantageOption>("client_uplink");
  const [bpfFilter, setBpfFilter] = useState<string>("");
  const [bpfValidation, setBpfValidation] = useState<string | null>(null);
  const [snaplen, setSnaplen] = useState<string>("65535");
  const [maxSeconds, setMaxSeconds] = useState<string>("300");
  const [maxMiB, setMaxMiB] = useState<string>("128");
  const [rotateMiB, setRotateMiB] = useState<string>("");
  const [ringFiles, setRingFiles] = useState<string>("5");

  // Analysis filter / pagination state
  const [displayFilterInput, setDisplayFilterInput] = useState<string>("");
  const [appliedDisplayFilter, setAppliedDisplayFilter] = useState<string>("");
  const [packetOffset, setPacketOffset] = useState<number>(0);
  const [burstGapInput, setBurstGapInput] = useState<string>("50");

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const deploymentNodes = useMemo(
    () => activeDeployment?.nodes ?? [],
    [activeDeployment]
  );

  const captures = captureList?.captures ?? [];

  const namespacedActive =
    activeDeployment?.tor_backend === "namespaced" &&
    activeDeployment.status === "running" &&
    Boolean(capabilities?.features?.live_capture?.available);

  const effectiveNodeId = useMemo(() => {
    if (nodeId && deploymentNodes.some((n) => n.node_id === nodeId)) return nodeId;
    if (deploymentNodes.length === 0) return "";
    const client = deploymentNodes.find((n) => n.kind === "tor_client");
    return (client ?? deploymentNodes[0]).node_id;
  }, [deploymentNodes, nodeId]);

  const requireAuth = (): boolean => {
    if (!auth?.authenticated && auth?.auth_mode !== "local") {
      setAuthModalOpen(true);
      return false;
    }
    return true;
  };

  const refreshCaptureList = useCallback(async () => {
    try {
      const res = await onyxApi.listCaptures({ limit: 100 });
      const items = res.captures ?? [];
      setCaptureList(res);
      setSelectedId((prev) => {
        if (prev && items.some((c) => c.id === prev)) return prev;
        return items[0]?.id ?? "";
      });
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to load captures",
      });
    }
  }, []);

  const loadCaptureDetails = useCallback(
    async (
      captureId: string,
      opts?: { offset?: number; filter?: string; burstGapMs?: number }
    ) => {
      if (!captureId) {
        setSelectedCapture(null);
        setSummary(null);
        setFlowsData(null);
        setPacketsData(null);
        setTimelineData(null);
        return;
      }
      try {
        const cap = await onyxApi.getCapture(captureId);
        setSelectedCapture(cap);
        if (cap.status === "capturing") {
          setSummary(null);
          setFlowsData(null);
          setPacketsData(null);
          setTimelineData(null);
          return;
        }
        const offsetVal = opts?.offset ?? 0;
        const filterVal = opts?.filter ?? "";
        const [sumRes, flowRes, pktRes, tlRes] = await Promise.allSettled([
          onyxApi.getCaptureSummary(captureId, opts?.burstGapMs),
          onyxApi.getCaptureFlows(captureId),
          onyxApi.getCapturePackets(captureId, {
            offset: offsetVal,
            limit: PACKET_PAGE_SIZE,
            filter: filterVal || undefined,
          }),
          onyxApi.getCaptureTimeline(captureId),
        ]);
        if (sumRes.status === "fulfilled") setSummary(sumRes.value);
        if (flowRes.status === "fulfilled") setFlowsData(flowRes.value);
        if (pktRes.status === "fulfilled") setPacketsData(pktRes.value);
        if (tlRes.status === "fulfilled") setTimelineData(tlRes.value);
      } catch (err) {
        setBanner({
          kind: "error",
          text: err instanceof Error ? err.message : "Failed to load capture details",
        });
      }
    },
    []
  );

  const selectCapture = useCallback((id: string) => {
    setSelectedId(id);
    setPacketOffset(0);
    setDisplayFilterInput("");
    setAppliedDisplayFilter("");
  }, []);

  const latestCaptureEventSeq = useMemo(() => {
    for (let i = liveEvents.length - 1; i >= 0; i -= 1) {
      if (liveEvents[i].category === "capture") return liveEvents[i].seq;
    }
    return 0;
  }, [liveEvents]);

  useEffect(() => {
    let active = true;
    const run = async () => {
      try {
        const res = await onyxApi.listCaptures({ limit: 100 });
        if (!active) return;
        const items = res.captures ?? [];
        setCaptureList(res);
        setSelectedId((prev) => {
          if (prev && items.some((c) => c.id === prev)) return prev;
          return items[0]?.id ?? "";
        });
      } catch (err) {
        if (!active) return;
        setBanner({
          kind: "error",
          text: err instanceof Error ? err.message : "Failed to load captures",
        });
      }
    };
    void run();
    return () => {
      active = false;
    };
  }, [latestCaptureEventSeq]);

  useEffect(() => {
    let active = true;
    const run = async () => {
      if (!selectedId) {
        if (!active) return;
        setSelectedCapture(null);
        setSummary(null);
        setFlowsData(null);
        setPacketsData(null);
        setTimelineData(null);
        return;
      }
      try {
        const cap = await onyxApi.getCapture(selectedId);
        if (!active) return;
        setSelectedCapture(cap);
        if (cap.status === "capturing") {
          setSummary(null);
          setFlowsData(null);
          setPacketsData(null);
          setTimelineData(null);
          return;
        }
        const [sumRes, flowRes, pktRes, tlRes] = await Promise.allSettled([
          onyxApi.getCaptureSummary(selectedId),
          onyxApi.getCaptureFlows(selectedId),
          onyxApi.getCapturePackets(selectedId, {
            offset: packetOffset,
            limit: PACKET_PAGE_SIZE,
            filter: appliedDisplayFilter || undefined,
          }),
          onyxApi.getCaptureTimeline(selectedId),
        ]);
        if (!active) return;
        if (sumRes.status === "fulfilled") setSummary(sumRes.value);
        if (flowRes.status === "fulfilled") setFlowsData(flowRes.value);
        if (pktRes.status === "fulfilled") setPacketsData(pktRes.value);
        if (tlRes.status === "fulfilled") setTimelineData(tlRes.value);
      } catch (err) {
        if (!active) return;
        setBanner({
          kind: "error",
          text: err instanceof Error ? err.message : "Failed to load capture details",
        });
      }
    };
    void run();
    return () => {
      active = false;
    };
  }, [selectedId, latestCaptureEventSeq, packetOffset, appliedDisplayFilter]);

  const handleValidateBpf = async () => {
    if (!requireAuth()) return;
    setBusyAction("validate-bpf");
    setBpfValidation(null);
    setBanner(null);
    try {
      const res = await onyxApi.validateCaptureBpf(bpfFilter);
      setBpfValidation(
        res.bpf_filter
          ? `Valid BPF (${res.instructions ?? 0} instruction(s))`
          : "Empty BPF filter (captures all frames on interface)"
      );
    } catch (err) {
      setBpfValidation(null);
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "BPF validation failed",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleStartCapture = async () => {
    if (!requireAuth()) return;
    if (!effectiveNodeId) {
      setBanner({ kind: "error", text: "Select a target node first." });
      return;
    }
    setBusyAction("start-capture");
    setBanner(null);
    try {
      const maxBytesVal = Math.max(1, Number(maxMiB) || 128) * 1024 * 1024;
      const rotateVal =
        rotateMiB.trim() !== "" && Number(rotateMiB) > 0
          ? Math.round(Number(rotateMiB) * 1024 * 1024)
          : null;
      const created = await onyxApi.startCapture({
        deployment_id: activeDeployment?.id ?? null,
        node_id: effectiveNodeId,
        vantage,
        bpf_filter: bpfFilter.trim(),
        snaplen: Number(snaplen) || 65535,
        max_bytes: maxBytesVal,
        max_seconds: Math.max(1, Number(maxSeconds) || 300),
        rotate_bytes: rotateVal,
        ring_files: Math.max(1, Number(ringFiles) || 5),
      });
      setBanner({
        kind: "ok",
        text: `Capture ${created.id} started on ${created.node_name ?? created.node_id} (${created.interface ?? created.vantage}).`,
      });
      await refreshCaptureList();
      setSelectedId(created.id);
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to start capture",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleStopCapture = async (captureId: string) => {
    if (!requireAuth()) return;
    setBusyAction(`stop-${captureId}`);
    setBanner(null);
    try {
      const stopped = await onyxApi.stopCapture(captureId);
      setBanner({
        kind: "ok",
        text: `Capture ${stopped.id} stopped and analyzed (${stopped.packets ?? 0} packets, ${formatBytes(stopped.wire_bytes ?? 0)} wire bytes).`,
      });
      await refreshCaptureList();
      setSelectedId(stopped.id);
      await loadCaptureDetails(stopped.id, { offset: 0, filter: "" });
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to stop capture",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleDeleteCapture = async (captureId: string) => {
    if (!requireAuth()) return;
    setBusyAction(`delete-${captureId}`);
    setBanner(null);
    try {
      await onyxApi.deleteCapture(captureId);
      setBanner({ kind: "ok", text: `Deleted capture ${captureId} and derived caches.` });
      if (selectedId === captureId) {
        setSelectedId("");
      }
      await refreshCaptureList();
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to delete capture",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleImportFile = async () => {
    if (!requireAuth()) return;
    const file = fileInputRef.current?.files?.[0];
    if (!file) {
      setBanner({ kind: "error", text: "Choose a .pcap or .pcapng file to import." });
      return;
    }
    setBusyAction("import-capture");
    setBanner(null);
    try {
      const imported = await onyxApi.importCapture(file);
      if (fileInputRef.current) fileInputRef.current.value = "";
      setBanner({
        kind: "ok",
        text: `Imported ${imported.original_filename ?? file.name} as ${imported.id} (${imported.packets ?? 0} packets, source=imported).`,
      });
      await refreshCaptureList();
      setSelectedId(imported.id);
      await loadCaptureDetails(imported.id, { offset: 0, filter: "" });
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "PCAP/PCAPNG import failed",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleApplyDisplayFilter = async () => {
    if (!selectedId) return;
    setBusyAction("filter-packets");
    setBanner(null);
    try {
      const trimmed = displayFilterInput.trim();
      const res = await onyxApi.getCapturePackets(selectedId, {
        offset: 0,
        limit: PACKET_PAGE_SIZE,
        filter: trimmed || undefined,
      });
      setAppliedDisplayFilter(trimmed);
      setPacketOffset(0);
      setPacketsData(res);
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Display filter query failed",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handlePagePackets = async (nextOffset: number) => {
    if (!selectedId || nextOffset < 0) return;
    setBusyAction("page-packets");
    try {
      const res = await onyxApi.getCapturePackets(selectedId, {
        offset: nextOffset,
        limit: PACKET_PAGE_SIZE,
        filter: appliedDisplayFilter || undefined,
      });
      setPacketOffset(nextOffset);
      setPacketsData(res);
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Packet pagination failed",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleRecomputeBursts = async () => {
    if (!selectedId) return;
    const gap = Number(burstGapInput);
    if (!Number.isFinite(gap) || gap < 1 || gap > 10000) {
      setBanner({ kind: "error", text: "Burst gap threshold must be between 1 and 10000 ms." });
      return;
    }
    setBusyAction("recompute-bursts");
    setBanner(null);
    try {
      const res = await onyxApi.getCaptureSummary(selectedId, gap);
      setSummary(res);
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to recompute burst stats",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const timelineChartRows = useMemo(() => {
    const bins = timelineData?.volume_bins ?? [];
    return bins.map((b) => ({
      label: formatClock(b.timestamp),
      timestamp: b.timestamp,
      kbps: Number((b.bps / 1000).toFixed(2)),
      ingress_bytes: b.ingress_bytes,
      egress_bytes: b.egress_bytes,
      total_bytes: b.total_bytes,
      packets: b.packets,
    }));
  }, [timelineData]);

  const timelineEventMarkers = useMemo(() => {
    const events = timelineData?.overlay_events ?? [];
    if (timelineChartRows.length === 0 || events.length === 0) return [];
    const binTimes = timelineChartRows.map((r) => ({
      label: r.label,
      ms: Date.parse(r.timestamp),
    }));
    const markers: { label: string; tag: string; color: string }[] = [];
    const seen = new Set<string>();
    for (const ev of events.slice(0, 20)) {
      const evMs = Date.parse(ev.timestamp);
      if (!Number.isFinite(evMs)) continue;
      let nearest = binTimes[0];
      let best = Math.abs(evMs - nearest.ms);
      for (const bt of binTimes) {
        const diff = Math.abs(evMs - bt.ms);
        if (diff < best) {
          best = diff;
          nearest = bt;
        }
      }
      const key = `${nearest.label}:${ev.event_type}`;
      if (seen.has(key)) continue;
      seen.add(key);
      const color =
        ev.category === "emulation"
          ? "#f59e0b"
          : ev.category === "tor"
            ? "#22d3ee"
            : "#34d399";
      markers.push({ label: nearest.label, tag: ev.event_type, color });
    }
    return markers;
  }, [timelineData, timelineChartRows]);

  const meanBps = useMemo(() => {
    const dur = summary?.duration_s ?? 0;
    const wb = summary?.wire_bytes ?? 0;
    if (dur <= 0) return null;
    return (wb * 8) / dur;
  }, [summary]);

  const tcpStats = summary?.tcp_stats;
  const cellEst = summary?.cell_count_estimate;
  const timing = summary?.timing;
  const histograms = summary?.size_histograms ?? {};
  const protoHierarchy = summary?.protocol_hierarchy ?? [];
  const pcapngComments = summary?.pcapng_comments ?? [];
  const packetRows = packetsData?.packets ?? [];
  const overlayEvents = timelineData?.overlay_events ?? [];
  const torChannels = flowsData?.tor_channels ?? [];
  const flowRows = flowsData?.flows ?? [];
  const tcpConvs = flowsData?.tcp_conversations ?? [];

  return (
    <div className="space-y-4">
      {/* Header & Capability Banner */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-lg font-semibold text-onyx-text">Packet Intelligence</h1>
            <ProvenanceBadge mode="real" />
            <ProvenanceBadge mode="inferred" />
          </div>
          <p className="text-xs text-onyx-muted mt-1">
            Least-privilege namespace capture via <code className="text-onyx-cyan">onyx-labd cap.*</code>{" "}
            and unprivileged TShark dissection with Apache Parquet caching.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ResearchBundleExportButton variant="packet-intelligence" compact />
          <StatusBadge
            variant={namespacedActive ? "ok" : "warning"}
            label={namespacedActive ? "LIVE CAPTURE READY" : "OFFLINE ANALYSIS MODE"}
          />
          <StatusBadge
            variant={capabilities?.tools?.tshark?.found ? "ok" : "failed"}
            label={capabilities?.tools?.tshark?.found ? "TSHARK READY" : "TSHARK MISSING"}
          />
          <StatusBadge
            variant={capabilities?.tools?.editcap?.found ? "ok" : "warning"}
            label={capabilities?.tools?.editcap?.found ? "PCAP EXPORT READY" : "EDITCAP MISSING"}
          />
          {captureList && (
            <span className="text-[11px] font-mono text-onyx-muted border border-onyx-border rounded px-2 py-1 bg-onyx-surface">
              Quota: {formatBytes(captureList.total_stored_bytes ?? 0)} /{" "}
              {formatBytes(captureList.quota_cap_bytes ?? 0)}
            </span>
          )}
        </div>
      </div>

      {/* Scientific Observability Boundary Notice */}
      <div className="rounded border border-onyx-cyan/30 bg-onyx-cyan/5 px-3 py-2 text-xs text-onyx-text flex flex-wrap items-center justify-between gap-2">
        <span>
          <strong className="text-onyx-cyan">Observable Boundary:</strong> Packets ≠ TCP segments ≠ TLS
          records ≠ Tor cells. Captures observe IP/TCP headers and TLS record metadata only — Tor cell
          commands, circuit IDs, stream IDs, and relay payloads remain encrypted inside TLS.
        </span>
        <span className="font-mono text-[11px] text-onyx-muted">
          TShark runs unprivileged on stored files only
        </span>
      </div>

      {banner && (
        <div
          className={`rounded border px-3 py-2 text-xs flex items-center justify-between ${
            banner.kind === "ok"
              ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
              : "border-rose-500/40 bg-rose-500/10 text-rose-200"
          }`}
        >
          <span>{banner.text}</span>
          <button
            type="button"
            onClick={() => setBanner(null)}
            className="text-[11px] underline ml-3"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Top Controls: Live Capture + Offline Import */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <Panel
          title="Live Namespace Capture (onyx-labd cap.*)"
          subtitle={
            namespacedActive
              ? `Active Namespaced Deployment: ${activeDeployment?.id}`
              : "Requires an active Namespaced Tor deployment with onyx-labd running"
          }
          className="xl:col-span-2"
        >
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            <label className="space-y-1">
              <span className="text-onyx-muted block">Target Node</span>
              <select
                aria-label="Capture target node"
                value={effectiveNodeId}
                onChange={(e) => setNodeId(e.target.value)}
                disabled={!namespacedActive}
                className="w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-onyx-text disabled:opacity-50"
              >
                {deploymentNodes.length === 0 ? (
                  <option value="">No active deployment nodes</option>
                ) : (
                  deploymentNodes.map((n) => {
                    const firstAddr = (n.addresses ?? [])[0];
                    return (
                      <option key={n.node_id} value={n.node_id}>
                        {n.node_name} ({n.kind}
                        {firstAddr ? ` · ${firstAddr}` : ""})
                      </option>
                    );
                  })
                )}
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-onyx-muted block">Capture Vantage</span>
              <select
                aria-label="Capture vantage"
                value={vantage}
                onChange={(e) => setVantage(e.target.value as VantageOption)}
                disabled={!namespacedActive}
                className="w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-onyx-text disabled:opacity-50"
              >
                {VANTAGE_OPTIONS.map((v) => (
                  <option key={v.value} value={v.value}>
                    {v.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-onyx-muted block">Snaplen (bytes)</span>
              <select
                aria-label="Capture snaplen"
                value={snaplen}
                onChange={(e) => setSnaplen(e.target.value)}
                disabled={!namespacedActive}
                className="w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-onyx-text disabled:opacity-50"
              >
                <option value="65535">65535 (full packet — full TLS dissection)</option>
                <option value="262144">262144 (max full frame)</option>
                <option value="1600">1600 (standard Ethernet MTU)</option>
                <option value="256">256 (headers + first TLS record)</option>
                <option value="128">128 (compact header-only)</option>
              </select>
            </label>

            <div className="md:col-span-2 space-y-1">
              <span className="text-onyx-muted block">
                BPF Capture Filter (optional, compiled in labd)
              </span>
              <div className="flex gap-2">
                <input
                  type="text"
                  aria-label="BPF capture filter"
                  value={bpfFilter}
                  onChange={(e) => setBpfFilter(e.target.value)}
                  placeholder="e.g. tcp or port 7001 (leave blank for unfiltered interface counter agreement)"
                  disabled={!namespacedActive}
                  className="flex-1 rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-onyx-text disabled:opacity-50"
                />
                <button
                  type="button"
                  onClick={() => void handleValidateBpf()}
                  disabled={!namespacedActive || busyAction !== null}
                  className="rounded border border-onyx-border bg-onyx-surface px-2.5 py-1.5 text-onyx-text hover:border-onyx-cyan disabled:opacity-40"
                >
                  Validate BPF
                </button>
              </div>
              {bpfValidation && (
                <p className="text-[11px] text-emerald-300 font-mono">{bpfValidation}</p>
              )}
            </div>

            <div className="grid grid-cols-2 gap-2">
              <label className="space-y-1">
                <span className="text-onyx-muted block">Max Dur (s)</span>
                <input
                  type="number"
                  min={1}
                  max={86400}
                  value={maxSeconds}
                  onChange={(e) => setMaxSeconds(e.target.value)}
                  disabled={!namespacedActive}
                  className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-onyx-text disabled:opacity-50"
                />
              </label>
              <label className="space-y-1">
                <span className="text-onyx-muted block">Max Size (MiB)</span>
                <input
                  type="number"
                  min={1}
                  max={4096}
                  value={maxMiB}
                  onChange={(e) => setMaxMiB(e.target.value)}
                  disabled={!namespacedActive}
                  className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-onyx-text disabled:opacity-50"
                />
              </label>
            </div>

            <div className="md:col-span-2 grid grid-cols-2 gap-2">
              <label className="space-y-1">
                <span className="text-onyx-muted block">Ring Rotate (MiB, optional)</span>
                <input
                  type="number"
                  min={1}
                  max={1024}
                  value={rotateMiB}
                  onChange={(e) => setRotateMiB(e.target.value)}
                  placeholder="single file"
                  disabled={!namespacedActive}
                  className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-onyx-text disabled:opacity-50"
                />
              </label>
              <label className="space-y-1">
                <span className="text-onyx-muted block">Ring Files</span>
                <input
                  type="number"
                  min={1}
                  max={50}
                  value={ringFiles}
                  onChange={(e) => setRingFiles(e.target.value)}
                  disabled={!namespacedActive}
                  className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-onyx-text disabled:opacity-50"
                />
              </label>
            </div>

            <div className="flex items-end">
              <button
                type="button"
                onClick={() => void handleStartCapture()}
                disabled={!namespacedActive || busyAction !== null}
                className="w-full rounded bg-onyx-cyan/20 border border-onyx-cyan text-onyx-cyan hover:bg-onyx-cyan/30 px-3 py-1.5 font-semibold disabled:opacity-40"
              >
                {busyAction === "start-capture" ? "Starting..." : "Start Live Capture"}
              </button>
            </div>
          </div>
          <p className="text-[11px] text-onyx-muted mt-2">
            {VANTAGE_OPTIONS.find((v) => v.value === vantage)?.hint}
          </p>
        </Panel>

        <Panel
          title="Import Offline PCAP / PCAPNG"
          subtitle="Analyzed without association to any deployment or experiment run"
        >
          <div className="space-y-3 text-xs">
            <p className="text-onyx-muted leading-relaxed">
              Upload any standard <code className="text-onyx-cyan">.pcap</code> or{" "}
              <code className="text-onyx-cyan">.pcapng</code> capture. Imported files are hashed
              (SHA-256), stored under generated IDs, tagged{" "}
              <code className="text-onyx-text">source=imported</code>, and dissected by unprivileged
              TShark into a Parquet cache.
            </p>
            <input
              ref={fileInputRef}
              type="file"
              accept=".pcap,.pcapng,.cap"
              aria-label="Import PCAP or PCAPNG file"
              className="block w-full text-xs text-onyx-muted file:mr-3 file:rounded file:border file:border-onyx-border file:bg-onyx-bg file:px-3 file:py-1.5 file:text-xs file:text-onyx-text hover:file:border-onyx-cyan"
            />
            <button
              type="button"
              onClick={() => void handleImportFile()}
              disabled={busyAction !== null || !capabilities?.tools?.tshark?.found}
              className="w-full rounded bg-onyx-surface border border-onyx-cyan/70 text-onyx-cyan hover:bg-onyx-cyan/15 px-3 py-1.5 font-semibold disabled:opacity-40"
            >
              {busyAction === "import-capture"
                ? "Importing & Analyzing..."
                : "Import & Analyze Capture"}
            </button>
          </div>
        </Panel>
      </div>

      {/* Capture Inventory */}
      <Panel
        title="Capture Sessions & Imported Artefacts"
        subtitle={`${captureList?.count ?? 0} stored capture(s)`}
        actions={
          <button
            type="button"
            onClick={() => void refreshCaptureList()}
            className="rounded border border-onyx-border px-2.5 py-1 text-[11px] text-onyx-muted hover:text-onyx-text hover:border-onyx-cyan"
          >
            Refresh
          </button>
        }
      >
        {captures.length === 0 ? (
          <div className="py-6 text-center text-xs text-onyx-muted">
            No packet captures recorded yet. Start a live namespace capture above or import a
            PCAP/PCAPNG file.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-onyx-border text-[11px] text-onyx-muted uppercase">
                  <th className="py-2 pr-3">Capture ID</th>
                  <th className="py-2 pr-3">Source</th>
                  <th className="py-2 pr-3">Target / Vantage</th>
                  <th className="py-2 pr-3">Format</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3 text-right">Packets</th>
                  <th className="py-2 pr-3 text-right">Wire Bytes</th>
                  <th className="py-2 pr-3">SHA-256</th>
                  <th className="py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {captures.map((cap) => {
                  const isSelected = cap.id === selectedId;
                  return (
                    <tr
                      key={cap.id}
                      onClick={() => selectCapture(cap.id)}
                      className={`border-b border-onyx-border/50 cursor-pointer transition-colors ${
                        isSelected ? "bg-onyx-cyan/10" : "hover:bg-onyx-surface/60"
                      }`}
                    >
                      <td className="py-2 pr-3 font-mono text-onyx-cyan">
                        {cap.id}
                        {cap.original_filename && (
                          <div className="text-[10px] text-onyx-muted">{cap.original_filename}</div>
                        )}
                      </td>
                      <td className="py-2 pr-3">
                        <div className="flex items-center gap-1.5">
                          <ProvenanceBadge
                            mode={cap.mode}
                            conditionsEmulated={Boolean(cap.conditions_emulated)}
                          />
                          <span className="font-mono text-[11px] text-onyx-muted">{cap.source}</span>
                        </div>
                      </td>
                      <td className="py-2 pr-3">
                        <div className="text-onyx-text">
                          {cap.node_name ?? (cap.source === "imported" ? "Standalone Import" : "—")}
                        </div>
                        <div className="text-[11px] font-mono text-onyx-muted">
                          {cap.vantage}
                          {cap.interface ? ` · ${cap.interface}` : ""}
                        </div>
                      </td>
                      <td className="py-2 pr-3 font-mono uppercase text-[11px]">
                        {cap.format}
                        {cap.parquet_cached && (
                          <span className="ml-1.5 text-[10px] text-emerald-300">PARQUET</span>
                        )}
                      </td>
                      <td className="py-2 pr-3">
                        <StatusBadge variant={captureStatusVariant(cap.status)} label={cap.status} />
                      </td>
                      <td className="py-2 pr-3 text-right font-mono">{cap.packets ?? 0}</td>
                      <td className="py-2 pr-3 text-right font-mono">
                        {formatBytes(cap.wire_bytes ?? 0)}
                      </td>
                      <td
                        className="py-2 pr-3 font-mono text-[11px] text-onyx-muted"
                        title={cap.sha256 ?? ""}
                      >
                        {cap.sha256 ? `${cap.sha256.slice(0, 12)}…` : "—"}
                      </td>
                      <td
                        className="py-2 text-right space-x-1.5 whitespace-nowrap"
                        onClick={(e) => e.stopPropagation()}
                      >
                        {cap.status === "capturing" ? (
                          <button
                            type="button"
                            onClick={() => void handleStopCapture(cap.id)}
                            disabled={busyAction !== null}
                            className="rounded border border-amber-400/70 bg-amber-500/15 px-2 py-1 text-[11px] text-amber-200 hover:bg-amber-500/25 disabled:opacity-40"
                          >
                            Stop & Analyze
                          </button>
                        ) : (
                          <>
                            <a
                              href={onyxApi.getCaptureDownloadUrl(cap.id, "pcapng")}
                              className="inline-block rounded border border-onyx-border px-2 py-1 text-[11px] text-onyx-text hover:border-onyx-cyan"
                            >
                              PCAPNG
                            </a>
                            <a
                              href={onyxApi.getCaptureDownloadUrl(cap.id, "pcap")}
                              className="inline-block rounded border border-onyx-border px-2 py-1 text-[11px] text-onyx-text hover:border-onyx-cyan"
                            >
                              PCAP
                            </a>
                          </>
                        )}
                        <button
                          type="button"
                          onClick={() => void handleDeleteCapture(cap.id)}
                          disabled={busyAction !== null}
                          className="rounded border border-rose-500/40 px-2 py-1 text-[11px] text-rose-300 hover:bg-rose-500/15 disabled:opacity-40"
                        >
                          Delete
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      {/* Deep Analysis Workbench */}
      {selectedCapture && (
        <div className="space-y-4">
          {selectedCapture.status === "capturing" ? (
            <Panel
              title={`Live Capture In Progress — ${selectedCapture.id}`}
              subtitle={`Capturing on ${selectedCapture.netns}:${selectedCapture.interface} (${selectedCapture.vantage})`}
              actions={
                <button
                  type="button"
                  onClick={() => void handleStopCapture(selectedCapture.id)}
                  disabled={busyAction !== null}
                  className="rounded border border-amber-400 bg-amber-500/20 px-3 py-1.5 text-xs font-semibold text-amber-200 hover:bg-amber-500/30"
                >
                  Stop & Run TShark Analysis
                </button>
              }
            >
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs font-mono">
                <MetricTile
                  label="Current File Bytes"
                  value={formatBytes(selectedCapture.size_bytes ?? 0)}
                  mode="real"
                  source="labd.cap:status"
                />
                <MetricTile
                  label="Elapsed"
                  value={
                    selectedCapture.live_elapsed_s !== null &&
                    selectedCapture.live_elapsed_s !== undefined
                      ? `${selectedCapture.live_elapsed_s.toFixed(1)} s`
                      : "—"
                  }
                  mode="real"
                  source="labd.cap:status"
                />
                <MetricTile
                  label="Snaplen"
                  value={`${selectedCapture.snaplen} B`}
                  mode="real"
                  source="capture.config"
                />
                <MetricTile
                  label="BPF Filter"
                  value={selectedCapture.bpf_filter || "(unfiltered)"}
                  mode="real"
                  source="labd.cap:bpf"
                />
              </div>
            </Panel>
          ) : summary ? (
            <>
              {/* Top Metric Tiles */}
              <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
                <MetricTile
                  label="Captured Packets"
                  value={String(summary.packet_count ?? 0)}
                  subtitle={`${(summary.duration_s ?? 0).toFixed(2)} s span`}
                  mode={summary.mode}
                  conditionsEmulated={Boolean(summary.conditions_emulated)}
                  source="pcap:tshark"
                />
                <MetricTile
                  label="Wire Bytes (frame.len)"
                  value={formatBytes(summary.wire_bytes ?? 0)}
                  subtitle={meanBps !== null ? formatBps(meanBps) : "—"}
                  mode={summary.mode}
                  conditionsEmulated={Boolean(summary.conditions_emulated)}
                  source="pcap:tshark"
                />
                <MetricTile
                  label="Counter Agreement"
                  value={
                    summary.counter_comparison
                      ? `${summary.counter_comparison.pct_diff.toFixed(2)}% diff`
                      : "N/A"
                  }
                  subtitle={
                    summary.counter_comparison
                      ? summary.counter_comparison.within_2pct
                        ? "PASS (<= 2% vs kernel)"
                        : summary.counter_comparison.bpf_filtered
                          ? "BPF filtered"
                          : `Iface ${formatBytes(summary.counter_comparison.iface_total_bytes_delta)}`
                      : "Imported capture"
                  }
                  mode="real"
                  source="labd.link:stats"
                />
                <MetricTile
                  label="TCP Anomalies"
                  value={`${tcpStats?.retransmissions ?? 0} retx`}
                  subtitle={`${tcpStats?.duplicate_acks ?? 0} dup-ack · ${tcpStats?.zero_windows ?? 0} zwnd`}
                  mode={summary.mode}
                  source="pcap:tshark"
                />
                <MetricTile
                  label="Median TCP ACK RTT"
                  value={
                    tcpStats?.ack_rtt_ms?.median !== null &&
                    tcpStats?.ack_rtt_ms?.median !== undefined
                      ? `${tcpStats.ack_rtt_ms.median.toFixed(2)} ms`
                      : "—"
                  }
                  subtitle={`n=${tcpStats?.ack_rtt_ms?.count ?? 0} ACKs`}
                  mode={summary.mode}
                  source="pcap:tshark"
                />
                <MetricTile
                  label="Est. Tor Cells"
                  value={(cellEst?.estimated_cells ?? 0).toFixed(1)}
                  subtitle={`${formatBytes(cellEst?.tls_app_data_bytes ?? 0)} TLS AppData / ${cellEst?.cell_size_bytes ?? 514} B`}
                  mode="inferred"
                  source="pcap:tls_record_heuristic"
                />
              </div>

              {/* Inferred Cell Estimate Caveat & PCAPNG Metadata */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 text-xs">
                <div className="rounded border border-amber-500/30 bg-amber-500/5 p-3 space-y-1">
                  <div className="flex items-center gap-2">
                    <ProvenanceBadge mode="inferred" />
                    <span className="font-semibold text-amber-200">
                      Tor Cell-Count Estimate ({cellEst?.estimated_cells_floor ?? 0} floor /{" "}
                      {(cellEst?.estimated_cells ?? 0).toFixed(2)} exact)
                    </span>
                  </div>
                  <p className="text-[11px] text-onyx-muted leading-relaxed">
                    {cellEst?.error_discussion ?? ""}
                  </p>
                </div>

                <div className="rounded border border-onyx-border bg-onyx-surface p-3 space-y-1 font-mono text-[11px]">
                  <div className="flex items-center justify-between">
                    <span className="font-sans font-semibold text-xs text-onyx-text">
                      Artefact Provenance & PCAPNG Metadata
                    </span>
                    <span className="text-onyx-muted">
                      Parquet rows: {summary.parquet_rows ?? 0}
                    </span>
                  </div>
                  <div className="text-onyx-muted break-all">
                    SHA-256: <span className="text-onyx-cyan">{summary.sha256 ?? "—"}</span>
                  </div>
                  {pcapngComments.length > 0 ? (
                    <div className="text-onyx-muted break-all">
                      SHB Comment: <span className="text-onyx-text">{pcapngComments[0]}</span>
                    </div>
                  ) : (
                    <div className="text-onyx-muted">
                      SHB Comment: none embedded ({summary.format})
                    </div>
                  )}
                </div>
              </div>

              {/* Analysis Tabs */}
              <div className="flex flex-wrap gap-2 border-b border-onyx-border pb-2">
                {(
                  [
                    ["histograms", "Size Histograms (4 Layers)"],
                    ["flows", `Flows & Tor Channels (${flowsData?.flow_count ?? 0})`],
                    ["protocol-timing", "Protocol Hierarchy & Bursts"],
                    ["packets", `Packet Table (${packetsData?.total ?? summary.packet_count ?? 0})`],
                    ["timeline", "Timeline Overlay"],
                  ] as [AnalysisTab, string][]
                ).map(([tabId, label]) => (
                  <button
                    key={tabId}
                    type="button"
                    onClick={() => setActiveTab(tabId)}
                    className={`rounded px-3 py-1.5 text-xs font-medium transition-colors ${
                      activeTab === tabId
                        ? "bg-onyx-cyan/20 text-onyx-cyan border border-onyx-cyan/60"
                        : "bg-onyx-surface text-onyx-muted border border-onyx-border hover:text-onyx-text"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>

              {/* TAB 1: Separated 4-Layer Size Histograms */}
              {activeTab === "histograms" && (
                <Panel
                  title="Separated Protocol-Layer Size Distributions"
                  subtitle="frame.len vs ip.len vs tcp.len vs tls.record.length — never conflated"
                >
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                    {HISTOGRAM_LAYERS.map((cfg) => (
                      <HistogramCard
                        key={cfg.key}
                        title={cfg.title}
                        color={cfg.color}
                        layer={histograms[cfg.key]}
                      />
                    ))}
                  </div>
                </Panel>
              )}

              {/* TAB 2: Flows & Tor-Channel Mapping */}
              {activeTab === "flows" && (
                <div className="space-y-4">
                  <Panel
                    title="Matched Tor & Lab Channels (Address-Level Mapping)"
                    subtitle="Matched against deployment node IPv4 addresses and ORPort / DirPort / PTPort / HTTP ports"
                    actions={<ProvenanceBadge mode="real" />}
                  >
                    {torChannels.length === 0 ? (
                      <p className="text-xs text-onyx-muted py-3">
                        No deployment node address matches recorded (expected for standalone imported
                        PCAPs).
                      </p>
                    ) : (
                      <div className="overflow-x-auto">
                        <table className="w-full text-left text-xs border-collapse">
                          <thead>
                            <tr className="border-b border-onyx-border text-[11px] text-onyx-muted uppercase">
                              <th className="py-2 pr-3">Channel</th>
                              <th className="py-2 pr-3">Role</th>
                              <th className="py-2 pr-3">Port</th>
                              <th className="py-2 pr-3 text-right">Packets</th>
                              <th className="py-2 pr-3 text-right">Wire Bytes</th>
                              <th className="py-2 pr-3 text-right">TLS Records</th>
                              <th className="py-2 text-right">TLS App Data</th>
                            </tr>
                          </thead>
                          <tbody>
                            {torChannels.map((ch) => (
                              <tr
                                key={`${ch.node_id}-${ch.port_role}-${ch.port}`}
                                className="border-b border-onyx-border/50"
                              >
                                <td className="py-2 pr-3 text-onyx-text font-medium">{ch.label}</td>
                                <td className="py-2 pr-3 font-mono text-onyx-cyan">
                                  {ch.port_role}
                                </td>
                                <td className="py-2 pr-3 font-mono">{ch.port ?? "—"}</td>
                                <td className="py-2 pr-3 text-right font-mono">{ch.packets ?? 0}</td>
                                <td className="py-2 pr-3 text-right font-mono">
                                  {formatBytes(ch.bytes ?? 0)}
                                </td>
                                <td className="py-2 pr-3 text-right font-mono">
                                  {ch.tls_record_count ?? 0}
                                </td>
                                <td className="py-2 text-right font-mono">
                                  {formatBytes(ch.tls_app_data_bytes ?? 0)}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </Panel>

                  <Panel
                    title="5-Tuple Directional Flows"
                    subtitle={`${flowsData?.flow_count ?? 0} flow(s) ordered by wire bytes`}
                  >
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs border-collapse">
                        <thead>
                          <tr className="border-b border-onyx-border text-[11px] text-onyx-muted uppercase">
                            <th className="py-2 pr-3">Proto</th>
                            <th className="py-2 pr-3">Source</th>
                            <th className="py-2 pr-3">Destination</th>
                            <th className="py-2 pr-3">Dir</th>
                            <th className="py-2 pr-3 text-right">Pkts</th>
                            <th className="py-2 pr-3 text-right">Wire B</th>
                            <th className="py-2 pr-3 text-right">TCP Payload</th>
                            <th className="py-2 pr-3 text-right">TLS Recs</th>
                            <th className="py-2 pr-3">Mapped Channel</th>
                          </tr>
                        </thead>
                        <tbody>
                          {flowRows.map((fl) => (
                            <tr
                              key={fl.flow_id}
                              className="border-b border-onyx-border/50 font-mono"
                            >
                              <td className="py-1.5 pr-3 text-onyx-cyan">{fl.protocol}</td>
                              <td className="py-1.5 pr-3">
                                {fl.src_ip}
                                {fl.src_port !== null && fl.src_port !== undefined
                                  ? `:${fl.src_port}`
                                  : ""}
                              </td>
                              <td className="py-1.5 pr-3">
                                {fl.dst_ip}
                                {fl.dst_port !== null && fl.dst_port !== undefined
                                  ? `:${fl.dst_port}`
                                  : ""}
                              </td>
                              <td className="py-1.5 pr-3 text-[11px] text-onyx-muted">
                                {fl.direction}
                              </td>
                              <td className="py-1.5 pr-3 text-right">{fl.packets}</td>
                              <td className="py-1.5 pr-3 text-right">{formatBytes(fl.bytes)}</td>
                              <td className="py-1.5 pr-3 text-right">
                                {formatBytes(fl.tcp_payload_bytes ?? 0)}
                              </td>
                              <td className="py-1.5 pr-3 text-right">
                                {fl.tls_record_count ?? 0}
                              </td>
                              <td className="py-1.5 pr-3 font-sans text-[11px] text-emerald-300">
                                {fl.tor_channel?.label ?? "—"}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </Panel>

                  {tcpConvs.length > 0 && (
                    <Panel
                      title="TShark Bidirectional TCP Conversations (conv,tcp)"
                      subtitle={`${tcpConvs.length} conversation(s)`}
                    >
                      <div className="overflow-x-auto">
                        <table className="w-full text-left text-xs font-mono border-collapse">
                          <thead>
                            <tr className="border-b border-onyx-border text-[11px] text-onyx-muted uppercase font-sans">
                              <th className="py-2 pr-3">Endpoint A</th>
                              <th className="py-2 pr-3">Endpoint B</th>
                              <th className="py-2 pr-3 text-right">A -&gt; B</th>
                              <th className="py-2 pr-3 text-right">B -&gt; A</th>
                              <th className="py-2 pr-3 text-right">Total Frames</th>
                              <th className="py-2 pr-3 text-right">Total Bytes</th>
                              <th className="py-2 text-right">Duration (s)</th>
                            </tr>
                          </thead>
                          <tbody>
                            {tcpConvs.map((c, idx) => (
                              <tr
                                key={`${c.endpoint_a}-${c.endpoint_b}-${idx}`}
                                className="border-b border-onyx-border/50"
                              >
                                <td className="py-1.5 pr-3">{c.endpoint_a}</td>
                                <td className="py-1.5 pr-3">{c.endpoint_b}</td>
                                <td className="py-1.5 pr-3 text-right">
                                  {c.frames_a_to_b} ({formatBytes(c.bytes_a_to_b)})
                                </td>
                                <td className="py-1.5 pr-3 text-right">
                                  {c.frames_b_to_a} ({formatBytes(c.bytes_b_to_a)})
                                </td>
                                <td className="py-1.5 pr-3 text-right">{c.total_frames}</td>
                                <td className="py-1.5 pr-3 text-right">
                                  {formatBytes(c.total_bytes)}
                                </td>
                                <td className="py-1.5 text-right">{c.duration_s.toFixed(3)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </Panel>
                  )}
                </div>
              )}

              {/* TAB 3: Protocol Hierarchy & Timing/Bursts */}
              {activeTab === "protocol-timing" && (
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  <Panel
                    title="Protocol Hierarchy (tshark -qz io,phs)"
                    subtitle={`${protoHierarchy.length} dissected protocol layer(s)`}
                  >
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs font-mono border-collapse">
                        <thead>
                          <tr className="border-b border-onyx-border text-[11px] text-onyx-muted uppercase font-sans">
                            <th className="py-2 pr-3">Protocol</th>
                            <th className="py-2 pr-3 text-right">Frames</th>
                            <th className="py-2 pr-3 text-right">% Frames</th>
                            <th className="py-2 pr-3 text-right">Bytes</th>
                            <th className="py-2 text-right">% Bytes</th>
                          </tr>
                        </thead>
                        <tbody>
                          {protoHierarchy.map((node, idx) => (
                            <tr
                              key={`${node.protocol}-${node.depth}-${idx}`}
                              className="border-b border-onyx-border/50"
                            >
                              <td
                                className="py-1.5 pr-3 text-onyx-cyan"
                                style={{ paddingLeft: `${node.depth * 14}px` }}
                              >
                                {node.depth > 0 ? "└ " : ""}
                                {node.protocol}
                              </td>
                              <td className="py-1.5 pr-3 text-right">{node.frames}</td>
                              <td className="py-1.5 pr-3 text-right">
                                {node.pct_frames.toFixed(1)}%
                              </td>
                              <td className="py-1.5 pr-3 text-right">{formatBytes(node.bytes)}</td>
                              <td className="py-1.5 text-right">{node.pct_bytes.toFixed(1)}%</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </Panel>

                  <Panel
                    title="Inter-Arrival Timing & Burst Detection"
                    subtitle={`Burst gap threshold: ${timing?.burst_gap_ms ?? 50} ms`}
                    actions={
                      <div className="flex items-center gap-1.5">
                        <input
                          type="number"
                          min={1}
                          max={10000}
                          value={burstGapInput}
                          onChange={(e) => setBurstGapInput(e.target.value)}
                          aria-label="Burst gap threshold ms"
                          className="w-20 rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-xs font-mono text-onyx-text"
                        />
                        <button
                          type="button"
                          onClick={() => void handleRecomputeBursts()}
                          disabled={busyAction !== null}
                          className="rounded border border-onyx-border px-2 py-1 text-[11px] text-onyx-cyan hover:border-onyx-cyan"
                        >
                          Recompute
                        </button>
                      </div>
                    }
                  >
                    <div className="space-y-3 text-xs">
                      <div className="grid grid-cols-3 gap-2 font-mono">
                        <div className="rounded border border-onyx-border bg-onyx-bg/60 p-2">
                          <span className="text-[10px] text-onyx-muted block">IAT Median</span>
                          <span className="text-onyx-text">
                            {timing?.iat_ms?.median !== null &&
                            timing?.iat_ms?.median !== undefined
                              ? `${timing.iat_ms.median.toFixed(3)} ms`
                              : "—"}
                          </span>
                        </div>
                        <div className="rounded border border-onyx-border bg-onyx-bg/60 p-2">
                          <span className="text-[10px] text-onyx-muted block">IAT Mean</span>
                          <span className="text-onyx-text">
                            {timing?.iat_ms?.mean !== null && timing?.iat_ms?.mean !== undefined
                              ? `${timing.iat_ms.mean.toFixed(3)} ms`
                              : "—"}
                          </span>
                        </div>
                        <div className="rounded border border-onyx-border bg-onyx-bg/60 p-2">
                          <span className="text-[10px] text-onyx-muted block">IAT p95</span>
                          <span className="text-onyx-text">
                            {timing?.iat_ms?.p95 !== null && timing?.iat_ms?.p95 !== undefined
                              ? `${timing.iat_ms.p95.toFixed(3)} ms`
                              : "—"}
                          </span>
                        </div>
                        <div className="rounded border border-onyx-border bg-onyx-bg/60 p-2">
                          <span className="text-[10px] text-onyx-muted block">Bursts Detected</span>
                          <span className="text-onyx-cyan">{timing?.burst_count ?? 0}</span>
                        </div>
                        <div className="rounded border border-onyx-border bg-onyx-bg/60 p-2">
                          <span className="text-[10px] text-onyx-muted block">Mean Burst Size</span>
                          <span className="text-onyx-text">
                            {formatBytes(Math.round(timing?.mean_burst_bytes ?? 0))}
                          </span>
                        </div>
                        <div className="rounded border border-onyx-border bg-onyx-bg/60 p-2">
                          <span className="text-[10px] text-onyx-muted block">Max Burst Size</span>
                          <span className="text-onyx-text">
                            {formatBytes(timing?.max_burst_bytes ?? 0)}
                          </span>
                        </div>
                      </div>

                      {(timing?.bursts ?? []).length > 0 && (
                        <div className="overflow-x-auto max-h-60 overflow-y-auto">
                          <table className="w-full text-left text-[11px] font-mono border-collapse">
                            <thead>
                              <tr className="border-b border-onyx-border text-onyx-muted font-sans uppercase">
                                <th className="py-1.5 pr-2">Start (UTC)</th>
                                <th className="py-1.5 pr-2 text-right">Duration (ms)</th>
                                <th className="py-1.5 pr-2 text-right">Packets</th>
                                <th className="py-1.5 text-right">Bytes</th>
                              </tr>
                            </thead>
                            <tbody>
                              {(timing?.bursts ?? []).slice(0, 20).map((b, idx) => (
                                <tr
                                  key={`${b.start_epoch}-${idx}`}
                                  className="border-b border-onyx-border/40"
                                >
                                  <td className="py-1 pr-2">{formatEpochTime(b.start_epoch)}</td>
                                  <td className="py-1 pr-2 text-right">
                                    {b.duration_ms.toFixed(2)}
                                  </td>
                                  <td className="py-1 pr-2 text-right">{b.packets}</td>
                                  <td className="py-1 text-right">{formatBytes(b.bytes)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  </Panel>
                </div>
              )}

              {/* TAB 4: Paged Packet Table (Parquet Cache + TShark -Y Filter) */}
              {activeTab === "packets" && (
                <Panel
                  title="Dissected Packet Table"
                  subtitle={
                    packetsData
                      ? `Showing ${packetRows.length} of ${packetsData.total} packet(s) · source: ${packetsData.source}`
                      : "Loading packets..."
                  }
                  actions={
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        type="text"
                        aria-label="TShark display filter"
                        value={displayFilterInput}
                        onChange={(e) => setDisplayFilterInput(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") void handleApplyDisplayFilter();
                        }}
                        placeholder="TShark -Y filter (e.g. tls, tcp.analysis.retransmission)"
                        className="w-64 rounded border border-onyx-border bg-onyx-bg px-2.5 py-1 text-xs font-mono text-onyx-text"
                      />
                      <button
                        type="button"
                        onClick={() => void handleApplyDisplayFilter()}
                        disabled={busyAction !== null}
                        className="rounded border border-onyx-cyan/70 bg-onyx-cyan/15 px-2.5 py-1 text-xs text-onyx-cyan hover:bg-onyx-cyan/25"
                      >
                        Apply -Y
                      </button>
                      {appliedDisplayFilter && (
                        <button
                          type="button"
                          onClick={() => {
                            setDisplayFilterInput("");
                            setAppliedDisplayFilter("");
                            setPacketOffset(0);
                            if (selectedId) {
                              void loadCaptureDetails(selectedId, { offset: 0, filter: "" });
                            }
                          }}
                          className="rounded border border-onyx-border px-2 py-1 text-xs text-onyx-muted hover:text-onyx-text"
                        >
                          Clear
                        </button>
                      )}
                    </div>
                  }
                >
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-[11px] font-mono border-collapse">
                      <thead>
                        <tr className="border-b border-onyx-border text-onyx-muted font-sans uppercase">
                          <th className="py-2 pr-2">#</th>
                          <th className="py-2 pr-2">UTC Time</th>
                          <th className="py-2 pr-2">Proto</th>
                          <th className="py-2 pr-2">Source</th>
                          <th className="py-2 pr-2">Destination</th>
                          <th className="py-2 pr-2 text-right">Frame</th>
                          <th className="py-2 pr-2 text-right">IP</th>
                          <th className="py-2 pr-2 text-right">TCP</th>
                          <th className="py-2 pr-2">TLS Recs</th>
                          <th className="py-2">Info</th>
                        </tr>
                      </thead>
                      <tbody>
                        {packetRows.map((pkt) => {
                          const tlsLens = pkt.tls_record_lengths ?? [];
                          return (
                            <tr
                              key={`${pkt.frame_number}-${pkt.time_epoch}`}
                              className={`border-b border-onyx-border/40 ${
                                pkt.tcp_retransmission
                                  ? "bg-rose-500/10"
                                  : "hover:bg-onyx-surface/60"
                              }`}
                            >
                              <td className="py-1.5 pr-2 text-onyx-muted">{pkt.frame_number}</td>
                              <td className="py-1.5 pr-2 whitespace-nowrap">
                                {formatEpochTime(pkt.time_epoch)}
                              </td>
                              <td className="py-1.5 pr-2 text-onyx-cyan">{pkt.protocol}</td>
                              <td className="py-1.5 pr-2 whitespace-nowrap">
                                {pkt.ip_src || "—"}
                                {pkt.tcp_srcport !== null && pkt.tcp_srcport !== undefined
                                  ? `:${pkt.tcp_srcport}`
                                  : pkt.udp_srcport !== null && pkt.udp_srcport !== undefined
                                    ? `:${pkt.udp_srcport}`
                                    : ""}
                              </td>
                              <td className="py-1.5 pr-2 whitespace-nowrap">
                                {pkt.ip_dst || "—"}
                                {pkt.tcp_dstport !== null && pkt.tcp_dstport !== undefined
                                  ? `:${pkt.tcp_dstport}`
                                  : pkt.udp_dstport !== null && pkt.udp_dstport !== undefined
                                    ? `:${pkt.udp_dstport}`
                                    : ""}
                              </td>
                              <td className="py-1.5 pr-2 text-right">{pkt.frame_len}</td>
                              <td className="py-1.5 pr-2 text-right">{pkt.ip_len ?? "—"}</td>
                              <td className="py-1.5 pr-2 text-right">{pkt.tcp_len ?? "—"}</td>
                              <td className="py-1.5 pr-2 text-emerald-300">
                                {tlsLens.length > 0 ? tlsLens.join(",") : "—"}
                              </td>
                              <td
                                className="py-1.5 text-onyx-muted truncate max-w-md"
                                title={pkt.info ?? ""}
                              >
                                {pkt.info ?? ""}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>

                  {packetsData && packetsData.total > PACKET_PAGE_SIZE && (
                    <div className="flex items-center justify-between pt-3 text-xs text-onyx-muted">
                      <span>
                        Rows {packetOffset + 1}–
                        {Math.min(packetOffset + PACKET_PAGE_SIZE, packetsData.total)} of{" "}
                        {packetsData.total}
                      </span>
                      <div className="space-x-2">
                        <button
                          type="button"
                          disabled={packetOffset <= 0 || busyAction !== null}
                          onClick={() =>
                            void handlePagePackets(Math.max(0, packetOffset - PACKET_PAGE_SIZE))
                          }
                          className="rounded border border-onyx-border px-2.5 py-1 text-onyx-text disabled:opacity-40"
                        >
                          Previous
                        </button>
                        <button
                          type="button"
                          disabled={
                            packetOffset + PACKET_PAGE_SIZE >= packetsData.total ||
                            busyAction !== null
                          }
                          onClick={() => void handlePagePackets(packetOffset + PACKET_PAGE_SIZE)}
                          className="rounded border border-onyx-border px-2.5 py-1 text-onyx-text disabled:opacity-40"
                        >
                          Next
                        </button>
                      </div>
                    </div>
                  )}
                </Panel>
              )}

              {/* TAB 5: Synchronized Timeline Overlay */}
              {activeTab === "timeline" && timelineData && (
                <Panel
                  title="Synchronized Capture Volume & Tor/Emulation Event Timeline"
                  subtitle={timelineData.sync_note ?? ""}
                  actions={
                    <StatusBadge
                      variant={timelineData.host_clock_synchronized ? "ok" : "defined"}
                      label={
                        timelineData.host_clock_synchronized
                          ? "HOST CLOCK SYNCED"
                          : "STANDALONE IMPORT"
                      }
                    />
                  }
                >
                  <div className="space-y-4">
                    <div className="h-64 w-full">
                      {timelineChartRows.length === 0 ? (
                        <div className="h-full flex items-center justify-center text-xs text-onyx-muted">
                          No packet volume bins available for this capture.
                        </div>
                      ) : (
                        <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                          <AreaChart
                            data={timelineChartRows}
                            margin={{ top: 12, right: 16, bottom: 8, left: 0 }}
                          >
                            <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                            <XAxis dataKey="label" tick={{ fill: "#94a3b8", fontSize: 10 }} />
                            <YAxis
                              tick={{ fill: "#94a3b8", fontSize: 10 }}
                              width={56}
                              unit=" kbps"
                            />
                            <Tooltip
                              contentStyle={{
                                backgroundColor: "#0f172a",
                                border: "1px solid #1e293b",
                                fontSize: "11px",
                              }}
                            />
                            <Area
                              type="monotone"
                              dataKey="kbps"
                              name="Throughput (kbit/s)"
                              stroke="#22d3ee"
                              fill="#22d3ee"
                              fillOpacity={0.2}
                            />
                            {timelineEventMarkers.map((m, idx) => (
                              <ReferenceLine
                                key={`${m.label}-${m.tag}-${idx}`}
                                x={m.label}
                                stroke={m.color}
                                strokeDasharray="4 4"
                                label={{
                                  value: m.tag,
                                  position: "insideTopRight",
                                  fill: m.color,
                                  fontSize: 9,
                                }}
                              />
                            ))}
                          </AreaChart>
                        </ResponsiveContainer>
                      )}
                    </div>

                    <div>
                      <h4 className="text-xs font-semibold text-onyx-text mb-2">
                        Aligned Tor, Emulation & Capture Events ({overlayEvents.length})
                      </h4>
                      {overlayEvents.length === 0 ? (
                        <p className="text-xs text-onyx-muted">
                          No aligned Tor or emulation events recorded during this capture window.
                        </p>
                      ) : (
                        <div className="overflow-x-auto max-h-56 overflow-y-auto">
                          <table className="w-full text-left text-[11px] font-mono border-collapse">
                            <thead>
                              <tr className="border-b border-onyx-border text-onyx-muted font-sans uppercase">
                                <th className="py-1.5 pr-3">Seq</th>
                                <th className="py-1.5 pr-3">Time</th>
                                <th className="py-1.5 pr-3">Category</th>
                                <th className="py-1.5 pr-3">Event Type</th>
                                <th className="py-1.5">Mode</th>
                              </tr>
                            </thead>
                            <tbody>
                              {overlayEvents.map((ev) => (
                                <tr key={ev.event_id} className="border-b border-onyx-border/40">
                                  <td className="py-1 pr-3 text-onyx-muted">#{ev.seq}</td>
                                  <td className="py-1 pr-3">{formatClock(ev.timestamp)}</td>
                                  <td className="py-1 pr-3 text-onyx-cyan">{ev.category}</td>
                                  <td className="py-1 pr-3 text-onyx-text">{ev.event_type}</td>
                                  <td className="py-1">{ev.mode}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  </div>
                </Panel>
              )}
            </>
          ) : (
            <Panel
              title={`Capture ${selectedCapture.id}`}
              subtitle={`Status: ${selectedCapture.status}`}
            >
              <p className="text-xs text-onyx-muted">
                {selectedCapture.error ?? "Analysis summary unavailable."}
              </p>
            </Panel>
          )}
        </div>
      )}
    </div>
  );
}
