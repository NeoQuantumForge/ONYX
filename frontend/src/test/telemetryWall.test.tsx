import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TelemetryWallPage } from "../pages/TelemetryWallPage";
import { onyxApi } from "../services/api";
import { useEventStore } from "../stores/eventStore";
import { useGeoStore } from "../stores/geoStore";
import { onLabMutation, useTelemetryWallStore } from "../stores/telemetryWallStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type {
  FailureImpactReportResponse,
  GeoStateResponse,
  LabdStatusResponse,
  MeasurementsListResponse,
  TunnelLabStateResponse,
} from "../types/api";

const BASE_IMPACT: FailureImpactReportResponse = {
  topology_id: "top_tw_1",
  topology_name: "Global SOC Lab",
  summary: {
    total_links: 8,
    degraded_links: 1,
    rerouted_links: 0,
    severed_links: 0,
    affected_countries: 4,
    affected_circuits: 0,
    avg_baseline_rtt_ms: 34.0,
    avg_current_rtt_ms: 38.5,
    latency_delta_ms: 4.5,
    avg_loss_pct: 0.2,
    bandwidth_capacity_pct: 100.0,
    availability_score_pct: 98.5,
  },
  cables: [
    {
      cable_id: "marea",
      name: "MAREA",
      corridor: "US-ES",
      status: "operational",
      capacity_tbps: 200,
      length_km: 6600,
      bound_links: 2,
      rerouted_links: 0,
      severed_links: 0,
      avg_latency_delta_ms: 0,
      affected_countries: ["US", "DE"],
      affected_circuits: 0,
    },
  ],
  satellites: [
    {
      satellite_id: "leo-01",
      name: "Starlink-ATL",
      shell: "LEO",
      status: "operational",
      altitude_km: 550,
      base_rtt_ms: 32,
      bound_links: 0,
      failover_links: 0,
      affected_countries: ["US", "GB"],
    },
  ],
  links: [
    {
      link_id: "lnk_tw_1",
      a: "n_c1",
      b: "n_g1",
      a_name: "client-us-01",
      b_name: "guard-de-01",
      country_a: "US",
      country_b: "DE",
      configured_medium: "submarine_cable",
      active_medium: "submarine_cable",
      cable_name: "MAREA",
      satellite_name: null,
      baseline_rtt_ms: 34.0,
      current_rtt_ms: 38.5,
      rtt_delta_ms: 4.5,
      loss_pct: 0.2,
      bandwidth_mbps: 1000,
      failover_active: false,
      severed: false,
      degraded: false,
      failover_reason: null,
    },
  ],
  nodes: [],
  countries: [
    {
      country_code: "US",
      country_name: "United States",
      region: "NA",
      node_count: 2,
      link_count: 3,
      degraded_links: 0,
      rerouted_links: 0,
      severed_links: 0,
      avg_baseline_rtt_ms: 34,
      avg_rtt_ms: 38.5,
      avg_loss_pct: 0.2,
      censorship_mode: "off",
      bypass_method: "none",
      availability_pct: 100,
    },
  ],
  as_of_seq: 100,
};

const BASE_TUNNELS: TunnelLabStateResponse = {
  sessions: [
    {
      transport: "none",
      name: "Plain Tor Bridge",
      status: "running",
      execution_mode: "real",
      binary_installed: true,
      binary_name: "tor",
      role: "bridge",
      target_node_id: null,
      target_node_name: null,
      country_code: "DE",
      iat_mode: 0,
      padding_mode: "default",
      front_domain: "",
      secret_path: "",
      stun_server: "",
      extra_delay_ms: 0,
      bandwidth_kbit: 10000,
      last_rtt_ms: 38.0,
      last_ttfb_ms: 310.0,
      last_goodput_mbps: 3.2,
      last_loss_pct: 0.1,
      last_jitter_ms: 1.4,
      last_circ_build_ms: 620.0,
      dpi_detectability_pct: 82.0,
      wf_accuracy_pct: 74.0,
      correlation_r: 0.78,
      iat_resilience_pct: 20.0,
      active_countermeasure: "none",
      probes_run: 2,
      updated_at: "2026-12-20T01:00:00Z",
    },
    {
      transport: "obfs4",
      name: "obfs4",
      status: "running",
      execution_mode: "real",
      binary_installed: true,
      binary_name: "obfs4proxy",
      role: "bridge",
      target_node_id: null,
      target_node_name: null,
      country_code: "DE",
      iat_mode: 1,
      padding_mode: "default",
      front_domain: "",
      secret_path: "",
      stun_server: "",
      extra_delay_ms: 0,
      bandwidth_kbit: 10000,
      last_rtt_ms: 46.0,
      last_ttfb_ms: 380.0,
      last_goodput_mbps: 2.5,
      last_loss_pct: 0.1,
      last_jitter_ms: 2.1,
      last_circ_build_ms: 710.0,
      dpi_detectability_pct: 12.0,
      wf_accuracy_pct: 49.0,
      correlation_r: 0.51,
      iat_resilience_pct: 76.0,
      active_countermeasure: "none",
      probes_run: 1,
      updated_at: "2026-12-20T01:00:00Z",
    },
    {
      transport: "webtunnel",
      name: "WebTunnel",
      status: "stopped",
      execution_mode: "simulated",
      binary_installed: false,
      binary_name: null,
      role: "bridge",
      target_node_id: null,
      target_node_name: null,
      country_code: "US",
      iat_mode: 0,
      padding_mode: "default",
      front_domain: "cdn.onyx.lab",
      secret_path: "/wt",
      stun_server: "",
      extra_delay_ms: 0,
      bandwidth_kbit: 10000,
      last_rtt_ms: 52.0,
      last_ttfb_ms: 410.0,
      last_goodput_mbps: 2.1,
      last_loss_pct: 0.2,
      last_jitter_ms: 2.4,
      last_circ_build_ms: 760.0,
      dpi_detectability_pct: 8.5,
      wf_accuracy_pct: 44.0,
      correlation_r: 0.45,
      iat_resilience_pct: 80.0,
      active_countermeasure: "none",
      probes_run: 0,
      updated_at: "2026-12-20T01:00:00Z",
    },
    {
      transport: "snowflake",
      name: "Snowflake",
      status: "stopped",
      execution_mode: "simulated",
      binary_installed: false,
      binary_name: null,
      role: "proxy",
      target_node_id: null,
      target_node_name: null,
      country_code: "GB",
      iat_mode: 0,
      padding_mode: "default",
      front_domain: "",
      secret_path: "",
      stun_server: "stun.onyx.lab",
      extra_delay_ms: 0,
      bandwidth_kbit: 5000,
      last_rtt_ms: 74.0,
      last_ttfb_ms: 520.0,
      last_goodput_mbps: 1.4,
      last_loss_pct: 0.6,
      last_jitter_ms: 5.2,
      last_circ_build_ms: 940.0,
      dpi_detectability_pct: 15.0,
      wf_accuracy_pct: 52.0,
      correlation_r: 0.55,
      iat_resilience_pct: 68.0,
      active_countermeasure: "none",
      probes_run: 0,
      updated_at: "2026-12-20T01:00:00Z",
    },
  ],
  comparison_matrix: [],
  attack_catalogue: [],
  active_attacks: [],
  recent_attacks: [],
  timeline: [],
  wire_diagnostics: [],
  as_of_seq: 100,
};

describe("Telemetry Wall (#telemetry-wall) & onLabMutation diff pipeline", () => {
  beforeEach(() => {
    useUiStore.getState().reset();
    useEventStore.getState().reset();
    useTopologyStore.setState({ activeTopologyId: "top_tw_1", activeTopology: null, nodes: {}, links: {} });
    useTorStore.setState({ activeDeployment: null, activeDeploymentId: null, circuits: [], streams: [] });
    useTelemetryWallStore.getState().reset();

    vi.spyOn(onyxApi, "getGeoState").mockResolvedValue({
      topology_id: "top_tw_1",
      deployment_id: null,
      namespaced_active: false,
      countries: [],
      cables: [],
      satellites: [],
      satellite_shells: {},
      censorship: {},
      nodes: {},
      link_physics: {},
      jurisdiction_risks: [],
      conflux: { enabled: false },
      active_commands: [],
      recent_failovers: [],
      as_of_seq: 100,
    } as unknown as GeoStateResponse);
    vi.spyOn(onyxApi, "getFailureImpact").mockResolvedValue(BASE_IMPACT);
    vi.spyOn(onyxApi, "listDeployments").mockResolvedValue({
      deployments: [],
      active_deployment_id: null,
      count: 0,
      as_of_seq: 100,
    });
    vi.spyOn(onyxApi, "listTorCircuits").mockResolvedValue({
      deployment_id: null,
      circuits: [],
      count: 0,
      as_of_seq: 100,
    });
    vi.spyOn(onyxApi, "listTorStreams").mockResolvedValue({
      deployment_id: null,
      streams: [],
      count: 0,
      as_of_seq: 100,
    });
    vi.spyOn(onyxApi, "getTunnelLabState").mockResolvedValue(BASE_TUNNELS);
    vi.spyOn(onyxApi, "getLabdStatus").mockResolvedValue({
      reachable: false,
      socket: "/run/onyx-lab/labd.sock",
      health: null,
      inventory: { namespaces: [], processes: [] },
      error: null,
      as_of_seq: 100,
    } as LabdStatusResponse);
    vi.spyOn(onyxApi, "listMeasurements").mockResolvedValue({
      deployment_id: null,
      measurements: [
        {
          id: "m1",
          deployment_id: null,
          metric: "rtt_ms",
          value: 38.5,
          unit: "ms",
          ts: "2026-12-20T01:00:00Z",
          mono_ns: 1000,
          subject: {},
          mode: "real",
          conditions_emulated: false,
          source: "probe:baseline_suite",
          method: "socket_telemetry",
        },
      ],
      count: 1,
      emulation_markers: [],
      circuit_build_times: [],
      as_of_seq: 100,
    } as MeasurementsListResponse);
  });

  afterEach(() => {
    useTelemetryWallStore.getState().reset();
    vi.restoreAllMocks();
  });

  it("renders all 6 Telemetry Wall sections, toggles Split with Globe, freezes baseline, and populates changed_fields[] on mutation", async () => {
    render(<TelemetryWallPage />);

    await waitFor(() => {
      expect(screen.getByTestId("telemetry-wall-header")).toBeInTheDocument();
      expect(screen.getByTestId("telemetry-wall-kpi-strip")).toBeInTheDocument();
      expect(screen.getByTestId("telemetry-wall-breakdown-row")).toBeInTheDocument();
      expect(screen.getByTestId("telemetry-wall-topn-tables")).toBeInTheDocument();
      expect(screen.getByTestId("telemetry-wall-timeseries-chart")).toBeInTheDocument();
      expect(screen.getByTestId("telemetry-wall-protocol-row")).toBeInTheDocument();
      expect(screen.getByText("NO_DEPLOY")).toBeInTheDocument();
      expect(screen.getByTestId("tw-protocol-obfs4")).toHaveTextContent("LIVE BINARY");
      expect(screen.getByTestId("tw-protocol-webtunnel")).toHaveTextContent("LAB SIMULATION");
    });

    // Split with Globe toggle
    fireEvent.click(screen.getByTestId("telemetry-wall-split-globe-btn"));
    expect(useUiStore.getState().globeSplitView).toBe(true);

    // Freeze baseline
    fireEvent.click(screen.getByTestId("telemetry-wall-freeze-baseline-btn"));
    const frozenId = useTelemetryWallStore.getState().baselineSnapshot?.snapshotId;
    expect(frozenId).toMatch(/^base_/);

    // Simulate cable sever impact on next poll and invoke onLabMutation
    vi.spyOn(onyxApi, "getFailureImpact").mockResolvedValue({
      ...BASE_IMPACT,
      summary: {
        ...BASE_IMPACT.summary,
        severed_links: 2,
        rerouted_links: 1,
        avg_current_rtt_ms: 112.0,
        latency_delta_ms: 78.0,
        availability_score_pct: 74.0,
      },
      as_of_seq: 105,
    });
    useGeoStore.setState({ lastSeq: 105 });

    onLabMutation({ source: "geo_control", action: "toggle_cable", target: "marea", topologyId: "top_tw_1" });

    await waitFor(
      () => {
        const diffs = useTelemetryWallStore.getState().changedFields;
        expect(diffs.length).toBeGreaterThanOrEqual(2);
        expect(screen.getByTestId("diff-chip-kpi.availability")).toBeInTheDocument();
        expect(screen.getByTestId("diff-chip-kpi.rtt_shift")).toBeInTheDocument();
      },
      { timeout: 2500 }
    );
  });
});
