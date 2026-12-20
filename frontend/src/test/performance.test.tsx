import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PerformanceLaboratoryPage } from "../pages/PerformanceLaboratoryPage";
import { onyxApi } from "../services/api";
import { useEventStore } from "../stores/eventStore";
import { useGeoStore } from "../stores/geoStore";
import { useMetricsStore } from "../stores/metricsStore";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type {
  CapabilityReport,
  DeploymentDetailResponse,
  EmulationStateResponse,
  InterfaceCountersResponse,
  LabdStatusResponse,
  MeasurementsListResponse,
  TopologyModel,
  TrafficGeneratorListResponse,
} from "../types/api";

const NAMESPACED_CAPS: CapabilityReport = {
  deployment: "docker",
  runtime_dir: "/run/onyx",
  runtime_fstype: "ext4",
  runtime_posix_ok: true,
  data_dir: "/data",
  data_fstype: "ext4",
  labd_reachable: true,
  labd_socket: "/run/onyx-lab/labd.sock",
  unprivileged_userns_restricted: true,
  kernel_modules_present: { sch_netem: true, sch_tbf: true, sch_htb: true, nf_tables: true },
  tools: {
    tor: { name: "tor", binary: "tor", found: true, path: "/usr/bin/tor", version: "0.4.9.15" },
  },
  features: {
    namespaced_tor: {
      capability: "namespaced_tor",
      available: true,
      mode_scope: "real",
      reason: "Tor binary and privileged onyx-labd socket are active.",
      remedy: null,
    },
    traffic_emulation: {
      capability: "traffic_emulation",
      available: true,
      mode_scope: "real",
      reason: "onyx-labd, iproute2 (ip/tc), and nftables are ready.",
      remedy: null,
    },
  },
  as_of_seq: 10,
};

const NAMESPACED_TOPO: TopologyModel = {
  id: "top_ns_1",
  name: "lab-min (namespaced)",
  description: "Namespaced test lab",
  version: 1,
  tor_backend: "namespaced",
  lab_cidr: "10.66.16.0/24",
  nodes: [
    {
      id: "n_c1",
      name: "client-01",
      kind: "tor_client",
      execution: "tor_process",
      config: {},
      layout: { architect: [0, 0], globe: { lat: 40.7, lon: -74.0, basis: "illustrative" } },
      tags: [],
      adversary_profile_id: null,
    },
    {
      id: "n_srv1",
      name: "server-01",
      kind: "server",
      execution: "lab_host",
      config: { service_type: "http", listen_port: 8080 },
      layout: { architect: [200, 0], globe: { lat: 37.7, lon: -122.4, basis: "illustrative" } },
      tags: [],
      adversary_profile_id: null,
    },
  ],
  links: [
    {
      id: "lnk_1",
      a: "n_c1",
      b: "n_srv1",
      kind: "wan",
      conditions: {
        delay_ms: 0,
        jitter_ms: 0,
        jitter_distribution: "normal",
        loss_pct: 0,
        loss_correlation_pct: 0,
        duplicate_pct: 0,
        reorder_pct: 0,
        corrupt_pct: 0,
        rate_kbit: null,
        direction: "both",
      },
    },
  ],
  created_at: "2026-12-09T18:00:00Z",
  updated_at: "2026-12-09T18:00:00Z",
};

const NAMESPACED_DEP: DeploymentDetailResponse = {
  id: "dep_ns_1",
  topology_id: "top_ns_1",
  topology_name: "lab-min (namespaced)",
  revision: 1,
  tor_backend: "namespaced",
  isolation_level: "namespaced",
  status: "running",
  lab_cidr: "10.66.16.0/24",
  consensus_ready: true,
  consensus_ready_elapsed_s: 16.4,
  bootstrap_progress_pct: 100,
  started_at: "2026-12-09T18:00:00Z",
  stopped_at: null,
  error: null,
  server_ports: { n_srv1: 8080 },
  active_circuit_count: 4,
  total_circuit_count: 6,
  warnings_count: 0,
  recent_warnings: [],
  preflight: {
    topology_id: "top_ns_1",
    tor_backend: "namespaced",
    isolation_level: "namespaced",
    passed: true,
    checked_at: "2026-12-09T18:00:00Z",
    checks: [
      {
        check_number: 7,
        name: "containment",
        status: "pass",
        mandatory: true,
        summary: "Containment verified: all 3 non-lab probes failed.",
        evidence: {},
      },
    ],
  },
  containment: { check_number: 7, name: "containment", status: "pass" },
  nodes: [
    {
      deployment_id: "dep_ns_1",
      node_id: "n_c1",
      node_name: "client-01",
      kind: "tor_client",
      execution: "tor_process",
      status: "running",
      alive: true,
      netns: "onyx-ns0001-n00",
      pid: 510,
      addresses: ["10.66.16.10/24"],
      or_port: null,
      dir_port: null,
      socks_port: 9050,
      pt_port: null,
      http_port: null,
      control_connected: true,
      tor_fingerprint: null,
      tor_flags: [],
      bootstrap_pct: 100,
      intro_role: false,
      rend_role: false,
      onion_address: null,
      bridge_line_redacted: null,
      rss_mb: null,
      cpu_percent: null,
      bytes_read: 1024,
      bytes_written: 2048,
      simulated_compromise: false,
    },
    {
      deployment_id: "dep_ns_1",
      node_id: "n_srv1",
      node_name: "server-01",
      kind: "server",
      execution: "lab_host",
      status: "running",
      alive: true,
      netns: "onyx-ns0001-n01",
      pid: 511,
      addresses: ["10.66.16.11/24"],
      or_port: null,
      dir_port: null,
      socks_port: null,
      pt_port: null,
      http_port: 8080,
      control_connected: false,
      tor_fingerprint: null,
      tor_flags: [],
      bootstrap_pct: 100,
      intro_role: false,
      rend_role: false,
      onion_address: null,
      bridge_line_redacted: null,
      rss_mb: null,
      cpu_percent: null,
      bytes_read: 0,
      bytes_written: 0,
      simulated_compromise: false,
    },
  ],
  as_of_seq: 12,
};

describe("ONYX Phase 7 Performance Laboratory UI", () => {
  beforeEach(() => {
    useMetricsStore.getState().reset();
    useSystemStore.getState().reset();
    useTopologyStore.getState().reset();
    useTorStore.getState().reset();
    useUiStore.getState().reset();

    useSystemStore.setState({
      auth: { authenticated: true, actor: "local-operator", csrf_token: "csrf", token_file_hint: "/run/onyx/api-token" },
      capabilities: NAMESPACED_CAPS,
      loadingInitial: false,
    });
    useTopologyStore.setState({ activeTopology: NAMESPACED_TOPO });
    useTorStore.setState({ activeDeployment: NAMESPACED_DEP });
    useUiStore.setState({ wsStatus: "connected" });

    vi.spyOn(useTorStore.getState(), "refreshLiveTorState").mockResolvedValue();
    vi.spyOn(onyxApi, "getLabdStatus").mockResolvedValue({
      reachable: true,
      socket: "/run/onyx-lab/labd.sock",
      info: { version: "0.2.0" },
      inventory: { namespaces: ["onyx-ns0001-core", "onyx-ns0001-n00"], processes: [{ proc_id: "p1" }] },
      error: null,
      as_of_seq: 12,
    } satisfies LabdStatusResponse);
    vi.spyOn(onyxApi, "getEmulationState").mockResolvedValue({
      deployment_id: "dep_ns_1",
      tor_backend: "namespaced",
      emulation_supported: true,
      reason: "Namespaced deployment active with onyx-labd.",
      conditions: [],
      partitions: [],
      failed_nodes: [],
      as_of_seq: 12,
    } satisfies EmulationStateResponse);
    vi.spyOn(onyxApi, "listMeasurements").mockResolvedValue({
      deployment_id: "dep_ns_1",
      measurements: [
        {
          id: "msr_1",
          deployment_id: "dep_ns_1",
          metric: "rtt_ms",
          value: 101.4,
          unit: "ms",
          ts: "2026-12-09T18:01:00Z",
          mono_ns: 1000,
          subject: { node_id: "n_c1" },
          mode: "real",
          conditions_emulated: true,
          source: "probe:tcp_rtt",
          method: "probe:tcp_rtt",
        },
        {
          id: "msr_2",
          deployment_id: "dep_ns_1",
          metric: "goodput_bps",
          value: 1_920_000,
          unit: "bps",
          ts: "2026-12-09T18:01:05Z",
          mono_ns: 2000,
          subject: { node_id: "n_c1" },
          mode: "real",
          conditions_emulated: true,
          source: "probe:http_download",
          method: "probe:http_download",
        },
      ],
      count: 2,
      emulation_markers: [
        {
          seq: 11,
          event_type: "emulation.conditions_applied",
          timestamp: "2026-12-09T18:01:00Z",
          link_id: "lnk_1",
          node_id: null,
          label: "conditions_applied",
        },
      ],
      circuit_build_times: [{ circuit_id: "c1", build_time_ms: 42.5, ts: "2026-12-09T18:01:00Z" }],
      as_of_seq: 12,
    } satisfies MeasurementsListResponse);
    vi.spyOn(onyxApi, "listTrafficGenerators").mockResolvedValue({
      generators: [],
      count: 0,
      as_of_seq: 12,
    } satisfies TrafficGeneratorListResponse);
    vi.spyOn(onyxApi, "getInterfaceCounters").mockResolvedValue({
      deployment_id: "dep_ns_1",
      supported: true,
      interfaces: [
        {
          node_id: "n_c1",
          node_name: "client-01",
          kind: "tor_client",
          netns: "onyx-ns0001-n00",
          iface: "eth0",
          address: "10.66.16.10",
          operstate: "UP",
          rx_bytes: 8192,
          rx_packets: 64,
          rx_dropped: 0,
          tx_bytes: 4096,
          tx_packets: 32,
          tx_dropped: 0,
          mode: "real",
          source: "labd.iface:counters",
        },
      ],
      as_of_seq: 12,
    } satisfies InterfaceCountersResponse);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders live backend measurements, preflight check #7, and interface counters without fabricated defaults", async () => {
    render(<PerformanceLaboratoryPage />);

    await waitFor(() => {
      expect(screen.getByText("LABD ONLINE")).toBeInTheDocument();
      expect(screen.getByText("NAMESPACED EMULATION")).toBeInTheDocument();
      expect(screen.getAllByText("101.40 ms").length).toBeGreaterThanOrEqual(1);
      expect(screen.getAllByText("1.92 Mbit/s").length).toBeGreaterThanOrEqual(1);
      expect(screen.getByText("onyx-ns0001-n00")).toBeInTheDocument();
    });
  });

  it("applies kernel tc link conditions and invokes active probe via backend REST API", async () => {
    const applySpy = vi.spyOn(onyxApi, "applyLinkConditions").mockResolvedValue({
      deployment_id: "dep_ns_1",
      link_id: "lnk_1",
      node_a: "n_c1",
      node_b: "n_srv1",
      node_a_name: "client-01",
      node_b_name: "server-01",
      scope: "link",
      conditions: { delay_ms: 100 },
      per_direction: {},
      readback: { a_to_b: { qdiscs: [{ kind: "netem" }] } },
      applied_at: "2026-12-09T18:02:00Z",
      mode: "real",
      conditions_emulated: true,
      as_of_seq: 13,
    });
    const probeSpy = vi.spyOn(onyxApi, "runTrafficProbe").mockResolvedValue({
      deployment_id: "dep_ns_1",
      source_node_id: "n_c1",
      target_node_id: "n_srv1",
      conditions_emulated: true,
      mode: "real",
      result: { ok: true, rtt_mean_ms: 102.1 },
      measurements: [{ id: "msr_3", metric: "rtt_ms", value: 102.1 }],
      as_of_seq: 14,
    });

    render(<PerformanceLaboratoryPage />);
    await waitFor(() => expect(screen.getByText("LABD ONLINE")).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("Delay (ms)"), { target: { value: "100" } });
    fireEvent.click(screen.getByRole("button", { name: /Apply Kernel Conditions/i }));
    await waitFor(() => {
      expect(applySpy).toHaveBeenCalledWith(
        "lnk_1",
        expect.objectContaining({
          conditions: expect.objectContaining({ delay_ms: 100 }),
        })
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Run Active Probe/i }));
    await waitFor(() => {
      expect(probeSpy).toHaveBeenCalledTimes(1);
    });
  });

  it("appends live probe samples, displays timestamp/delta indicators, and reacts to geo.cable_toggled seq updates", async () => {
    useEventStore.getState().reset();
    useGeoStore.setState({ lastSeq: 0 });
    const baselineSpy = vi
      .spyOn(onyxApi, "runBaselineTelemetrySuite")
      .mockResolvedValue({ deployment_id: "dep_ns_1", samples: {}, as_of_seq: 15 });

    // Seed an earlier RTT point via metricsStore so delta is computed against the newer REST point
    useMetricsStore.getState().ingestMetrics([
      {
        metric: "rtt_ms",
        subject: { node_id: "n_c1" },
        points: [["2026-12-09T18:00:50Z", 88.4]],
        unit: "ms",
        mode: "real",
      },
    ]);

    render(<PerformanceLaboratoryPage />);
    await waitFor(() => {
      expect(screen.getByTestId("perf-telemetry-sync-bar")).toBeInTheDocument();
      expect(screen.getAllByText(/last 18:01:00 UTC/i).length).toBeGreaterThanOrEqual(1);
      expect(screen.getByText(/Δ \+13\.0 ms/)).toBeInTheDocument();
    });

    // Simulate a live geo.cable_toggled event advancing seq #
    useEventStore.getState().ingestEvent({
      event_id: "evt_cable_1",
      seq: 25,
      event_type: "geo.cable_toggled",
      category: "emulation",
      mode: "real",
      severity: "warning",
      timestamp: "2026-12-09T18:01:10Z",
      mono_ns: 999999,
      topology_id: "top_ns_1",
      topology_version: 1,
      experiment_id: null,
      run_id: null,
      phase: null,
      subject: {},
      source: "geo.cables",
      payload: { cable_id: "marea", status: "severed" },
    });

    await waitFor(() => {
      expect(baselineSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByTestId("perf-telemetry-sync-bar")).toHaveTextContent("geo.cable_toggled");
    });
  });
});
