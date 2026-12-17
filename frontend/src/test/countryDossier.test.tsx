import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CountryDossierDrawer } from "../features/geo-lab/CountryDossierDrawer";
import { ProtocolLaboratoryPage } from "../pages/ProtocolLaboratoryPage";
import { onyxApi } from "../services/api";
import { useGeoStore } from "../stores/geoStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type { TopologyModel } from "../types/api";

const SAMPLE_TOPOLOGY: TopologyModel = {
  id: "top_dossier_test",
  name: "Dossier Test Topology",
  description: "Multi-country test graph",
  version: 1,
  lab_cidr: "10.200.0.0/16",
  tor_backend: "namespaced",
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
  nodes: [
    {
      id: "n_us_1",
      name: "client-us-01",
      kind: "tor_client",
      execution: "tor_process",
      config: { country_code: "US", transport: "obfs4" },
      layout: { architect: [0, 0], globe: { lat: 39.68, lon: -77.34, basis: "declared" } },
      tags: ["cc:US"],
    },
    {
      id: "n_us_2",
      name: "exit-us-01",
      kind: "exit_relay",
      execution: "tor_process",
      config: { country: "United States" },
      layout: { architect: [100, 0], globe: { lat: 39.04, lon: -77.49, basis: "declared" } },
      tags: [],
    },
    {
      id: "n_de_1",
      name: "bridge-de-01",
      kind: "bridge",
      execution: "tor_process",
      config: { geo: { iso2: "de" }, transport: "obfs4" },
      layout: { architect: [200, 0], globe: { lat: 50.11, lon: 8.68, basis: "declared" } },
      tags: [],
    },
    {
      id: "n_nl_1",
      name: "middle-nl-01",
      kind: "middle_relay",
      execution: "tor_process",
      config: {},
      layout: { architect: [300, 0], globe: { lat: 52.37, lon: 4.9, basis: "declared" } },
      tags: ["cc:NL"],
    },
  ],
  links: [
    {
      id: "lnk_us_de",
      a: "n_us_1",
      b: "n_de_1",
      kind: "wan",
      conditions: {
        delay_ms: 82,
        jitter_ms: 2,
        jitter_distribution: "normal",
        loss_pct: 0,
        loss_correlation_pct: 0,
        duplicate_pct: 0,
        reorder_pct: 0,
        corrupt_pct: 0,
        rate_kbit: 50000,
        direction: "both",
        medium: "subsea_fiber",
      },
    },
    {
      id: "lnk_de_nl",
      a: "n_de_1",
      b: "n_nl_1",
      kind: "wan",
      conditions: {
        delay_ms: 14,
        jitter_ms: 1,
        jitter_distribution: "normal",
        loss_pct: 0,
        loss_correlation_pct: 0,
        duplicate_pct: 0,
        reorder_pct: 0,
        corrupt_pct: 0,
        rate_kbit: 50000,
        direction: "both",
        medium: "terrestrial_fiber",
      },
    },
  ],
};

describe("CountryDossierDrawer & Interactive Protocol Cards", () => {
  beforeEach(() => {
    vi.spyOn(onyxApi, "getTopology").mockResolvedValue({
      topology: SAMPLE_TOPOLOGY,
      revisions: [],
      document_sha256: "abc",
      as_of_seq: 1,
    });
    vi.spyOn(onyxApi, "getGeoState").mockResolvedValue({
      topology_id: SAMPLE_TOPOLOGY.id,
      deployment_id: null,
      namespaced_active: false,
      countries: [
        {
          code: "US",
          name: "United States",
          hub_city: "Ashburn",
          lat: 39.04,
          lon: -77.49,
          as_number: "AS7018",
          as_org: "AT&T",
          jurisdiction_bloc: "five_eyes",
          region: "North America",
        },
        {
          code: "DE",
          name: "Germany",
          hub_city: "Frankfurt",
          lat: 50.11,
          lon: 8.68,
          as_number: "AS3320",
          as_org: "DTAG",
          jurisdiction_bloc: "fourteen_eyes",
          region: "Europe",
        },
      ],
      cables: [],
      satellites: [],
      satellite_shells: {},
      censorship: {},
      nodes: {},
      link_physics: {
        lnk_us_de: {
          link_id: "lnk_us_de",
          a: "n_us_1",
          b: "n_de_1",
          country_a: "US",
          country_b: "DE",
          distance_km: 6500,
          rtt_ms: 82,
          loss_pct: 0,
          transport_medium: "subsea_fiber",
          cable_id: "grace-hopper",
          cable_name: "Grace Hopper",
          satellite_id: null,
          satellite_name: null,
          failover_active: false,
          route_blocked: false,
        },
      },
      jurisdiction_risks: [],
      conflux: { enabled: false },
      active_commands: [],
      recent_failovers: [],
      as_of_seq: 1,
    } as never);

    useTopologyStore.setState({
      activeTopology: SAMPLE_TOPOLOGY,
      activeTopologyId: SAMPLE_TOPOLOGY.id,
      nodes: {}, // Intentionally empty to prove fallback to activeTopology.nodes works in No Deploy mode
      links: {},
    });
    useGeoStore.setState({
      topologyId: SAMPLE_TOPOLOGY.id,
      countries: [
        {
          code: "US",
          iso3: "USA",
          name: "United States",
          hub_city: "Ashburn",
          lat: 39.04,
          lon: -77.49,
          as_number: "AS7018",
          as_org: "AT&T",
          jurisdiction_bloc: "five_eyes",
          region: "North America",
        },
        {
          code: "DE",
          iso3: "DEU",
          name: "Germany",
          hub_city: "Frankfurt",
          lat: 50.11,
          lon: 8.68,
          as_number: "AS3320",
          as_org: "DTAG",
          jurisdiction_bloc: "fourteen_eyes",
          region: "Europe",
        },
      ],
      nodes: {},
      linkPhysics: {
        lnk_us_de: {
          link_id: "lnk_us_de",
          a: "n_us_1",
          b: "n_de_1",
          node_a_name: "client-us-01",
          node_b_name: "bridge-de-01",
          country_a: "US",
          country_b: "DE",
          great_circle_km: 6500,
          corridor_km: 6750,
          rtt_ms: 82,
          loss_pct: 0,
          transport_medium: "subsea_fiber",
          cable_id: "grace-hopper",
          cable_name: "Grace Hopper",
          satellite_id: null,
          satellite_name: null,
          satellite_shell: null,
          failover_active: false,
          route_blocked: false,
        } as never,
      },
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    useUiStore.getState().closeCountryDossier();
  });

  it("matches nodes, incident links, and AVG RTT across ISO-3/name/nested geo fields even when No Deploy is active", () => {
    // Open with ISO-3 "USA" to test case-insensitive ISO-3 + country-name normalization
    useUiStore.getState().openCountryDossier("usa");
    render(<CountryDossierDrawer />);

    expect(screen.getByText(/United States Network Dossier/i)).toBeInTheDocument();
    expect(screen.getByText("client-us-01")).toBeInTheDocument();
    expect(screen.getByText("exit-us-01")).toBeInTheDocument();
    expect(screen.getByText(/Nodes in US \(2\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Links & Submarine\/Satellite Bindings \(1\)/i)).toBeInTheDocument();
    expect(screen.getAllByText(/82 ms/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Grace Hopper/i)).toBeInTheDocument();
  });

  it("matches nested geo.iso2 lowercase field for Germany", () => {
    useUiStore.getState().openCountryDossier("Germany");
    render(<CountryDossierDrawer />);

    expect(screen.getByText("bridge-de-01")).toBeInTheDocument();
    expect(screen.getByText(/Nodes in DE \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Links & Submarine\/Satellite Bindings \(2\)/i)).toBeInTheDocument();
  });

  it("renders interactive controls for WebTunnel, Snowflake, and meek without INSPECT ONLY dead ends", async () => {
    vi.spyOn(onyxApi, "listTransports").mockResolvedValue({
      transports: [
        {
          id: "webtunnel",
          name: "WebTunnel (HTTPS WebSocket-like Tunnel)",
          feasibility: "experimental",
          deployable_in_lab: true,
          available: false,
          binary_name: "webtunnel",
          wire_protocol: "HTTP/1.1 Upgrade over TLS 1.3",
          server_requirements: ["Lab-CA TLS 1.3 proxy"],
          client_requirements: ["webtunnel binary"],
          external_requirements_public: [],
          limitations: ["Interactive lab simulation ready."],
          honesty_notice: "Notice",
        },
        {
          id: "snowflake",
          name: "Snowflake (WebRTC Ephemeral Proxy)",
          feasibility: "experimental",
          deployable_in_lab: true,
          available: false,
          binary_name: "snowflake-client",
          wire_protocol: "DTLS/SCTP WebRTC",
          server_requirements: ["Broker"],
          client_requirements: ["STUN"],
          external_requirements_public: [],
          limitations: ["Interactive lab simulation ready."],
          honesty_notice: "Notice",
        },
        {
          id: "meek",
          name: "meek (CDN Domain Fronting)",
          feasibility: "experimental",
          deployable_in_lab: true,
          available: false,
          binary_name: null,
          wire_protocol: "HTTPS POST polling",
          server_requirements: ["CDN edge"],
          client_requirements: ["meek-client"],
          external_requirements_public: [],
          limitations: ["Interactive lab simulation ready."],
          honesty_notice: "Notice",
        },
      ],
      honesty_notice: "Pluggable transports alter observable traffic features.",
      as_of_seq: 1,
    });
    vi.spyOn(onyxApi, "listTorOptions").mockResolvedValue({
      options: [],
      count: 0,
      as_of_seq: 1,
    });
    vi.spyOn(onyxApi, "getTunnelLabState").mockResolvedValue({
      sessions: [],
      comparison_matrix: [],
      attack_catalogue: [],
      active_attacks: [],
      recent_attacks: [],
      timeline: [],
      wire_diagnostics: [],
      as_of_seq: 1,
    });

    useTorStore.getState().reset();
    render(<ProtocolLaboratoryPage />);

    expect(await screen.findByTestId("transport-card-webtunnel")).toBeInTheDocument();
    expect(screen.getByTestId("transport-card-snowflake")).toBeInTheDocument();
    expect(screen.getByTestId("transport-card-meek")).toBeInTheDocument();
    expect(screen.queryByText(/inspect only/i)).not.toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /Start \/ Simulate/i }).length).toBe(3);
    expect(screen.getByTestId("tunnel-attack-suite-panel")).toBeInTheDocument();
  });
});
