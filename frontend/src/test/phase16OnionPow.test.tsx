import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "../components/AppShell";
import { LiveCommandDock } from "../features/geo-lab";
import { AttackLaboratoryPage } from "../pages/AttackLaboratoryPage";
import { DefenceLaboratoryPage } from "../pages/DefenceLaboratoryPage";
import { onyxApi } from "../services/api";
import { useGeoStore } from "../stores/geoStore";
import { useRuntimeStore } from "../stores/runtimeStore";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useUiStore } from "../stores/uiStore";
import type { GeoStateResponse, TopologyModel } from "../types/api";

const SAMPLE_TOPOLOGY: TopologyModel = {
  id: "top_p16_01",
  name: "phase16-onion-pow-topo",
  description: "Phase 16 Onion Service Equi-X PoW test topology",
  version: 1,
  tor_backend: "namespaced",
  lab_cidr: "10.66.0.0/16",
  created_at: "2026-12-16T00:00:00Z",
  updated_at: "2026-12-16T00:00:00Z",
  nodes: [
    {
      id: "node_cli_1",
      name: "client-01",
      kind: "tor_client",
      execution: "tor_process",
      config: { country_code: "US" },
      tags: ["cc:US"],
      layout: { architect: [0, 0], globe: { lat: 39.04, lon: -77.48, basis: "declared" } },
    },
    {
      id: "node_mid_1",
      name: "middle-01",
      kind: "middle_relay",
      execution: "tor_process",
      config: { country_code: "DE" },
      tags: ["cc:DE"],
      layout: { architect: [120, 0], globe: { lat: 50.11, lon: 8.68, basis: "declared" } },
    },
    {
      id: "node_hs_1",
      name: "onion-01",
      kind: "onion_service",
      execution: "tor_process",
      config: { country_code: "CH" },
      tags: ["cc:CH"],
      layout: { architect: [240, 0], globe: { lat: 47.37, lon: 8.54, basis: "declared" } },
    },
  ],
  links: [],
};

const SAMPLE_SERIES = [
  {
    t_s: 0,
    suggested_effort: 50,
    equix_solve_ms: 26.8,
    flood_offered_rps: 540,
    flood_intro_dropped_rps: 0,
    flood_pqueue_throttled_rps: 310,
    flood_admitted_rps: 230,
    legit_offered_rps: 15,
    legit_admitted_rps: 15,
    legit_survival_pct: 100,
    legit_latency_ms: 365,
    pqueue_depth: 120,
    pqueue_utilization_pct: 4.8,
  },
  {
    t_s: 3,
    suggested_effort: 820,
    equix_solve_ms: 100.0,
    flood_offered_rps: 1200,
    flood_intro_dropped_rps: 0,
    flood_pqueue_throttled_rps: 1090,
    flood_admitted_rps: 110,
    legit_offered_rps: 15,
    legit_admitted_rps: 15,
    legit_survival_pct: 100,
    legit_latency_ms: 448,
    pqueue_depth: 45,
    pqueue_utilization_pct: 1.8,
  },
];

const BASE_GEO_STATE: GeoStateResponse = {
  topology_id: "top_p16_01",
  deployment_id: null,
  namespaced_active: false,
  countries: [
    {
      code: "US",
      iso3: "USA",
      name: "United States",
      region: "North America",
      lat: 39.04,
      lon: -77.48,
      as_number: "AS3356",
      as_org: "Lumen",
      jurisdiction_bloc: "five_eyes",
      hub_city: "Ashburn",
    },
    {
      code: "CH",
      iso3: "CHE",
      name: "Switzerland",
      region: "Europe",
      lat: 47.37,
      lon: 8.54,
      as_number: "AS3303",
      as_org: "Swisscom",
      jurisdiction_bloc: "non_aligned",
      hub_city: "Zurich",
    },
  ],
  cables: [],
  satellites: [],
  satellite_shells: {
    LEO: { shell: "LEO", total: 6, operational: 6, status: "operational" },
    MEO: { shell: "MEO", total: 4, operational: 4, status: "operational" },
    GEO: { shell: "GEO", total: 3, operational: 3, status: "operational" },
  },
  censorship: {},
  nodes: {},
  link_physics: {},
  jurisdiction_risks: [],
  conflux: { enabled: false },
  active_commands: [],
  recent_failovers: [],
  bgp_hijack: {
    active: false,
    status: "idle",
    hijack_id: "bgp-hijack-1",
    topology_id: null,
    rogue_as: "AS12389",
    rogue_org: "Rostelecom",
    rogue_country: "RU",
    rogue_country_name: "Russia",
    rogue_lat: 55.7558,
    rogue_lon: 37.6173,
    target_role: "guard",
    target_node_id: null,
    target_node_name: null,
    target_as: null,
    target_country: null,
    legitimate_prefix: "10.66.0.0/24",
    announced_prefix: "10.66.0.0/25",
    asymmetric_raptor: false,
    detour_added_rtt_ms: 0,
    affected_link_ids: [],
    diverted_path_node_ids: [],
    asymmetric_return_node_ids: [],
    correlation_risk_alert: null,
    enforced_namespaces: [],
    mode: "simulated",
    rov_verdict: null,
    rov_reason: null,
    updated_at: "",
  },
  rpki_defense: {
    enabled: false,
    rpki_rov_enabled: false,
    counter_raptor_enabled: false,
    roa_entries: [],
    guard_weights: [],
    deflected_announcements: [],
    evacuated_circuit: null,
    updated_at: "",
  },
  onion_pow: {
    flood_active: true,
    status: "pow_mitigating",
    topology_id: "top_p16_01",
    target_onion_node_id: "node_hs_1",
    target_onion_node_name: "onion-01",
    onion_address: "onyxtest1234567890.onion",
    onion_country: "CH",
    onion_lat: 47.37,
    onion_lon: 8.54,
    intro_point_node_ids: ["node_mid_1"],
    legit_client_node_ids: ["node_cli_1"],
    flood_sources: [
      { id: "flood-src-ru", country_code: "RU", country_name: "Russia", as_number: "AS12389", lat: 55.75, lon: 37.61 },
    ],
    flood_rate_rps: 1200,
    legit_client_rate_rps: 15,
    botnet_sources: 6,
    pow_enabled: true,
    pow_queue_rate: 250,
    pow_queue_burst: 2500,
    intro_dos_enabled: false,
    intro_dos_rate_per_sec: 25,
    intro_dos_burst_per_sec: 200,
    pow_supported: true,
    pow_support_reason: "Tor compiled with Equi-X PoW module (`tor --list-modules` -> pow: yes).",
    tor_verify_config_ok: true,
    tor_verify_message: "Configuration was valid",
    tor_reload_sent: false,
    torrc_directives: [
      "HiddenServicePoWDefensesEnabled 1",
      "HiddenServicePoWQueueRate 250",
      "HiddenServicePoWQueueBurst 2500",
      "HiddenServiceEnableIntroDoSDefense 0",
      "HiddenServiceEnableIntroDoSRatePerSec 25",
      "HiddenServiceEnableIntroDoSBurstPerSec 200",
    ],
    suggested_effort: 820,
    equix_solve_ms: 100.0,
    pqueue_depth: 45,
    pqueue_utilization_pct: 1.8,
    flood_throttled_pct: 90.8,
    legit_survival_pct: 100.0,
    legit_survival_latency_ms: 448.0,
    baseline_latency_ms: 310.0,
    telemetry_series: SAMPLE_SERIES,
    mode: "simulated",
    telemetry_mode: "simulated",
    updated_at: "2026-12-16T00:00:00Z",
  },
  circuit_padding: {},
  circuit_xrays: [],
  live_world: {},
  agency_tradecraft: {},
  as_of_seq: 30,
};

describe("Phase 16: Tor v3 Onion Service Equi-X PoW DoS Defense", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useUiStore.getState().reset();
    useRuntimeStore.getState().reset();
    useSystemStore.setState({
      auth: {
        authenticated: true,
        actor: "operator",
        token_file_hint: "/tmp/t",
        csrf_token: "csrf",
      },
    });
    const nodes = SAMPLE_TOPOLOGY.nodes ?? [];
    useTopologyStore.setState({
      activeTopology: SAMPLE_TOPOLOGY,
      activeTopologyId: SAMPLE_TOPOLOGY.id,
      version: 1,
      nodes: Object.fromEntries(nodes.map((n) => [n.id, n])),
      links: {},
    });
    useGeoStore.getState().hydrateFromResponse(BASE_GEO_STATE);
    vi.spyOn(onyxApi, "getGeoState").mockResolvedValue(BASE_GEO_STATE);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("wires one-click Onion Intro-Point Flood & Equi-X PoW + IntroDoS controls in Globe Command Dock", async () => {
    const floodSpy = vi.spyOn(onyxApi, "setOnionIntroFlood").mockResolvedValue({ as_of_seq: 31 });
    const powSpy = vi.spyOn(onyxApi, "setOnionPowDefense").mockResolvedValue({ as_of_seq: 32 });

    render(
      <LiveCommandDock
        activeCommands={[]}
        mutating={false}
        selectedNodeId="node_hs_1"
        selectedNodeName="onion-01"
        onTrigger={vi.fn()}
        onClear={vi.fn()}
      />
    );

    expect(screen.getByTestId("dock-onion-pow-controls")).toBeInTheDocument();
    expect(screen.getByTestId("dock-pow-queue-rate-input")).toHaveValue(250);
    expect(screen.getByTestId("dock-pow-queue-burst-input")).toHaveValue(2500);

    fireEvent.click(screen.getByTestId("dock-launch-onion-flood-btn"));
    await waitFor(() => expect(floodSpy).toHaveBeenCalledTimes(1));
    expect(floodSpy.mock.calls[0][0]).toMatchObject({
      active: false,
      target_onion_node_id: "node_hs_1",
      topology_id: "top_p16_01",
    });

    fireEvent.click(screen.getByTestId("dock-toggle-equix-pow-btn"));
    await waitFor(() => expect(powSpy).toHaveBeenCalledTimes(1));
    expect(powSpy.mock.calls[0][0]).toMatchObject({
      pow_enabled: false,
      pow_queue_rate: 250,
      pow_queue_burst: 2500,
    });

    fireEvent.click(screen.getByTestId("dock-toggle-intro-dos-btn"));
    await waitFor(() => expect(powSpy).toHaveBeenCalledTimes(2));
    expect(powSpy.mock.calls[1][0]).toMatchObject({
      intro_dos_enabled: true,
    });
  });

  it("renders Onion Intro-Point Flood & Equi-X PoW controls and badges inside PiP Mini-Globe HUD", async () => {
    const floodSpy = vi.spyOn(onyxApi, "setOnionIntroFlood").mockResolvedValue({ as_of_seq: 33 });
    useUiStore.setState({ activeSection: "defence-laboratory", miniGlobeOpen: true });

    render(
      <AppShell>
        <div>Defence Lab Body</div>
      </AppShell>
    );

    expect(screen.getByTestId("mini-globe-overlay")).toBeInTheDocument();
    expect(screen.getByTestId("mini-hud-onion-pow-controls")).toBeInTheDocument();
    expect(screen.getByTestId("globe-onion-flood-badge")).toHaveTextContent("ONION FLOOD: 1200/s");
    expect(screen.getByTestId("globe-onion-pow-badge")).toHaveTextContent("EQUI-X PoW: EFFORT 820");

    fireEvent.click(screen.getByTestId("mini-hud-launch-onion-flood-btn"));
    await waitFor(() => expect(floodSpy).toHaveBeenCalledTimes(1));
  });

  it("renders Phase 16 Onion PoW controls, torrc directives, and telemetry charts in Attack Lab & Defence Lab", async () => {
    vi.spyOn(onyxApi, "getAttackCatalogue").mockResolvedValue({
      scenarios: [],
      count: 0,
      as_of_seq: 30,
    });
    vi.spyOn(onyxApi, "listAdversaryProfiles").mockResolvedValue({
      profiles: [],
      count: 0,
      as_of_seq: 30,
    });
    vi.spyOn(onyxApi, "getAttackWatchdogStatus").mockResolvedValue({
      active_profile: "lightweight",
      active_attack_ids: [],
      limits: {
        max_connections: 100,
        max_rate_per_s: 40,
        max_duration_s: 30,
        watchdog_cpu_pct: 85,
        watchdog_cpu_sustain_s: 5,
        watchdog_min_ram_bytes: 536870912,
      },
      host_telemetry: {
        cpu_percent: 12.0,
        ram_available_mib: 4096,
        ram_available_bytes: 4096 * 1024 * 1024,
        timing_experiment_safe: true,
      },
      as_of_seq: 30,
    });
    vi.spyOn(onyxApi, "listAttacks").mockResolvedValue({
      attacks: [],
      count: 0,
      as_of_seq: 30,
    });
    vi.spyOn(onyxApi, "listDeployments").mockResolvedValue({
      deployments: [],
      count: 0,
      as_of_seq: 30,
    });

    const { unmount } = render(<AttackLaboratoryPage />);
    expect(screen.getByTestId("attack-lab-onion-pow-panel")).toBeInTheDocument();
    expect(screen.getByTestId("attack-lab-onion-pow-controls")).toBeInTheDocument();
    expect(screen.getByTestId("onion-pow-effort-chart")).toBeInTheDocument();
    expect(screen.getByTestId("onion-pow-pqueue-chart")).toBeInTheDocument();
    expect(screen.getByTestId("onion-pow-survival-chart")).toBeInTheDocument();
    expect(screen.getByTestId("onion-pow-torrc-readout")).toHaveTextContent(
      "HiddenServicePoWDefensesEnabled 1"
    );
    unmount();

    vi.spyOn(onyxApi, "getDefenceCatalogue").mockResolvedValue({
      defences: [],
      comparison_templates: [],
      count: 0,
      tor_pow_supported: true,
      tor_pow_reason: "pow: yes",
      as_of_seq: 30,
    });
    vi.spyOn(onyxApi, "listDefences").mockResolvedValue({
      defences: [],
      count: 0,
      as_of_seq: 30,
    });
    vi.spyOn(onyxApi, "listDefenceComparisons").mockResolvedValue({
      comparisons: [],
      count: 0,
      as_of_seq: 30,
    });

    render(<DefenceLaboratoryPage />);
    expect(screen.getByTestId("defence-lab-onion-pow-panel")).toBeInTheDocument();
    expect(screen.getByTestId("defence-lab-onion-pow-controls")).toBeInTheDocument();
    expect(screen.getByTestId("defence-lab-pow-queue-rate-input")).toHaveValue(250);
    expect(screen.getByTestId("defence-lab-pow-queue-burst-input")).toHaveValue(2500);
    expect(screen.getByTestId("onion-pow-telemetry-charts")).toBeInTheDocument();
  });
});
