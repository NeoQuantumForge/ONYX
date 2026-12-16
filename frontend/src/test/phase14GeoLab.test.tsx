import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import {
  GLOBE_THEMES,
  GLOBE_THEME_LIST,
  getCountryJurisdictionBloc,
} from "../network-visualization/globeThemes";
import { ArcInspectorPopover } from "../network-visualization/ArcInspectorPopover";
import { GlobeModePage } from "../pages/GlobeModePage";
import { PerformanceLaboratoryPage } from "../pages/PerformanceLaboratoryPage";
import { onyxApi } from "../services/api";
import { useGeoStore } from "../stores/geoStore";
import { useRuntimeStore } from "../stores/runtimeStore";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useUiStore } from "../stores/uiStore";
import type { GeoStateResponse, TopologyModel } from "../types/api";

const SAMPLE_TOPOLOGY: TopologyModel = {
  id: "top_p14_01",
  name: "phase14-global",
  description: "Multi-country test topology",
  version: 1,
  tor_backend: "namespaced",
  lab_cidr: "10.66.1.0/24",
  created_at: "2026-12-15T12:00:00Z",
  updated_at: "2026-12-15T12:00:00Z",
  nodes: [
    {
      id: "node_cli_pk",
      name: "client-01",
      kind: "tor_client",
      execution: "tor_process",
      config: { country_code: "PK", as_number: "AS17557", jurisdiction_bloc: "non_aligned" },
      layout: { architect: [80, 120], globe: { lat: 24.86, lon: 67.0, basis: "declared" } },
      tags: ["cc:PK"],
      adversary_profile_id: null,
    },
    {
      id: "node_grd_us",
      name: "guard-01",
      kind: "guard_relay",
      execution: "tor_process",
      config: { country_code: "US", as_number: "AS3356", jurisdiction_bloc: "five_eyes" },
      layout: { architect: [280, 120], globe: { lat: 39.04, lon: -77.48, basis: "declared" } },
      tags: ["cc:US"],
      adversary_profile_id: null,
    },
    {
      id: "node_ext_gb",
      name: "exit-01",
      kind: "exit_relay",
      execution: "tor_process",
      config: { country_code: "GB", as_number: "AS5089", jurisdiction_bloc: "five_eyes" },
      layout: { architect: [480, 120], globe: { lat: 51.5, lon: -0.12, basis: "declared" } },
      tags: ["cc:GB"],
      adversary_profile_id: null,
    },
  ],
  links: [
    {
      id: "link_p14_1",
      a: "node_cli_pk",
      b: "node_grd_us",
      kind: "wan",
      conditions: {
        delay_ms: 140,
        jitter_ms: 5,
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
    {
      id: "link_p14_2",
      a: "node_grd_us",
      b: "node_ext_gb",
      kind: "wan",
      conditions: {
        delay_ms: 66,
        jitter_ms: 3,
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
};

const SAMPLE_GEO_STATE: GeoStateResponse = {
  topology_id: "top_p14_01",
  deployment_id: null,
  namespaced_active: false,
  countries: [
    {
      code: "PK",
      iso3: "PAK",
      name: "Pakistan",
      region: "South Asia",
      lat: 24.86,
      lon: 67.0,
      as_number: "AS17557",
      as_org: "PTCL",
      jurisdiction_bloc: "non_aligned",
      hub_city: "Karachi",
    },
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
      code: "GB",
      iso3: "GBR",
      name: "United Kingdom",
      region: "Europe",
      lat: 51.5,
      lon: -0.12,
      as_number: "AS5089",
      as_org: "LINX",
      jurisdiction_bloc: "five_eyes",
      hub_city: "London",
    },
  ],
  cables: [
    {
      id: "marea",
      name: "MAREA",
      corridor: "transatlantic",
      length_km: 6605,
      base_rtt_ms: 66.1,
      capacity_tbps: 200,
      status: "operational",
      midpoint: { lat: 41.8, lon: -38.0 },
      landing_stations: [
        { name: "Virginia Beach", country_code: "US", lat: 36.85, lon: -75.98 },
        { name: "Bilbao", country_code: "ES", lat: 43.38, lon: -2.98 },
      ],
      waypoints: [
        [-75.98, 36.85],
        [-38.0, 41.8],
        [-2.98, 43.38],
      ],
      regions: ["North America", "Europe"],
    },
  ],
  satellites: [
    {
      id: "leo-atlantic-1",
      name: "ONYX-LEO Atlantic-1",
      shell: "LEO",
      altitude_km: 550,
      inclination_deg: 53,
      base_lon_deg: -40,
      base_lat_deg: 42,
      orbital_speed_deg_s: 4.8,
      rtt_ms: 32,
      handover_jitter_ms: 5.2,
      coverage_radius_deg: 55,
      status: "operational",
    },
  ],
  satellite_shells: {
    LEO: { shell: "LEO", total: 6, operational: 6, status: "operational" },
    MEO: { shell: "MEO", total: 4, operational: 4, status: "operational" },
    GEO: { shell: "GEO", total: 3, operational: 3, status: "operational" },
  },
  censorship: {},
  nodes: {
    node_cli_pk: {
      node_id: "node_cli_pk",
      name: "client-01",
      kind: "tor_client",
      lat: 24.86,
      lon: 67.0,
      basis: "declared",
      country_code: "PK",
      country_name: "Pakistan",
      region: "South Asia",
      hub_city: "Karachi",
      as_number: "AS17557",
      as_org: "PTCL",
      jurisdiction_bloc: "non_aligned",
      transport_preference: "auto",
    },
    node_grd_us: {
      node_id: "node_grd_us",
      name: "guard-01",
      kind: "guard_relay",
      lat: 39.04,
      lon: -77.48,
      basis: "declared",
      country_code: "US",
      country_name: "United States",
      region: "North America",
      hub_city: "Ashburn",
      as_number: "AS3356",
      as_org: "Lumen",
      jurisdiction_bloc: "five_eyes",
      transport_preference: "auto",
    },
  },
  link_physics: {
    link_p14_2: {
      link_id: "link_p14_2",
      a: "node_grd_us",
      b: "node_ext_gb",
      node_a_name: "guard-01",
      node_b_name: "exit-01",
      country_a: "US",
      country_b: "GB",
      great_circle_km: 5900,
      corridor_km: 6800,
      transport_medium: "subsea_fiber",
      cable_id: "marea",
      cable_name: "MAREA",
      satellite_id: null,
      satellite_name: null,
      satellite_shell: null,
      rtt_ms: 68,
      jitter_ms: 2.7,
      loss_pct: 0,
      failover_active: false,
      failover_reason: null,
      censorship_blocked: false,
      webtunnel_pierced: false,
      satellite_pierced: false,
    },
  },
  jurisdiction_risks: [
    {
      id: "pair_guard_exit",
      source_kind: "topology_pair",
      circuit_id: null,
      guard_node_id: "node_grd_us",
      guard_name: "guard-01",
      exit_node_id: "node_ext_gb",
      exit_name: "exit-01",
      mode: "inferred",
      risk_level: "high",
      reasons: ["Guard and Exit both operate inside the Five Eyes intelligence bloc."],
      guard_country: "US",
      guard_as: "AS3356",
      guard_bloc: "five_eyes",
      exit_country: "GB",
      exit_as: "AS5089",
      exit_bloc: "five_eyes",
    },
  ],
  conflux: {
    enabled: true,
    topology_id: "top_p14_01",
    client_node_id: "node_cli_pk",
    exit_node_id: "node_ext_gb",
    leg_a_node_ids: ["node_cli_pk", "node_grd_us", "node_ext_gb"],
    leg_b_node_ids: ["node_cli_pk", "node_grd_us", "node_ext_gb"],
    leg_a_rtt_ms: 112.4,
    leg_b_rtt_ms: 134.8,
    leg_a_throughput_mbps: 8.5,
    leg_b_throughput_mbps: 7.1,
    combined_throughput_mbps: 14.8,
    gain_pct: 74.1,
    mode: "simulated",
  },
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
  onion_pow: {},
  circuit_padding: {},
  circuit_xrays: [],
  live_world: {},
  agency_tradecraft: {},
  as_of_seq: 12,
};

describe("Phase 14 Geo-Infrastructure, Themes, Subsea Cables, Satellites, DPI & Conflux", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useRuntimeStore.getState().reset();
    useUiStore.setState({ selectedNodeId: "node_cli_pk" });
    useSystemStore.setState({
      auth: {
        authenticated: true,
        actor: "operator",
        token_file_hint: "/tmp/t",
        csrf_token: "csrf",
      },
    });
    const sampleNodes = SAMPLE_TOPOLOGY.nodes ?? [];
    const sampleLinks = SAMPLE_TOPOLOGY.links ?? [];
    useTopologyStore.setState({
      topologies: [
        {
          id: SAMPLE_TOPOLOGY.id,
          name: SAMPLE_TOPOLOGY.name,
          description: SAMPLE_TOPOLOGY.description,
          version: SAMPLE_TOPOLOGY.version,
          tor_backend: SAMPLE_TOPOLOGY.tor_backend,
          lab_cidr: SAMPLE_TOPOLOGY.lab_cidr,
          node_count: sampleNodes.length,
          link_count: sampleLinks.length,
          created_at: SAMPLE_TOPOLOGY.created_at,
          updated_at: SAMPLE_TOPOLOGY.updated_at,
        },
      ],
      activeTopology: SAMPLE_TOPOLOGY,
      activeTopologyId: SAMPLE_TOPOLOGY.id,
      version: SAMPLE_TOPOLOGY.version,
      nodes: Object.fromEntries(sampleNodes.map((n) => [n.id, n])),
      links: Object.fromEntries(sampleLinks.map((l) => [l.id, l])),
    });
    useGeoStore.setState({ theme: "obsidian-monochrome", activeCommands: [] });
    useGeoStore.getState().hydrateFromResponse(SAMPLE_GEO_STATE);

    vi.spyOn(onyxApi, "listTopologies").mockResolvedValue({
      topologies: useTopologyStore.getState().topologies,
      count: 1,
      as_of_seq: 12,
    });
    vi.spyOn(onyxApi, "getTopology").mockResolvedValue({
      topology: SAMPLE_TOPOLOGY,
      revisions: [],
      document_sha256: "abc",
      as_of_seq: 12,
    });
    vi.spyOn(onyxApi, "getGeoState").mockResolvedValue(SAMPLE_GEO_STATE);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("classifies intelligence alliance blocs accurately for Jurisdiction Risk Heatmap", () => {
    expect(getCountryJurisdictionBloc("US")).toBe("five_eyes");
    expect(getCountryJurisdictionBloc("GB")).toBe("five_eyes");
    expect(getCountryJurisdictionBloc("FR")).toBe("nine_eyes");
    expect(getCountryJurisdictionBloc("DE")).toBe("fourteen_eyes");
    expect(getCountryJurisdictionBloc("CH")).toBe("non_aligned");
    expect(getCountryJurisdictionBloc("PK")).toBe("non_aligned");
  });

  it("defaults Globe theme to Obsidian Monochrome with exact hex tokens and supports all 5 themes", () => {
    const obsidian = GLOBE_THEMES["obsidian-monochrome"];
    expect(obsidian.oceanHex).toBe("#080A0D");
    expect(obsidian.landHex).toBe("#14181F");
    expect(obsidian.borderHex).toBe("#5A6577");
    expect(GLOBE_THEME_LIST.map((t) => t.id)).toEqual([
      "obsidian-monochrome",
      "tactical-cyber-dark",
      "satellite-topographic",
      "high-contrast-blueprint",
      "jurisdiction-risk-heatmap",
    ]);
  });

  it("renders Globe Mode with Obsidian default, Theme Switcher, Viva Bar, Cables, Satellites, DPI, Conflux & Command Dock", async () => {
    const cableSpy = vi.spyOn(onyxApi, "toggleSubmarineCable").mockResolvedValue({
      status: "severed",
      focus: { lat: 41.8, lon: -38.0 },
      as_of_seq: 13,
    });
    const dpiSpy = vi.spyOn(onyxApi, "setCountryCensorship").mockResolvedValue({
      as_of_seq: 14,
    });
    const bypassSpy = vi.spyOn(onyxApi, "setCountryCensorshipBypass").mockResolvedValue({
      as_of_seq: 15,
    });
    const cmdSpy = vi.spyOn(onyxApi, "executeGlobeCommand").mockResolvedValue({
      as_of_seq: 16,
    });

    render(<GlobeModePage />);

    // Default theme is Obsidian Monochrome
    const viewport = screen.getByTestId("globe-viewport");
    expect(viewport.getAttribute("data-globe-theme")).toBe("obsidian-monochrome");
    expect(screen.getByTestId("globe-active-theme-badge").textContent).toBe("Obsidian Monochrome");

    // Switch theme to Jurisdiction Risk Heatmap
    const themeSelect = screen.getByTestId("globe-theme-select");
    fireEvent.change(themeSelect, { target: { value: "jurisdiction-risk-heatmap" } });
    expect(screen.getByTestId("globe-viewport").getAttribute("data-globe-theme")).toBe(
      "jurisdiction-risk-heatmap"
    );

    // Viva Showcase Bar present with all 6 steps
    expect(screen.getByTestId("viva-showcase-bar")).toBeTruthy();
    expect(screen.getByTestId("viva-step-1")).toBeTruthy();
    expect(screen.getByTestId("viva-step-6")).toBeTruthy();

    // Open Multi-Country Builder
    fireEvent.click(screen.getByTestId("globe-open-builder-btn"));
    expect(screen.getByTestId("multi-country-builder")).toBeTruthy();

    // Switch to Cables tab and sever MAREA
    fireEvent.click(screen.getByTestId("globe-tab-cables"));
    fireEvent.click(screen.getByTestId("cable-toggle-marea"));
    await waitFor(() => expect(cableSpy).toHaveBeenCalledWith("marea", expect.any(Object)));

    // Switch to DPI tab, enable Active Probing + obfs4 Block, then Bypass via WebTunnel
    fireEvent.click(screen.getByTestId("globe-tab-censorship"));
    fireEvent.click(screen.getByTestId("censorship-mode-active_probing_obfs4_block"));
    await waitFor(() => expect(dpiSpy).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId("bypass-webtunnel-btn"));
    await waitFor(() =>
      expect(bypassSpy).toHaveBeenCalledWith(
        "PK",
        expect.objectContaining({ method: "webtunnel" })
      )
    );

    // Switch to Conflux & AS Risk tab
    fireEvent.click(screen.getByTestId("globe-tab-risk"));
    expect(screen.getByTestId("globe-conflux-risk-panel").textContent).toContain("Five Eyes");
    expect(screen.getByTestId("globe-conflux-risk-panel").textContent).toContain("14.8 Mbps");

    // Trigger unified Live Attack & Defence Command Dock button
    fireEvent.click(screen.getByTestId("command-dock-timing_correlation"));
    await waitFor(() =>
      expect(cmdSpy).toHaveBeenCalledWith(
        expect.objectContaining({ command_id: "timing_correlation" })
      )
    );
  });

  it("renders Onion-Peel encryption layers and transport metadata in ArcInspectorPopover", () => {
    render(
      <ArcInspectorPopover
        entity={{
          kind: "link",
          linkId: "link_p14_2",
          physics: useGeoStore.getState().linkPhysics["link_p14_2"],
          nodeA: useGeoStore.getState().nodes["node_grd_us"],
          nodeB: null,
          throughputBps: 450000,
        }}
        mutating={false}
        onClose={() => undefined}
        onFocus={() => undefined}
        onToggleCable={() => undefined}
        onToggleSatellite={() => undefined}
      />
    );
    const pop = screen.getByTestId("globe-arc-inspector");
    expect(pop.textContent).toContain("MAREA");
    expect(pop.textContent).toContain("Onion-Peel Encryption Layers");
    expect(pop.textContent).toContain("Layer 3 (Outer TLS + Guard)");
  });

  it("displays Conflux Multipath Proposal 329 dual-leg throughput gains in Performance Laboratory", async () => {
    vi.spyOn(onyxApi, "getLabdStatus").mockResolvedValue({
      reachable: false,
      socket: "/tmp/labd.sock",
      error: "offline",
      as_of_seq: 12,
    });
    vi.spyOn(onyxApi, "getEmulationState").mockResolvedValue({
      deployment_id: null,
      tor_backend: null,
      emulation_supported: false,
      reason: "none",
      conditions: [],
      partitions: [],
      failed_nodes: [],
      as_of_seq: 12,
    });
    vi.spyOn(onyxApi, "listMeasurements").mockResolvedValue({
      measurements: [],
      count: 0,
      as_of_seq: 12,
    });
    vi.spyOn(onyxApi, "listTrafficGenerators").mockResolvedValue({
      generators: [],
      count: 0,
      as_of_seq: 12,
    });
    vi.spyOn(onyxApi, "getInterfaceCounters").mockResolvedValue({
      deployment_id: null,
      supported: false,
      interfaces: [],
      as_of_seq: 12,
    });

    render(<PerformanceLaboratoryPage />);
    const panel = await screen.findByTestId("perf-conflux-panel");
    expect(panel.textContent).toContain("14.8 Mbps");
    expect(panel.textContent).toContain("+74.1%");
  });
});
