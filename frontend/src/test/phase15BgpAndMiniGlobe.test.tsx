import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AppShell } from "../components/AppShell";
import { LiveCommandDock } from "../features/geo-lab/LiveCommandDock";
import { AdversaryConsolePage } from "../pages/AdversaryConsolePage";
import { onyxApi } from "../services/api";
import { DEFAULT_BGP_HIJACK, DEFAULT_RPKI_DEFENSE, useGeoStore } from "../stores/geoStore";
import { useRuntimeStore } from "../stores/runtimeStore";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useUiStore } from "../stores/uiStore";
import type { GeoStateResponse, TopologyModel } from "../types/api";

const SAMPLE_TOPOLOGY: TopologyModel = {
  id: "top_p15_01",
  name: "phase15-bgp-lab",
  description: "Phase 15 BGP & RPKI verification topology",
  version: 1,
  tor_backend: "namespaced",
  lab_cidr: "10.66.1.0/24",
  created_at: "2026-12-16T00:00:00Z",
  updated_at: "2026-12-16T00:00:00Z",
  nodes: [
    {
      id: "node_cli",
      name: "client-01",
      kind: "tor_client",
      execution: "tor_process",
      config: { country_code: "PK", as_number: "AS17557" },
      layout: { architect: [80, 120], globe: { lat: 24.86, lon: 67.0, basis: "declared" } },
      tags: ["cc:PK"],
      adversary_profile_id: null,
    },
    {
      id: "node_grd_1",
      name: "guard-01",
      kind: "guard_relay",
      execution: "tor_process",
      config: { country_code: "US", as_number: "AS3356" },
      layout: { architect: [240, 120], globe: { lat: 39.04, lon: -77.48, basis: "declared" } },
      tags: ["cc:US"],
      adversary_profile_id: null,
    },
    {
      id: "node_grd_2",
      name: "guard-02",
      kind: "guard_relay",
      execution: "tor_process",
      config: { country_code: "CH", as_number: "AS3303" },
      layout: { architect: [240, 220], globe: { lat: 47.37, lon: 8.54, basis: "declared" } },
      tags: ["cc:CH"],
      adversary_profile_id: null,
    },
    {
      id: "node_ext_1",
      name: "exit-01",
      kind: "exit_relay",
      execution: "tor_process",
      config: { country_code: "DE", as_number: "AS24940" },
      layout: { architect: [460, 120], globe: { lat: 50.11, lon: 8.68, basis: "declared" } },
      tags: ["cc:DE"],
      adversary_profile_id: null,
    },
  ],
  links: [
    {
      id: "lk_1",
      a: "node_cli",
      b: "node_grd_1",
      kind: "wan",
      conditions: {
        delay_ms: 120,
        jitter_ms: 4,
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

const BASE_GEO_STATE: GeoStateResponse = {
  topology_id: "top_p15_01",
  deployment_id: null,
  namespaced_active: false,
  countries: [
    {
      code: "RU",
      iso3: "RUS",
      name: "Russia",
      region: "Eurasia",
      lat: 55.7558,
      lon: 37.6173,
      as_number: "AS12389",
      as_org: "Rostelecom",
      jurisdiction_bloc: "non_aligned",
      hub_city: "Moscow",
    },
    {
      code: "CN",
      iso3: "CHN",
      name: "China",
      region: "East Asia",
      lat: 39.9042,
      lon: 116.4074,
      as_number: "AS4134",
      as_org: "China Telecom",
      jurisdiction_bloc: "non_aligned",
      hub_city: "Beijing",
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
  bgp_hijack: { ...DEFAULT_BGP_HIJACK },
  rpki_defense: {
    ...DEFAULT_RPKI_DEFENSE,
    roa_entries: [
      {
        node_id: "node_grd_1",
        node_name: "guard-01",
        node_kind: "guard_relay",
        origin_as: "AS3356",
        country_code: "US",
        prefix: "10.66.1.0/24",
        max_length: 24,
        roa_protected: false,
      },
    ],
    guard_weights: [
      {
        node_id: "node_grd_2",
        node_name: "guard-02",
        as_number: "AS3303",
        country_code: "CH",
        jurisdiction_bloc: "non_aligned",
        roa_protected: true,
        resilience_score: 91.5,
        selection_weight: 0.68,
        hijack_targeted: false,
      },
      {
        node_id: "node_grd_1",
        node_name: "guard-01",
        as_number: "AS3356",
        country_code: "US",
        jurisdiction_bloc: "five_eyes",
        roa_protected: false,
        resilience_score: 43.0,
        selection_weight: 0.32,
        hijack_targeted: true,
      },
    ],
  },
  onion_pow: {},
  circuit_padding: {},
  circuit_xrays: [],
  live_world: {},
  agency_tradecraft: {},
  as_of_seq: 20,
};

describe("Phase 15: Persistent PiP Mini-Globe, Split-View, BGP Hijack (RAPTOR) & RPKI/Counter-RAPTOR", () => {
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
    const links = SAMPLE_TOPOLOGY.links ?? [];
    useTopologyStore.setState({
      activeTopology: SAMPLE_TOPOLOGY,
      activeTopologyId: SAMPLE_TOPOLOGY.id,
      version: 1,
      nodes: Object.fromEntries(nodes.map((n) => [n.id, n])),
      links: Object.fromEntries(links.map((l) => [l.id, l])),
    });
    useGeoStore.getState().hydrateFromResponse(BASE_GEO_STATE);
    vi.spyOn(onyxApi, "getGeoState").mockResolvedValue(BASE_GEO_STATE);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("mounts floating PiP Mini-Globe & 50/50 Split-View in AppShell and auto-pauses on OFF or #globe-mode", () => {
    useUiStore.setState({ activeSection: "attack-laboratory" });
    render(
      <AppShell>
        <div data-testid="active-module-body">Attack Lab Content</div>
      </AppShell>
    );

    // Initially OFF -> zero PiP or Split-View canvas mounted
    expect(screen.queryByTestId("mini-globe-overlay")).toBeNull();
    expect(screen.queryByTestId("split-globe-pane")).toBeNull();

    // Toggle Mini-Globe ON via top-bar button
    const pipToggle = screen.getByTestId("topbar-mini-globe-toggle");
    expect(pipToggle.textContent).toContain("Mini-Globe: OFF");
    fireEvent.click(pipToggle);

    expect(pipToggle.textContent).toContain("Mini-Globe: ON");
    const overlay = screen.getByTestId("mini-globe-overlay");
    expect(overlay.getAttribute("data-dock")).toBe("bottom-right");
    expect(screen.getByTestId("mini-globe-viewport")).toBeTruthy();
    expect(screen.getByTestId("mini-hud-bgp-raptor-controls")).toBeTruthy();

    // Cycle dock position
    fireEvent.click(screen.getByTestId("mini-globe-dock-btn"));
    expect(screen.getByTestId("mini-globe-overlay").getAttribute("data-dock")).toBe("bottom-left");

    // Switch to 50/50 Split-View -> mounts Split-View Globe and unmounts floating PiP (zero duplicate canvas!)
    fireEvent.click(screen.getByTestId("topbar-split-view-toggle"));
    expect(screen.queryByTestId("mini-globe-overlay")).toBeNull();
    expect(screen.getByTestId("split-view-workspace")).toBeTruthy();
    expect(screen.getByTestId("split-globe-pane")).toBeTruthy();
    expect(screen.getByTestId("active-module-body")).toBeTruthy();

    // Jump to Full Globe (#globe-mode) -> automatically pauses/unmounts Split-View & PiP canvases!
    fireEvent.click(screen.getByTestId("topbar-full-globe-btn"));
    expect(useUiStore.getState().activeSection).toBe("globe-mode");
    expect(screen.queryByTestId("split-globe-pane")).toBeNull();
    expect(screen.queryByTestId("mini-globe-overlay")).toBeNull();

    // Re-enabling Mini-Globe while on #globe-mode still keeps PiP paused (zero duplicate rendering cost)
    useUiStore.setState({ miniGlobeOpen: true });
    expect(screen.queryByTestId("mini-globe-overlay")).toBeNull();
  });

  it("triggers BGP Prefix Hijack, Asymmetric RAPTOR & RPKI/Counter-RAPTOR from Globe Command Dock and Mini-Globe HUD", async () => {
    const hijackSpy = vi.spyOn(onyxApi, "triggerBgpHijack").mockResolvedValue({
      deflected: false,
      focus: { lat: 55.75, lon: 37.61 },
      as_of_seq: 21,
    });
    const raptorSpy = vi.spyOn(onyxApi, "setAsymmetricRaptor").mockResolvedValue({
      as_of_seq: 22,
    });
    const rpkiSpy = vi.spyOn(onyxApi, "setRpkiCounterRaptor").mockResolvedValue({
      evacuated: true,
      as_of_seq: 23,
    });

    render(
      <LiveCommandDock
        activeCommands={[]}
        mutating={false}
        selectedNodeId="node_grd_1"
        selectedNodeName="guard-01"
        onTrigger={() => undefined}
        onClear={() => undefined}
      />
    );

    expect(screen.getByTestId("dock-bgp-raptor-controls")).toBeTruthy();

    fireEvent.click(screen.getByTestId("dock-trigger-bgp-hijack-btn"));
    await waitFor(() =>
      expect(hijackSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          rogue_country_code: "RU",
          target_role: "guard",
          topology_id: "top_p15_01",
        })
      )
    );

    fireEvent.click(screen.getByTestId("dock-asymmetric-raptor-toggle"));
    await waitFor(() =>
      expect(raptorSpy).toHaveBeenCalledWith(
        expect.objectContaining({ enabled: true, topology_id: "top_p15_01" })
      )
    );

    fireEvent.click(screen.getByTestId("dock-rpki-counter-raptor-toggle"));
    await waitFor(() =>
      expect(rpkiSpy).toHaveBeenCalledWith(
        expect.objectContaining({ enabled: true, topology_id: "top_p15_01" })
      )
    );

    // Verify Correlation Risk Alert renders cleanly when BGP hijack state is active
    useGeoStore.setState({
      bgpHijack: {
        ...DEFAULT_BGP_HIJACK,
        active: true,
        status: "hijacked",
        asymmetric_raptor: true,
        detour_added_rtt_ms: 42.5,
        correlation_risk_alert: {
          severity: "critical",
          title: "RAPTOR Asymmetric BGP End-to-End Correlation Risk",
          detail: "Rogue AS12389 announced 10.66.1.0/25 diverting guard-01 and TCP ACK returns.",
          rogue_as: "AS12389",
          rogue_country: "RU",
          target_node_id: "node_grd_1",
          target_node_name: "guard-01",
          asymmetric_raptor: true,
          observed_directions: ["forward", "reverse_tcp_ack"],
          detour_added_rtt_ms: 42.5,
        },
      },
    });

    const alertEl = await screen.findByTestId("dock-bgp-correlation-alert");
    expect(alertEl.textContent).toContain("RAPTOR Asymmetric BGP End-to-End Correlation Risk");
    expect(alertEl.textContent).toContain("AS12389");
  });

  it("renders BGP/RAPTOR controls, ROA table, and Counter-RAPTOR Guard weights in Adversary Console", async () => {
    vi.spyOn(onyxApi, "listAdversaryProfiles").mockResolvedValue({
      profiles: [],
      count: 0,
      as_of_seq: 20,
    });
    const rpkiSpy = vi.spyOn(onyxApi, "setRpkiCounterRaptor").mockResolvedValue({
      as_of_seq: 25,
    });

    render(<AdversaryConsolePage />);

    const panel = await screen.findByTestId("adversary-bgp-raptor-panel");
    expect(panel.textContent).toContain("Counter-RAPTOR Guard Resilience Weights");
    expect(panel.textContent).toContain("guard-02");
    expect(panel.textContent).toContain("AS3303");
    expect(panel.textContent).toContain("10.66.1.0/24");

    fireEvent.click(screen.getByTestId("adversary-console-rpki-counter-raptor-toggle"));
    await waitFor(() =>
      expect(rpkiSpy).toHaveBeenCalledWith(expect.objectContaining({ enabled: true }))
    );
  });
});
