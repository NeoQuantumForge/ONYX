import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { PacketIntelligencePage } from "../pages/PacketIntelligencePage";
import { onyxApi } from "../services/api";
import { useEventStore } from "../stores/eventStore";
import { useSystemStore } from "../stores/systemStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";

vi.mock("../services/api", () => ({
  onyxApi: {
    listCaptures: vi.fn(),
    getCapture: vi.fn(),
    getCaptureSummary: vi.fn(),
    getCaptureFlows: vi.fn(),
    getCapturePackets: vi.fn(),
    getCaptureTimeline: vi.fn(),
    getCaptureDownloadUrl: vi.fn(
      (id: string, fmt: string) => `/api/v1/captures/${id}/download?format=${fmt}`
    ),
    validateCaptureBpf: vi.fn(),
    startCapture: vi.fn(),
    stopCapture: vi.fn(),
    deleteCapture: vi.fn(),
    importCapture: vi.fn(),
  },
}));

const mockedApi = vi.mocked(onyxApi);

const SAMPLE_CAPTURE = {
  id: "cap_test01",
  deployment_id: "dep_ns01",
  run_id: null,
  phase: null,
  node_id: "node_client",
  node_name: "client-01",
  node_ip: "10.66.16.10",
  netns: "onyx-ns01-n00",
  interface: "eth0",
  vantage: "client_uplink",
  source: "live" as const,
  mode: "real" as const,
  bpf_filter: "",
  snaplen: 65535,
  max_bytes: 134217728,
  max_seconds: 300,
  rotate_bytes: null,
  ring_files: 5,
  format: "pcapng",
  size_bytes: 14200,
  packets: 18,
  wire_bytes: 12480,
  sha256: "a".repeat(64),
  ring_paths: [],
  parquet_cached: true,
  wall_start: "2026-12-10T02:00:00Z",
  wall_end: "2026-12-10T02:00:02Z",
  mono_start: 1000,
  mono_end: 3000,
  status: "completed",
  conditions_emulated: false,
  offloads_disabled: true,
  original_filename: null,
  error: null,
  created_at: "2026-12-10T02:00:00Z",
  updated_at: "2026-12-10T02:00:03Z",
};

const SAMPLE_SUMMARY = {
  capture_id: "cap_test01",
  source: "live" as const,
  vantage: "client_uplink",
  format: "pcapng",
  status: "completed",
  mode: "real" as const,
  conditions_emulated: false,
  offloads_disabled: true,
  sha256: "a".repeat(64),
  packet_count: 18,
  wire_bytes: 12480,
  first_epoch: 1765000000.0,
  last_epoch: 1765000002.0,
  duration_s: 2.0,
  parquet_path: "/data/derived/captures/cap_test01.parquet",
  parquet_rows: 18,
  pcapng_comments: ['{"onyx_capture_id":"cap_test01","vantage":"client_uplink"}'],
  input_hashes: [],
  protocol_hierarchy: [
    { protocol: "eth", depth: 0, frames: 18, bytes: 12480, pct_frames: 100, pct_bytes: 100 },
    { protocol: "ip", depth: 1, frames: 18, bytes: 12480, pct_frames: 100, pct_bytes: 100 },
    { protocol: "tcp", depth: 2, frames: 18, bytes: 12480, pct_frames: 100, pct_bytes: 100 },
    { protocol: "tls", depth: 3, frames: 10, bytes: 11200, pct_frames: 55.6, pct_bytes: 89.7 },
  ],
  tcp_conversations: [],
  flows: [],
  tor_channels: [],
  size_histograms: {
    "frame.len": {
      layer: "frame.len",
      count: 18,
      min: 66,
      max: 1136,
      mean: 693.3,
      median: 1136,
      p95: 1136,
      total_bytes: 12480,
      bins: [{ range_label: "1025-1518 B", min_bytes: 1025, max_bytes: 1518, count: 10 }],
      layer_note: "Ethernet frame length",
    },
    "ip.len": {
      layer: "ip.len",
      count: 18,
      min: 52,
      max: 1122,
      mean: 679.3,
      median: 1122,
      p95: 1122,
      total_bytes: 12228,
      bins: [{ range_label: "1025-1518 B", min_bytes: 1025, max_bytes: 1518, count: 10 }],
      layer_note: "IP packet length",
    },
    "tcp.len": {
      layer: "tcp.len",
      count: 18,
      min: 0,
      max: 1082,
      mean: 601.1,
      median: 1082,
      p95: 1082,
      total_bytes: 10820,
      bins: [{ range_label: "1025-1518 B", min_bytes: 1025, max_bytes: 1518, count: 10 }],
      layer_note: "TCP segment payload",
    },
    "tls.record.length": {
      layer: "tls.record.length",
      count: 20,
      min: 536,
      max: 536,
      mean: 536,
      median: 536,
      p95: 536,
      total_bytes: 10720,
      bins: [{ range_label: "513-600 B", min_bytes: 513, max_bytes: 600, count: 20 }],
      layer_note: "TLS record payload",
    },
  },
  tcp_stats: {
    retransmissions: 1,
    duplicate_acks: 0,
    zero_windows: 0,
    ack_rtt_ms: { count: 8, min: 0.4, median: 1.2, mean: 1.5, p95: 3.1, max: 3.4 },
  },
  volume_bin_width_s: 0.5,
  volume_bins: [
    {
      bin_index: 0,
      start_epoch: 1765000000,
      end_epoch: 1765000000.5,
      timestamp: "2026-12-10T02:00:00Z",
      total_bytes: 12480,
      ingress_bytes: 6240,
      egress_bytes: 6240,
      packets: 18,
      bps: 199680,
    },
  ],
  timing: {
    duration_s: 2.0,
    iat_ms: { count: 17, min: 0.2, median: 1.8, mean: 117.6, p95: 240, max: 250 },
    burst_gap_ms: 50,
    burst_count: 2,
    mean_burst_packets: 9,
    mean_burst_bytes: 6240,
    mean_burst_duration_ms: 42,
    max_burst_bytes: 8000,
    bursts: [
      { start_epoch: 1765000000, end_epoch: 1765000000.05, duration_ms: 50, packets: 12, bytes: 8000 },
    ],
  },
  cell_count_estimate: {
    mode: "inferred" as const,
    cell_size_bytes: 514,
    tls_app_data_bytes: 10720,
    tls_app_data_records: 20,
    tls_handshake_records: 2,
    estimated_cells: 20.86,
    estimated_cells_floor: 20,
    error_discussion: "Inferred heuristic over TLS 1.3 encrypted records.",
  },
  counter_comparison: {
    captured_wire_bytes: 12480,
    captured_packets: 18,
    iface_rx_bytes_delta: 6240,
    iface_tx_bytes_delta: 6240,
    iface_total_bytes_delta: 12480,
    iface_total_packets_delta: 18,
    abs_diff_bytes: 0,
    pct_diff: 0,
    within_2pct: true,
    bpf_filtered: false,
    note: "Unfiltered capture wire bytes matched.",
  },
  observability_note: "Packets != segments != records != cells.",
  as_of_seq: 42,
};

describe("ONYX Phase 8 Packet Intelligence UI", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useEventStore.setState({ events: [], lastSeq: 0 });
    useUiStore.setState({ authModalOpen: false });
    useSystemStore.setState({
      auth: {
        authenticated: true,
        actor: "operator",
        csrf_token: "csrf-tok",
        token_file_hint: "/run/onyx/api-token",
      },
      capabilities: {
        deployment: "docker",
        runtime_dir: "/run/onyx",
        runtime_fstype: "ext4",
        runtime_posix_ok: true,
        data_dir: "/data",
        data_fstype: "ext4",
        labd_reachable: true,
        labd_socket: "/run/onyx-lab/labd.sock",
        unprivileged_userns_restricted: true,
        kernel_modules_present: {},
        tools: {
          tshark: { name: "tshark", binary: "tshark", found: true, path: "/usr/bin/tshark", version: "4.6" },
          editcap: { name: "editcap", binary: "editcap", found: true, path: "/usr/bin/editcap", version: "4.6" },
        },
        features: {
          live_capture: {
            capability: "live_capture",
            available: true,
            mode_scope: "real",
            reason: "Ready",
          },
          offline_pcap_analysis: {
            capability: "offline_pcap_analysis",
            available: true,
            mode_scope: "inferred",
            reason: "Ready",
          },
        },
        as_of_seq: 1,
      },
    });
    useTorStore.setState({
      activeDeployment: {
        id: "dep_ns01",
        topology_id: "top_1",
        topology_name: "lab-min-ns",
        revision: 1,
        tor_backend: "namespaced",
        isolation_level: "namespaced",
        status: "running",
        lab_cidr: "10.66.16.0/24",
        consensus_ready: true,
        bootstrap_progress_pct: 100,
        started_at: "2026-12-10T01:55:00Z",
        stopped_at: null,
        error: null,
        active_circuit_count: 5,
        total_circuit_count: 10,
        warnings_count: 0,
        nodes: [
          {
            deployment_id: "dep_ns01",
            node_id: "node_client",
            node_name: "client-01",
            kind: "tor_client",
            execution: "tor_process",
            status: "running",
            alive: true,
            control_connected: true,
            intro_role: false,
            rend_role: false,
            bytes_read: 0,
            bytes_written: 0,
            netns: "onyx-ns01-n00",
            addresses: ["10.66.16.10"],
            pid: 1234,
            or_port: null,
            dir_port: null,
            socks_port: 9050,
            pt_port: null,
            tor_fingerprint: null,
            tor_flags: [],
            bootstrap_pct: 100,
            onion_address: null,
            bridge_line_redacted: null,
            simulated_compromise: false,
          },
        ],
        recent_warnings: [],
        as_of_seq: 10,
      },
    });

    mockedApi.listCaptures.mockResolvedValue({
      captures: [SAMPLE_CAPTURE],
      count: 1,
      total_stored_bytes: 14200,
      quota_cap_bytes: 2147483648,
      as_of_seq: 42,
    });
    mockedApi.getCapture.mockResolvedValue(SAMPLE_CAPTURE);
    mockedApi.getCaptureSummary.mockResolvedValue(SAMPLE_SUMMARY);
    mockedApi.getCaptureFlows.mockResolvedValue({
      capture_id: "cap_test01",
      flows: [
        {
          flow_id: "flow_0001",
          protocol: "TCP",
          src_ip: "10.66.16.10",
          src_port: 44001,
          dst_ip: "10.66.16.11",
          dst_port: 7001,
          direction: "egress",
          packets: 10,
          bytes: 8200,
          tcp_payload_bytes: 7500,
          tls_record_count: 12,
          tls_app_data_bytes: 6432,
          retransmissions: 1,
          start_epoch: 1765000000,
          end_epoch: 1765000002,
          duration_s: 2,
          ws_protocols: ["TLSv1.3"],
          tor_channel: {
            node_id: "node_guard",
            node_name: "guard-01",
            node_kind: "guard_relay",
            port: 7001,
            port_role: "ORPort",
            label: "Tor OR channel (guard-01, guard_relay, ORPort 7001)",
            mode: "real",
          },
        },
      ],
      tcp_conversations: [],
      tor_channels: [
        {
          node_id: "node_guard",
          node_name: "guard-01",
          node_kind: "guard_relay",
          port: 7001,
          port_role: "ORPort",
          label: "Tor OR channel (guard-01, guard_relay, ORPort 7001)",
          mode: "real",
          packets: 18,
          bytes: 12480,
          tls_record_count: 20,
          tls_app_data_bytes: 10720,
        },
      ],
      flow_count: 1,
      channel_count: 1,
      as_of_seq: 42,
    });
    mockedApi.getCapturePackets.mockResolvedValue({
      capture_id: "cap_test01",
      offset: 0,
      limit: 50,
      total: 18,
      filtered: false,
      display_filter: "",
      source: "parquet_cache",
      packets: [
        {
          frame_number: 1,
          time_epoch: 1765000000.0,
          frame_len: 1136,
          cap_len: 1136,
          frame_protocols: "eth:ethertype:ip:tcp:tls",
          ip_src: "10.66.16.10",
          ip_dst: "10.66.16.11",
          ip_proto: "6",
          ip_len: 1122,
          tcp_srcport: 44001,
          tcp_dstport: 7001,
          udp_srcport: null,
          udp_dstport: null,
          tcp_len: 1082,
          tcp_flags: "···AP···",
          tcp_retransmission: false,
          tcp_duplicate_ack: false,
          tcp_zero_window: false,
          tcp_ack_rtt_ms: 1.2,
          tls_record_lengths: [536, 536],
          tls_record_types: [23, 23],
          tls_record_count: 2,
          tls_app_data_bytes: 1072,
          protocol: "TLSv1.3",
          info: "Application Data, Application Data",
        },
      ],
      as_of_seq: 42,
    });
    mockedApi.getCaptureTimeline.mockResolvedValue({
      capture_id: "cap_test01",
      deployment_id: "dep_ns01",
      vantage: "client_uplink",
      bin_width_s: 0.5,
      wall_start: "2026-12-10T02:00:00Z",
      wall_end: "2026-12-10T02:00:02Z",
      mono_start: 1000,
      mono_end: 3000,
      host_clock_synchronized: true,
      sync_note: "Host clock synchronized.",
      volume_bins: SAMPLE_SUMMARY.volume_bins,
      overlay_events: [
        {
          seq: 41,
          event_id: "evt_41",
          event_type: "tor.circuit_built",
          category: "tor",
          severity: "info",
          mode: "real",
          timestamp: "2026-12-10T02:00:00Z",
          mono_ns: 1500,
          subject: {},
          payload: {},
        },
      ],
      as_of_seq: 42,
    });
  });

  it("renders 4 separated size histograms, counter agreement, inferred cell estimate, and Tor channels", async () => {
    render(<PacketIntelligencePage />);

    await waitFor(() => {
      expect(screen.getByText("Ethernet Frame Length (frame.len)")).toBeInTheDocument();
    });
    expect(screen.getByText("IP Packet Length (ip.len)")).toBeInTheDocument();
    expect(screen.getByText("TCP Segment Payload (tcp.len)")).toBeInTheDocument();
    expect(screen.getByText("TLS Record Length (tls.record.length)")).toBeInTheDocument();
    expect(screen.getByText(/PASS \(<= 2% vs kernel\)/)).toBeInTheDocument();
    expect(screen.getByText(/20\.9/)).toBeInTheDocument();

    // Switch to Flows & Tor Channels tab
    fireEvent.click(screen.getByRole("button", { name: /Flows & Tor Channels/ }));
    await waitFor(() => {
      expect(
        screen.getAllByText(/Tor OR channel \(guard-01, guard_relay, ORPort 7001\)/).length
      ).toBeGreaterThanOrEqual(1);
    });

    // Switch to Packet Table and submit a TShark -Y display filter
    fireEvent.click(screen.getByRole("button", { name: /Packet Table/ }));
    await waitFor(() => {
      expect(screen.getByText("536,536")).toBeInTheDocument();
    });
    const filterInput = screen.getByLabelText("TShark display filter");
    fireEvent.change(filterInput, { target: { value: "tls" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply -Y" }));
    await waitFor(() => {
      expect(mockedApi.getCapturePackets).toHaveBeenCalledWith("cap_test01", {
        offset: 0,
        limit: 50,
        filter: "tls",
      });
    });

    // Switch to Timeline Overlay tab
    fireEvent.click(screen.getByRole("button", { name: "Timeline Overlay" }));
    await waitFor(() => {
      expect(screen.getByText("tor.circuit_built")).toBeInTheDocument();
    });
  });

  it("validates BPF filter and starts live capture via onyx-labd API", async () => {
    mockedApi.validateCaptureBpf.mockResolvedValue({
      valid: true,
      bpf_filter: "tcp and port 7001",
      instructions: 9,
    });
    mockedApi.startCapture.mockResolvedValue({ ...SAMPLE_CAPTURE, id: "cap_live02", status: "capturing" });

    render(<PacketIntelligencePage />);
    await waitFor(() => {
      expect(screen.getByLabelText("BPF capture filter")).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText("BPF capture filter"), {
      target: { value: "tcp and port 7001" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Validate BPF" }));
    await waitFor(() => {
      expect(screen.getByText(/Valid BPF \(9 instruction\(s\)\)/)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Start Live Capture" }));
    await waitFor(() => {
      expect(mockedApi.startCapture).toHaveBeenCalledWith(
        expect.objectContaining({
          deployment_id: "dep_ns01",
          node_id: "node_client",
          vantage: "client_uplink",
          bpf_filter: "tcp and port 7001",
        })
      );
    });
  });
});
